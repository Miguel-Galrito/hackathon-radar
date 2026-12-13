"""Deduplicação entre fontes com embeddings (Fase 4, D65).

Três métodos, comparados nos mesmos pares, com precisão e revocação medidas contra dois
juízes LLM às cegas (como o gold, D54/D58):

- `regras`: a regra da Fase 2 (`radar.dedup`): o mesmo URL, ou o mesmo dia de início e um
  nome igual ou que começa pelo outro;
- `emb`: só o cosseno dos embeddings do nome, acima de um limiar;
- `comb`: as regras, ou o cosseno acima de um limiar mais baixo **e** as datas compatíveis.

Os limiares foram fixados antes de haver rótulos (D65), a partir da distribuição dos
cossenos entre pares de fontes diferentes: `emb` deixa passar ~0,035% dos pares (~30) e
`comb` usa o percentil 99 com a condição das datas. O modelo principal é o e5-small
(multilingue); o bge-small é a comparação.

A amostra para os juízes é estratificada (pré-registada, semente fixa):
- `censo`: todos os pares que algum método marca como duplicados (a precisão de cada
  método mede-se sobre todos os seus positivos);
- `datas`: pares com as datas compatíveis e nomes pouco parecidos (difíceis: o mesmo
  evento com outro nome?);
- `perto`: nomes parecidos (acima do limiar `comb` de algum modelo) mas datas que não
  batem (outra edição do mesmo evento?);
- `resto`: todos os outros (fáceis: quase de certeza diferentes).
Nos estratos amostrados, cada par pesa N_estrato / n_estrato, e a precisão e a revocação
são estimativas ponderadas (Horvitz-Thompson) para o universo dos pares entre fontes.

A avaliação (`evaluate`) só lê ficheiros JSON: não precisa do torch nem da base.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from radar import dedup
from radar.db import Item
from radar.evals import agreement as ag
from radar.evals.bakeoff import wilson
from radar.text import LISBON, local_day, parse_when, url_key

PRIMARY = "e5-small"
MODELS = ("e5-small", "bge-small")


@dataclass(frozen=True)
class Thresholds:
    emb: float  # só embeddings
    comb: float  # combinado: com as datas compatíveis


# Fixados a 13 dez, sem rótulos (D65): `emb` ≈ os 30 pares mais parecidos de 91 315
# (percentil 99,965); `comb` ≈ o percentil 99 dos cossenos entre fontes diferentes.
THRESHOLDS = {
    "e5-small": Thresholds(emb=0.95, comb=0.89),
    "bge-small": Thresholds(emb=0.90, comb=0.81),
}
DATE_TOL_DAYS = 1
SEED = 20261213
BATCH_SIZE = 25
SAMPLE_SIZES = {"datas": 40, "perto": 25, "resto": 16}  # o censo entra todo
STRATA = ("censo", "datas", "perto", "resto")
EXCERPT_CHARS = 300
LABELS = ("sim", "não", "incerto")


# ── Pares e métodos ─────────────────────────────────────────────────────────


def _day(s: str | None, end: bool = False):
    w = parse_when(s, end=end)
    return local_day(w) if w else None


def dates_ok(a: Item, b: Item, tol: int = DATE_TOL_DAYS) -> bool:
    """As datas não se contradizem: o dia de fim é o mesmo (±tol) e, se as duas fontes dão
    o dia de início, também. O fim existe em todas as fontes; o Unstop não dá o início."""
    ea, eb = _day(a.ends_at, True), _day(b.ends_at, True)
    if ea is None or eb is None or abs((ea - eb).days) > tol:
        return False
    sa, sb = _day(a.starts_at), _day(b.starts_at)
    return sa is None or sb is None or abs((sa - sb).days) <= tol


def features(a: Item, b: Item, cos: dict[str, float]) -> dict:
    """O que os métodos precisam de saber sobre um par (sem o texto)."""
    return {
        "cos": {m: round(float(v), 4) for m, v in cos.items()},
        "rule": dedup._same(a, b),
        "url_same": bool(url_key(a.url)) and url_key(a.url) == url_key(b.url),
        "dates_ok": dates_ok(a, b),
    }


def predict(f: dict, thresholds: dict[str, Thresholds] = THRESHOLDS) -> dict[str, bool]:
    """A decisão de cada método (`regras`, `emb:<modelo>`, `comb:<modelo>`) para um par."""
    out = {"regras": bool(f["rule"])}
    for m, t in thresholds.items():
        c = f["cos"].get(m)
        if c is None:
            continue
        out[f"emb:{m}"] = c >= t.emb
        out[f"comb:{m}"] = bool(f["rule"]) or (c >= t.comb and bool(f["dates_ok"]))
    return out


def stratum(f: dict, thresholds: dict[str, Thresholds] = THRESHOLDS) -> str:
    if any(predict(f, thresholds).values()):
        return "censo"
    if f["dates_ok"]:
        return "datas"
    if any(f["cos"].get(m, -1) >= t.comb for m, t in thresholds.items()):
        return "perto"
    return "resto"


def cross_source_pairs(items: list[Item]) -> list[tuple[int, int]]:
    return [
        (i, j)
        for i in range(len(items))
        for j in range(i + 1, len(items))
        if items[i].source != items[j].source
    ]


def sample_pairs(
    strata: dict[tuple[int, int], str],
    sizes: dict[str, int] = SAMPLE_SIZES,
    seed: int = SEED,
) -> tuple[list[tuple[int, int]], dict[str, dict[str, int]]]:
    """O censo todo e uma amostra aleatória simples de cada outro estrato (semente fixa).
    Devolve (pares escolhidos, {estrato: {"population": N, "sampled": n}})."""
    rng = random.Random(seed)
    by: dict[str, list[tuple[int, int]]] = {s: [] for s in STRATA}
    for p, s in sorted(strata.items()):
        by[s].append(p)
    chosen: list[tuple[int, int]] = []
    info = {}
    for s in STRATA:
        pop = by[s]
        take = pop if s == "censo" else rng.sample(pop, min(sizes.get(s, 0), len(pop)))
        chosen += sorted(take)
        info[s] = {"population": len(pop), "sampled": len(take)}
    return chosen, info


def build(conn, models: tuple[str, ...] = MODELS) -> dict:
    """Da base aos pares: embeddings dos nomes, cossenos, métodos e estratos.

    Precisa do grupo `ml` (numpy e sentence-transformers). Devolve um dicionário com
    `items`, `texts`, `feats` e `strata` (por par de índices), `positives` e os tempos."""
    import time

    from radar import db
    from radar.enrich import source_text
    from radar.ml import embed

    items = db.load_items(conn)
    texts = {st.key: st.text for st in source_text.load(conn, min_chars=0)}
    pairs = cross_source_pairs(items)
    cos: dict[str, dict[tuple[int, int], float]] = {}
    timing = {}
    for m in models:
        e = embed.load(m)
        t0 = time.perf_counter()
        v = e.encode([it.name for it in items])
        sim = v @ v.T
        timing[m] = {
            "load_s": round(e.load_seconds, 2),
            "encode_s": round(time.perf_counter() - t0, 2),
        }
        cos[m] = {(i, j): float(sim[i, j]) for i, j in pairs}
    feats = {
        (i, j): features(items[i], items[j], {m: cos[m][(i, j)] for m in models}) for i, j in pairs
    }
    strata = {p: stratum(f) for p, f in feats.items()}
    return {
        "items": items,
        "texts": texts,
        "feats": feats,
        "strata": strata,
        "positives": positives(list(feats.values())),
        "timing": timing,
    }


def pairs_report(built: dict, info: dict[str, dict[str, int]], meta: dict) -> str:
    """Resumo do universo e da amostra, sem rótulos (out/ml-dedup-pares.md)."""
    items = built["items"]
    lines = [
        "# Deduplicação entre fontes: pares para os juízes (D65)",
        "",
        f"Base: `{meta['db']}` · {len(items)} itens · {len(built['feats'])} pares entre "
        f"fontes diferentes · semente {SEED}",
        "",
        "## Positivos de cada método no universo (sem rótulos)",
        "",
        "| método | pares marcados |",
        "|---|---|",
    ]
    for m, c in sorted(built["positives"].items()):
        lines.append(f"| {m} | {c} |")
    lines += [
        "",
        "## Estratos",
        "",
        "| estrato | população | para os juízes | peso |",
        "|---|---|---|---|",
    ]
    for s in STRATA:
        i = info[s]
        w = i["population"] / i["sampled"] if i["sampled"] else 0
        lines.append(f"| {s} | {i['population']} | {i['sampled']} | {w:.1f} |")
    lines += ["", "## Tempos (CPU)", ""]
    for m, t in built["timing"].items():
        lines.append(f"- {m}: carregar {t['load_s']} s; {len(items)} nomes em {t['encode_s']} s")
    return "\n".join(lines) + "\n"


# ── Lotes para os juízes ────────────────────────────────────────────────────


def _when(s: str | None) -> str | None:
    if not s:
        return None
    if len(s) == 10:
        return s
    w = parse_when(s)
    return w.astimezone(LISBON).strftime("%Y-%m-%d %H:%M") + " (Lisboa)"


def side(it: Item, text: str | None) -> dict:
    """O que o juiz vê de um lado do par: factos e um excerto curto do texto da fonte."""
    excerpt = None
    if text:
        t = " ".join(text.split())
        excerpt = t[:EXCERPT_CHARS] + ("…" if len(t) > EXCERPT_CHARS else "")
    return {
        "name": it.name,
        "source": it.source,
        "starts": _when(it.starts_at),
        "ends": _when(it.ends_at),
        "registration_deadline": _when(it.registration_deadline),
        "location": it.location,
        "organizers": list(it.organizers),
        "url": it.url,
        "excerpt": excerpt,
    }


def make_batches(
    chosen: list[tuple[int, int]],
    items: list[Item],
    texts: dict[tuple[str, str], str],
    feats: dict[tuple[int, int], dict],
    strata: dict[tuple[int, int], str],
    info: dict[str, dict[str, int]],
    meta: dict,
    seed: int = SEED,
    batch_size: int = BATCH_SIZE,
) -> tuple[list[list[dict]], dict]:
    """Baralha os pares (os estratos não ficam por ordem), sorteia o lado A/B, dá ids
    opacos (d001…) e corta em lotes. Devolve (lotes, mapa)."""
    rng = random.Random(seed + 1)
    order = list(chosen)
    rng.shuffle(order)
    batches: list[list[dict]] = []
    pairs_map: dict[str, dict] = {}
    for n, (i, j) in enumerate(order, start=1):
        a, b = (items[i], items[j]) if rng.random() < 0.5 else (items[j], items[i])
        pid = f"d{n:03d}"
        row = {
            "id": pid,
            "a": side(a, texts.get(a.key)),
            "b": side(b, texts.get(b.key)),
        }
        if (n - 1) % batch_size == 0:
            batches.append([])
        batches[-1].append(row)
        s = strata[(i, j)]
        f = feats[(i, j)]
        pairs_map[pid] = {
            "batch": f"d{len(batches)}",
            "a": f"{a.source}:{a.source_id}",
            "b": f"{b.source}:{b.source_id}",
            "stratum": s,
            "weight": info[s]["population"] / info[s]["sampled"],
            **f,
            "pred": predict(f),
        }
    mapa = {"meta": {**meta, "strata": info, "seed": seed}, "pairs": pairs_map}
    return batches, mapa


def write_batches(folder: Path, batches: list[list[dict]], mapa: dict, force: bool = False):
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "mapa.json").exists() and not force:
        raise FileExistsError(
            f"{folder / 'mapa.json'} já existe: os lotes não se refazem depois de sorteados "
            "(usa --force só se nenhum juiz começou)"
        )
    for k, rows in enumerate(batches, start=1):
        lines = [json.dumps(r, ensure_ascii=False) for r in rows]
        (folder / f"d{k}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (folder / "mapa.json").write_text(
        json.dumps(mapa, ensure_ascii=False, indent=1, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )


# ── Saídas dos juízes ───────────────────────────────────────────────────────

OUT_KEYS = ["id", "same", "reason"]


def norm_label(v) -> str | None:
    s = str(v or "").strip().lower()
    return {"sim": "sim", "não": "não", "nao": "não", "incerto": "incerto"}.get(s)


def check_output(batch: list[dict], out: list[dict]) -> list[str]:
    """Problemas de formato na saída de um juiz (não diz se a marcação está certa)."""
    probs = []
    if [r["id"] for r in batch] != [r.get("id") for r in out]:
        probs.append("os ids ou a ordem não batem com o lote")
    for r in out:
        rid = r.get("id")
        if list(r) != OUT_KEYS:
            probs.append(f"{rid}: chaves {list(r)} (esperado {OUT_KEYS})")
            continue
        if norm_label(r["same"]) is None:
            probs.append(f"{rid}: same={r['same']!r} (sim, não ou incerto)")
        if not isinstance(r["reason"], str) or not r["reason"].strip():
            probs.append(f"{rid}: falta o porquê (reason)")
        elif len(r["reason"]) > 300:
            probs.append(f"{rid}: reason com mais de 300 caracteres")
    return probs


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def load_judge(folder: Path, suffix: str) -> dict[str, str]:
    """{id: "sim"|"não"|"incerto"} de todos os `d*.<suffix>.jsonl` da pasta."""
    out: dict[str, str] = {}
    for f in sorted(folder.glob(f"d*.{suffix}.jsonl")):
        for r in read_jsonl(f):
            lab = norm_label(r.get("same"))
            if lab is not None:
                out[r["id"]] = lab
    return out


def reference(
    opus: dict[str, str], sonnet: dict[str, str], decided: dict[str, str] | None = None
) -> dict[str, str | None]:
    """O rótulo de referência: "sim"/"não" quando os dois juízes concordam nisso; senão a
    decisão do Miguel (`decided`), se houver; senão None (por resolver)."""
    decided = decided or {}
    ref: dict[str, str | None] = {}
    for pid in sorted(set(opus) | set(sonnet)):
        a, b = opus.get(pid), sonnet.get(pid)
        if pid in decided and norm_label(decided[pid]) in ("sim", "não"):
            ref[pid] = norm_label(decided[pid])
        elif a == b and a in ("sim", "não"):
            ref[pid] = a
        else:
            ref[pid] = None
    return ref


# ── Precisão e revocação ponderadas ─────────────────────────────────────────


@dataclass
class Rate:
    """Uma proporção ponderada com IC de Wilson no n efetivo de Kish ((Σw)²/Σw²).
    Com todos os pesos iguais a 1 é o Wilson de sempre."""

    num: float = 0.0
    den: float = 0.0
    sw2: float = 0.0  # Σw² do denominador
    n: int = 0

    def add(self, w: float, hit: bool) -> None:
        self.den += w
        self.sw2 += w * w
        self.n += 1
        if hit:
            self.num += w

    @property
    def value(self) -> float | None:
        return self.num / self.den if self.den else None

    @property
    def n_eff(self) -> float:
        return self.den * self.den / self.sw2 if self.sw2 else 0.0

    @property
    def ci(self) -> tuple[float, float]:
        if not self.den:
            return (0.0, 0.0)
        n = max(1, round(self.n_eff))
        return wilson(round(self.value * n), n)


def precision_recall(
    pairs: dict[str, dict],
    ref: dict[str, str | None],
    method: str,
    populations: dict[str, int] | None = None,
) -> tuple[Rate, Rate]:
    """(precisão, revocação) de um método nos pares com rótulo.

    Com `populations` ({estrato: N}), cada par pesa N_estrato / resolvidos_estrato (os
    por resolver tratam-se como ausentes ao acaso dentro do estrato): é a estimativa
    para o universo. Sem `populations`, todos pesam 1 (a amostra tal como está)."""
    resolved = Counter(p["stratum"] for pid, p in pairs.items() if ref.get(pid) is not None)
    prec, rec = Rate(), Rate()
    for pid, p in pairs.items():
        y = ref.get(pid)
        if y is None:
            continue
        s = p["stratum"]
        w = populations[s] / resolved[s] if populations else 1.0
        pred = bool(p["pred"].get(method))
        if pred:
            prec.add(w, y == "sim")
        if y == "sim":
            rec.add(w, pred)
    return prec, rec


def methods_of(pairs: dict[str, dict]) -> list[str]:
    names: set[str] = set()
    for p in pairs.values():
        names |= set(p["pred"])
    order = ["regras"] + [f"{k}:{m}" for m in MODELS for k in ("emb", "comb")]
    return [m for m in order if m in names]


def judges_agreement(opus: dict[str, str], sonnet: dict[str, str]) -> ag.Agreement:
    ids = sorted(set(opus) & set(sonnet))
    a = [opus[i] for i in ids]
    b = [sonnet[i] for i in ids]
    both = Counter(a) + Counter(b)
    dom = max(both.values()) / (2 * len(a)) if a else 0.0
    return ag.Agreement(
        "same",
        len(a),
        sum(x == y for x, y in zip(a, b, strict=True)),
        ag.cohen_kappa(a, b),
        ag.gwet_ac1(a, b, LABELS),
        dom,
    )


def _fmt_rate(r: Rate) -> str:
    if r.value is None:
        return "—"
    lo, hi = r.ci
    return f"{r.value:.0%} [{lo:.0%}–{hi:.0%}]"


def sweep(
    pairs: dict[str, dict], ref: dict[str, str | None], model: str, populations: dict[str, int]
) -> list[str]:
    """Exploratório: P/R do `emb` e do `comb` com outros limiares. Escolher um limiar
    aqui, depois de ver os rótulos, já não é uma medição: é afinar no teste."""
    lines = [
        f"| limiar ({model}) | emb P | emb R | comb P | comb R |",
        "|---|---|---|---|---|",
    ]
    lo = 0.80 if model == "e5-small" else 0.70
    t = lo
    while t <= 0.991:
        tmp = {}
        for pid, p in pairs.items():
            c = p["cos"].get(model, -1)
            tmp[pid] = {
                **p,
                "pred": {
                    "e": c >= t,
                    "c": bool(p["rule"]) or (c >= t and bool(p["dates_ok"])),
                },
            }
        pe, re_ = precision_recall(tmp, ref, "e", populations)
        pc, rc = precision_recall(tmp, ref, "c", populations)
        cells = [_fmt_rate(x) for x in (pe, re_, pc, rc)]
        lines.append(f"| {t:.2f} | " + " | ".join(cells) + " |")
        t = round(t + 0.02, 2)
    return lines


def evaluate(folder: Path) -> str:
    """O relatório da avaliação: acordo entre juízes e P/R por método (Markdown)."""
    mapa = json.loads((folder / "mapa.json").read_text(encoding="utf-8"))
    pairs = mapa["pairs"]
    opus, sonnet = load_judge(folder, "out"), load_judge(folder, "son")
    dec_path = folder / "decisoes_miguel.json"
    decided = json.loads(dec_path.read_text(encoding="utf-8")) if dec_path.exists() else {}
    ref = reference(opus, sonnet, decided)
    populations = {s: v["population"] for s, v in mapa["meta"]["strata"].items()}
    n = len(pairs)
    lines = [
        "# Deduplicação entre fontes: avaliação (D65)",
        "",
        f"Pares no mapa: {n} · Opus: {len(opus)} · Sonnet: {len(sonnet)} · "
        f"decisões do Miguel: {len(decided)}",
        "",
    ]
    missing = [pid for pid in pairs if pid not in opus or pid not in sonnet]
    if missing:
        lines += [f"**Atenção:** {len(missing)} pares sem as duas marcações.", ""]
    agr = judges_agreement(opus, sonnet)
    if agr.n:
        lines += [
            "## Acordo entre juízes (Opus × Sonnet)",
            "",
            "| n | acordo | kappa | AC1 | categoria dominante | conta | ≥ 0,8 |",
            "|---|---|---|---|---|---|---|",
            f"| {agr.n} | {agr.agree}/{agr.n} ({agr.percent:.0%}) | "
            + (f"{agr.kappa:.2f}" if agr.kappa is not None else "—")
            + " | "
            + (f"{agr.ac1:.2f}" if agr.ac1 is not None else "—")
            + f" | {agr.dominant:.0%} | {agr.metric} | {'sim' if agr.passes else 'não'} |",
            "",
        ]
        cross = Counter((opus.get(p), sonnet.get(p)) for p in sorted(set(opus) & set(sonnet)))
        lines += [
            "Matriz (Opus, Sonnet): "
            + ", ".join(f"{a}/{b}: {c}" for (a, b), c in sorted(cross.items(), key=str)),
            "",
        ]
    res = Counter(v for v in ref.values())
    lines += [
        f"Rótulos de referência: sim {res.get('sim', 0)} · não {res.get('não', 0)} · "
        f"por resolver {res.get(None, 0)}"
        + (" (vão ao Miguel; ver `decisoes_miguel.json`)" if res.get(None) else ""),
        "",
        "## Estratos",
        "",
        "| estrato | população | amostrados | sim | não | por resolver |",
        "|---|---|---|---|---|---|",
    ]
    for s, info in mapa["meta"]["strata"].items():
        ids = [pid for pid, p in pairs.items() if p["stratum"] == s]
        c = Counter(ref.get(pid) for pid in ids)
        lines.append(
            f"| {s} | {info['population']} | {info['sampled']} | {c.get('sim', 0)} | "
            f"{c.get('não', 0)} | {c.get(None, 0)} |"
        )
    lines += [
        "",
        "## Precisão e revocação por método",
        "",
        "Estimativas ponderadas para o universo dos pares entre fontes (IC de Wilson no n "
        "efetivo). O principal pré-registado é o e5-small; o bge-small é a comparação.",
        "",
        "| método | positivos (universo) | P | R | P na amostra | R na amostra |",
        "|---|---|---|---|---|---|",
    ]
    pop_pos = mapa["meta"].get("positives", {})
    for m in methods_of(pairs):
        p, r = precision_recall(pairs, ref, m, populations)
        pu, ru = precision_recall(pairs, ref, m)
        lines.append(
            f"| {m} | {pop_pos.get(m, '—')} | {_fmt_rate(p)} | {_fmt_rate(r)} | "
            f"{_fmt_rate(pu)} (n={pu.n}) | {_fmt_rate(ru)} (n={ru.n}) |"
        )
    unresolved = [pid for pid, v in ref.items() if v is None]
    if unresolved:
        lines += ["", "Sensibilidade (os por resolver todos `sim` / todos `não`):", ""]
        for m in methods_of(pairs):
            out = []
            for fill in ("sim", "não"):
                r2 = {k: (v if v is not None else fill) for k, v in ref.items()}
                p, r = precision_recall(pairs, r2, m, populations)
                out.append(f"{fill}: P {_fmt_rate(p)}, R {_fmt_rate(r)}")
            lines.append(f"- {m}: " + " · ".join(out))
    lines += ["", "## Exploratório (não é medição: limiares escolhidos depois dos rótulos)", ""]
    for model in MODELS:
        lines += sweep(pairs, ref, model, populations) + [""]
    return "\n".join(lines)


def positives(feats: list[dict]) -> dict[str, int]:
    """Quantos pares cada método marca no universo (não precisa de rótulos)."""
    c: Counter = Counter()
    for f in feats:
        for m, v in predict(f).items():
            c[m] += bool(v)
    return dict(c)
