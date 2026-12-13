"""Classificador destilado (Fase 4, T5, D66): embeddings + regressão logística.

O professor é o Gemini `gemini-3.5-flash-lite` com o prompt x4 e a camada pp8 (o
candidato da D57). **Não foi adotado**: falhou a D30 no teste 2 (D58, `eligibility` 84%).
Isto mede, por isso, a destilação de um professor imperfeito.

Protocolo da D35, com o desvio da D66: o D35 manda treinar com os labels do professor em
itens fora do gold e testar no gold, que nunca entra no treino. Medido a 13 dez: os 346
itens com texto estão **todos** no gold, e não há nenhuma extração do Gemini fora dele.
Por isso usa-se *cross-fitting*: 5 partes por grupo de duplicados; para cada parte, o
aluno treina com os labels **do professor** nas outras 4 e prevê a parte que ficou de
fora, que se compara com o gold. Os rótulos do gold nunca entram no treino, e nenhum
item é previsto por um modelo que tenha visto o seu texto.

Campos: `is_hackathon` (true/false; um null do professor não treina) e
`eligibility.open_to_portugal` (true/false/null: o null é uma classe, "o texto não diz").
Métrica: F1 macro nas classes do gold, com IC de bootstrap (itens reamostrados).

Só `run` precisa do grupo `ml` (numpy, scikit-learn, sentence-transformers); as métricas
são Python puro e testam-se no CI.
"""

from __future__ import annotations

import random
import statistics
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from radar.enrich.schema import Extraction

TEACHER_MODEL = ("gemini", "gemini-3.5-flash-lite")
TEACHER_PROMPT = "x4"
TEACHER_PP = "pp8"

FIELDS = ("is_hackathon", "open_to_portugal")
CLASSES = {"is_hackathon": ("true", "false"), "open_to_portugal": ("true", "false", "null")}
CURVE = (100, 250, 500, 1000, 2000, 4000)  # D35; o último ponto é sempre "todos"
SEEDS = (0, 1, 2, 3, 4)
FOLDS = 5
BOOT_ITERS = 2000
BOOT_SEED = 7
# Regressão logística com a regularização por omissão do scikit-learn (C = 1, ou alpha = 1
# desde a 1.10) e pesos equilibrados. Sem afinação: não há dados para a validar.


def enc(v: bool | None) -> str:
    return "true" if v is True else "false" if v is False else "null"


def label(ex: Extraction | None, fld: str) -> str | None:
    """O label de um campo numa extração ("true"/"false"/"null"); None sem extração."""
    if ex is None:
        return None
    if fld == "is_hackathon":
        return enc(ex.is_hackathon.value)
    if fld == "open_to_portugal":
        return enc(ex.eligibility.open_to_portugal)
    raise KeyError(fld)


def trainable(fld: str, y: str | None) -> bool:
    """Um label do professor serve para treinar? Em `is_hackathon`, o null é abstenção."""
    if y is None:
        return False
    return not (fld == "is_hackathon" and y == "null")


# ── Métricas (Python puro) ──────────────────────────────────────────────────


def f1_macro(gold: Sequence[str], pred: Sequence[str], classes: Sequence[str]) -> float:
    """Média do F1 de cada classe de `classes` (2TP / (2TP + FP + FN)). Uma classe que
    não aparece nem no gold nem nas previsões não entra na média. Uma previsão fora de
    `classes` (ex.: null em is_hackathon) só conta como erro."""
    tp: Counter = Counter()
    fp: Counter = Counter()
    fn: Counter = Counter()
    for g, p in zip(gold, pred, strict=True):
        if g == p:
            tp[g] += 1
        else:
            fp[p] += 1
            fn[g] += 1
    scores = []
    for c in classes:
        d = 2 * tp[c] + fp[c] + fn[c]
        if d:
            scores.append(2 * tp[c] / d)
    return sum(scores) / len(scores) if scores else 0.0


def accuracy(gold: Sequence[str], pred: Sequence[str]) -> float:
    return sum(g == p for g, p in zip(gold, pred, strict=True)) / len(gold) if gold else 0.0


def bootstrap_ci(
    gold: Sequence[str],
    preds: Sequence[Sequence[str]],
    classes: Sequence[str],
    iters: int = BOOT_ITERS,
    seed: int = BOOT_SEED,
) -> tuple[float, float]:
    """IC de 95% (percentis) do F1 macro médio das `preds` (uma lista por semente),
    reamostrando os itens com reposição."""
    n = len(gold)
    if n == 0:
        return (0.0, 0.0)
    rng = random.Random(seed)
    vals = []
    for _ in range(iters):
        idx = [rng.randrange(n) for _ in range(n)]
        g = [gold[i] for i in idx]
        vals.append(statistics.fmean(f1_macro(g, [p[i] for i in idx], classes) for p in preds))
    vals.sort()
    return (vals[int(0.025 * iters)], vals[int(0.975 * iters) - 1])


def curve_points(pool: int, points: Sequence[int] = CURVE) -> list[int]:
    """Os pontos da D35 abaixo do total, mais o total ("todos")."""
    return [p for p in points if p < pool] + [pool]


# ── Dados ───────────────────────────────────────────────────────────────────


@dataclass
class Example:
    key: tuple[str, str]
    split: str  # "" (os 150 de afinação) ou "test2" (D58)
    source: str
    text: str  # o que o aluno lê: o nome e o texto da extração
    gold: dict[str, str]
    teacher: dict[str, str | None]  # x4 + pp8
    teacher_raw: dict[str, str | None]  # x4 sem a camada
    rules: dict[str, str]  # as regras das Fases 1–2
    group: str = ""  # grupo de duplicados: fica todo na mesma parte


def load_examples(gold_path: Path, db_paths: Sequence[Path]) -> list[Example]:
    """Os itens do gold, cada um lido de uma base onde o `content_hash` bate com o do gold
    e onde há a extração do professor (os 150 de afinação na fase3.db, os 196 do teste 2
    na fontes-novas.db)."""
    from radar import db, dedup
    from radar.cli_llm import rules_baseline
    from radar.enrich import postprocess, run, source_text
    from radar.evals import gold as gold_mod

    gitems = {g.key: g for g in gold_mod.load(gold_path)}
    out: dict[tuple[str, str], Example] = {}
    items_of: dict[tuple[str, str], object] = {}
    for p in db_paths:
        conn = db.connect(p)
        sts = {st.key: st for st in source_text.load(conn)}
        items = {it.key: it for it in db.load_items(conn)}
        raw = run.load_current(conn, [TEACHER_MODEL], TEACHER_PROMPT)
        plain = {k: st.text for k, st in sts.items()}
        pp, _ = postprocess.apply_all(raw, items, plain, postprocess.RULESETS[TEACHER_PP])
        keys = [k for k, g in gitems.items() if k in sts and sts[k].content_hash == g.content_hash]
        rules = rules_baseline(sts, items, keys)
        for k in keys:
            # Um item pode estar nas duas bases com o mesmo texto; fica a que tem a
            # extração do professor (o x4 só correu numa delas).
            if k in out and (out[k].teacher["is_hackathon"] is not None or k not in raw):
                continue
            g = gitems[k]
            gx = g.extraction()
            out[k] = Example(
                key=k,
                split=g.split,
                source=k[0],
                text=f"{sts[k].name}\n\n{sts[k].text}",
                gold={f: label(gx, f) for f in FIELDS},
                teacher={f: label(pp.get(k), f) for f in FIELDS},
                teacher_raw={f: label(raw.get(k), f) for f in FIELDS},
                rules={f: label(rules[k], f) for f in FIELDS},
            )
            items_of[k] = items[k]
        conn.close()
    exs = sorted(out.values(), key=lambda e: e.key)
    dups = dedup.find_duplicates([items_of[e.key] for e in exs])
    for e in exs:
        root = dups.get(e.key, e.key)
        e.group = f"{root[0]}:{root[1]}"
    return exs


def assign_folds(examples: Sequence[Example], k: int = FOLDS, seed: int = 0) -> dict:
    """{chave: parte}. Os grupos de duplicados ficam juntos; os grupos ordenam-se por
    fonte e pelo label do professor em `is_hackathon` (as 2 classes raras espalham-se
    pelas partes) e distribuem-se em roda. Usa só o professor, nunca o gold."""
    rng = random.Random(f"folds:{seed}")
    members: dict[str, list[Example]] = {}
    for e in examples:
        members.setdefault(e.group, []).append(e)
    groups = sorted(members)
    noise = {g: rng.random() for g in groups}

    def key(g: str):
        first = members[g][0]
        return (first.source, first.teacher["is_hackathon"] or "", noise[g])

    fold_of = {g: i % k for i, g in enumerate(sorted(groups, key=key))}
    return {e.key: fold_of[e.group] for e in examples}


# ── Treino (grupo ml) ───────────────────────────────────────────────────────


def fit_predict(x_train, y_train: list[str], x_test) -> list[str]:
    """Regressão logística com pesos equilibrados (as classes são muito desiguais).
    Com uma só classe no treino, prevê essa classe."""
    if len(set(y_train)) == 1:
        return [y_train[0]] * len(x_test)
    from sklearn.linear_model import LogisticRegression

    clf = LogisticRegression(class_weight="balanced", max_iter=5000)
    clf.fit(x_train, y_train)
    return [str(v) for v in clf.predict(x_test)]


@dataclass
class Point:
    n: int | str
    pool: float  # tamanho médio do conjunto de treino disponível em cada parte
    preds: list[list[str]] = field(default_factory=list)  # uma lista por semente


def cross_fit(
    examples: Sequence[Example],
    x,
    fld: str,
    teacher_attr: str = "teacher",
    seeds: Sequence[int] = SEEDS,
    points: Sequence[int] = CURVE,
) -> list[Point]:
    """A curva de aprendizagem com cross-fitting: para cada semente, as partes mudam; em
    cada ponto n, o aluno treina com n labels do professor sorteados das outras partes
    (todos, no último ponto) e prevê a parte que ficou de fora."""
    idx = {e.key: i for i, e in enumerate(examples)}
    out: dict[str, Point] = {}
    order: list[str] = []
    for seed in seeds:
        folds = assign_folds(examples, FOLDS, seed)
        pools = {
            k: [
                idx[e.key]
                for e in examples
                if folds[e.key] != k and trainable(fld, getattr(e, teacher_attr)[fld])
            ]
            for k in range(FOLDS)
        }
        smallest = min(len(v) for v in pools.values())
        for n in curve_points(smallest, points):
            name = n if n < smallest else "todos"
            preds = [""] * len(examples)
            for k in range(FOLDS):
                pool = pools[k]
                rng = random.Random(f"{seed}:{name}:{k}")
                train = pool if name == "todos" else sorted(rng.sample(pool, n))
                test = [idx[e.key] for e in examples if folds[e.key] == k]
                y = [getattr(examples[i], teacher_attr)[fld] for i in train]
                for i, p in zip(test, fit_predict(x[train], y, x[test]), strict=True):
                    preds[i] = p
            key = str(name)
            if key not in out:
                out[key] = Point(name, statistics.fmean(len(v) for v in pools.values()))
                order.append(key)
            out[key].preds.append(preds)
    return [out[k] for k in order]


def fixed_split(examples: Sequence[Example], x, fld: str, teacher_attr: str = "teacher"):
    """Treina com o professor nos 150 de afinação e prevê os 196 do teste 2 (as fontes
    mudam: o treino é quase todo Unstop, o teste quase todo Luma)."""
    train = [
        i
        for i, e in enumerate(examples)
        if e.split == "" and trainable(fld, getattr(e, teacher_attr)[fld])
    ]
    test = [i for i, e in enumerate(examples) if e.split == "test2"]
    y = [getattr(examples[i], teacher_attr)[fld] for i in train]
    return train, test, fit_predict(x[train], y, x[test])


# ── O relatório ─────────────────────────────────────────────────────────────


def _score(golds: list[str], preds: list[list[str]], fld: str, ci: bool = True) -> dict:
    f1s = [f1_macro(golds, p, CLASSES[fld]) for p in preds]
    out = {
        "f1": statistics.fmean(f1s),
        "f1_min": min(f1s),
        "f1_max": max(f1s),
        "acc": statistics.fmean(accuracy(golds, p) for p in preds),
    }
    if ci:
        out["ci"] = bootstrap_ci(golds, preds, CLASSES[fld])
    return out


def _fidelity(examples, preds: list[list[str]], fld: str) -> float:
    """F1 macro do aluno contra o professor (nos itens com label do professor)."""
    keep = [i for i, e in enumerate(examples) if trainable(fld, e.teacher[fld])]
    ref = [examples[i].teacher[fld] for i in keep]
    return statistics.fmean(f1_macro(ref, [p[i] for i in keep], CLASSES[fld]) for p in preds)


def _pct(v: float) -> str:
    return f"{v:.0%}"


def _f1cell(s: dict) -> str:
    lo, hi = s["ci"]
    return f"{s['f1']:.2f} [{lo:.2f}–{hi:.2f}]"


def latency(embedder, clfs: dict, examples: Sequence[Example]) -> dict:
    """ms por item a classificar um item sozinho (embeddings + 2 regressões), e o débito
    com todos de uma vez."""
    from radar.enrich.run import percentile

    per = []
    for e in examples:
        t0 = time.perf_counter()
        v = embedder.encode_docs([e.text])
        for clf in clfs.values():
            clf.predict(v)
        per.append(round((time.perf_counter() - t0) * 1000))
    t0 = time.perf_counter()
    v = embedder.encode_docs([e.text for e in examples])
    for clf in clfs.values():
        clf.predict(v)
    batch = (time.perf_counter() - t0) * 1000 / len(examples)
    return {
        "p50_ms": percentile(per, 0.5),
        "p95_ms": percentile(per, 0.95),
        "batch_ms_per_item": round(batch, 1),
        "load_s": round(embedder.load_seconds, 1),
    }


def run(gold_path: Path, db_paths: Sequence[Path], models: Sequence[str]) -> tuple[str, dict]:
    """Corre a D66 de uma ponta à outra. Devolve (relatório em Markdown, números)."""
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    from radar.ml import embed

    t_start = time.perf_counter()
    exs = load_examples(gold_path, db_paths)
    golds = {f: [e.gold[f] for e in exs] for f in FIELDS}
    res: dict = {"n": len(exs), "models": {}, "baselines": {}}
    embs = {}
    for m in models:
        emb = embed.load(m)
        t0 = time.perf_counter()
        embs[m] = (emb, np.asarray(emb.encode_docs([e.text for e in exs])))
        res["models"][m] = {"encode_s": round(time.perf_counter() - t0, 1), "fields": {}}

    for name, attr in (
        ("regras (Fases 1–2)", "rules"),
        ("x4", "teacher_raw"),
        ("x4+pp8", "teacher"),
    ):
        res["baselines"][name] = {
            f: _score(golds[f], [[getattr(e, attr)[f] or "null" for e in exs]], f) for f in FIELDS
        }

    for m, (_, x) in embs.items():
        for f in FIELDS:
            pts = cross_fit(exs, x, f)
            rows = []
            for pt in pts:
                s = _score(golds[f], pt.preds, f)
                s.update(n=pt.n, pool=pt.pool, fidelity=_fidelity(exs, pt.preds, f))
                rows.append(s)
            raw_pts = cross_fit(exs, x, f, teacher_attr="teacher_raw", points=())
            raw = _score(golds[f], raw_pts[-1].preds, f)
            tr, te, pred = fixed_split(exs, x, f)
            gt = [golds[f][i] for i in te]
            shift = _score(gt, [pred], f)
            shift["n_train"], shift["n_test"] = len(tr), len(te)
            teacher_t2 = _score(gt, [[exs[i].teacher[f] or "null" for i in te]], f)
            res["models"][m]["fields"][f] = {
                "curve": rows,
                "raw_teacher": raw,
                "shift": shift,
                "teacher_test2": teacher_t2,
            }

    # Escolha do modelo pré-registada: a maior fidelidade ao professor no ponto "todos",
    # média dos dois campos. Não olha para o gold. Empate → o mais pequeno (bge-small).
    def fid(m: str) -> float:
        return statistics.fmean(
            res["models"][m]["fields"][f]["curve"][-1]["fidelity"] for f in FIELDS
        )

    chosen = max(models, key=lambda m: (round(fid(m), 4), m == "bge-small"))
    res["chosen"] = chosen

    # Latência: o aluno final (treinado com todos os labels do professor) no modelo escolhido.
    emb, x = embs[chosen]
    clfs = {}
    for f in FIELDS:
        tr = [i for i, e in enumerate(exs) if trainable(f, e.teacher[f])]
        clf = LogisticRegression(class_weight="balanced", max_iter=5000)
        clf.fit(x[tr], [exs[i].teacher[f] for i in tr])
        clfs[f] = clf
    res["latency"] = latency(emb, clfs, exs)
    res["elapsed_s"] = round(time.perf_counter() - t_start, 1)
    return report(exs, res), res


def report(exs: Sequence[Example], res: dict) -> str:
    n = len(exs)
    split = Counter(e.split or "afinação" for e in exs)
    lines = [
        "# Classificador destilado (T5, D66)",
        "",
        f"Gold: {n} itens ({split.get('afinação', 0)} de afinação, {split.get('test2', 0)} do "
        "teste 2). Itens com texto fora do gold: **0**, por isso o treino é por "
        f"cross-fitting ({FOLDS} partes por grupo de duplicados, {len(SEEDS)} sementes).",
        f"Professor: Gemini {TEACHER_PROMPT} + {TEACHER_PP} (não adotado: falhou a D30 na D58).",
        "",
        "## Classes",
        "",
        "| campo | gold | professor (x4+pp8) |",
        "|---|---|---|",
    ]
    for f in FIELDS:
        g = Counter(e.gold[f] for e in exs)
        t = Counter(e.teacher[f] or "sem extração" for e in exs)
        lines.append(
            f"| {f} | "
            + ", ".join(f"{k} {v}" for k, v in sorted(g.items()))
            + " | "
            + ", ".join(f"{k} {v}" for k, v in sorted(t.items()))
            + " |"
        )
    lines += ["", "## Escolha do modelo de embeddings (fidelidade ao professor, sem o gold)", ""]
    for m, r in res["models"].items():
        fids = [r["fields"][f]["curve"][-1]["fidelity"] for f in FIELDS]
        lines.append(
            f"- {m}: F1 macro contra o professor {fids[0]:.2f} (is_hackathon), "
            f"{fids[1]:.2f} (open_to_portugal); média {statistics.fmean(fids):.2f}; "
            f"embeddings dos {n} itens em {r['encode_s']} s"
        )
    lines += [f"- **Escolhido: {res['chosen']}**", ""]
    for m in [res["chosen"]] + [x for x in res["models"] if x != res["chosen"]]:
        tag = "" if m == res["chosen"] else " (comparação)"
        lines += [f"## Curva de aprendizagem: {m}{tag}", ""]
        for f in FIELDS:
            lines += [
                f"**{f}** (F1 macro contra o gold, média de {len(SEEDS)} sementes, IC de "
                f"bootstrap; as classes do gold: {', '.join(CLASSES[f])})",
                "",
                "| labels de treino | F1 macro [IC 95%] | min–max das sementes | exatidão | "
                "F1 contra o professor |",
                "|---|---|---|---|---|",
            ]
            for s in res["models"][m]["fields"][f]["curve"]:
                nlab = f"todos (~{s['pool']:.0f})" if s["n"] == "todos" else str(s["n"])
                lines.append(
                    f"| {nlab} | {_f1cell(s)} | {s['f1_min']:.2f}–{s['f1_max']:.2f} | "
                    f"{_pct(s['acc'])} | {s['fidelity']:.2f} |"
                )
            lines.append("")
    lines += [
        "## Comparação no gold (346 itens)",
        "",
        "| | " + " | ".join(f"{f}: F1 macro [IC] · exatidão" for f in FIELDS) + " |",
        "|---|" + "---|" * len(FIELDS),
    ]
    for name, sc in res["baselines"].items():
        lines.append(
            f"| {name} | "
            + " | ".join(f"{_f1cell(sc[f])} · {_pct(sc[f]['acc'])}" for f in FIELDS)
            + " |"
        )
    ch = res["models"][res["chosen"]]["fields"]
    lines.append(
        f"| aluno {res['chosen']} (todos) | "
        + " | ".join(
            f"{_f1cell(ch[f]['curve'][-1])} · {_pct(ch[f]['curve'][-1]['acc'])}" for f in FIELDS
        )
        + " |"
    )
    lines.append(
        f"| aluno {res['chosen']} com o x4 sem camada | "
        + " | ".join(
            f"{_f1cell(ch[f]['raw_teacher'])} · {_pct(ch[f]['raw_teacher']['acc'])}" for f in FIELDS
        )
        + " |"
    )
    lines += [
        "",
        "## Mudança de fontes: treino nos 150 de afinação, teste nos 196 do teste 2",
        "",
        "| | " + " | ".join(FIELDS) + " |",
        "|---|---|---|",
        f"| aluno {res['chosen']} | "
        + " | ".join(f"{_f1cell(ch[f]['shift'])} · {_pct(ch[f]['shift']['acc'])}" for f in FIELDS)
        + " |",
        "| professor x4+pp8 nos mesmos 196 | "
        + " | ".join(
            f"{_f1cell(ch[f]['teacher_test2'])} · {_pct(ch[f]['teacher_test2']['acc'])}"
            for f in FIELDS
        )
        + " |",
        "",
        "## Latência (CPU, um item de cada vez, os dois campos)",
        "",
        f"- p50 {res['latency']['p50_ms']} ms · p95 {res['latency']['p95_ms']} ms por item; "
        f"em lote, {res['latency']['batch_ms_per_item']} ms por item; carregar o modelo "
        f"{res['latency']['load_s']} s.",
        f"- Tempo total da medição: {res['elapsed_s']} s.",
        "",
    ]
    return "\n".join(lines)
