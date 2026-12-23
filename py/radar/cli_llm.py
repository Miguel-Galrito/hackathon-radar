"""Comandos da Fase 3 (extração com LLM, gold set e bake-off), chamados pelo radar-py.

radar-py extract    [--db] [--providers gemini,github] [--limit N]
radar-py gold-merge                         lotes do pré-preenchimento → dados/gold/gold.jsonl
radar-py review     [--db] [--port 8765]    página local de revisão do gold
radar-py bakeoff    [--db] [--providers ...] [--limit N] [--write]
                    [--prompt-version x2] [--offline] [--postprocess] [--ablation]
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from radar import db
from radar.evals import gold, judges

REPO = Path(__file__).resolve().parents[1].parent
GOLD_DIR = REPO / "dados" / "gold"
GOLD_PATH = GOLD_DIR / "gold.jsonl"
REPORT_PATH = REPO / "out" / "bakeoff.md"


def _require_extractions(conn: sqlite3.Connection) -> None:
    n = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='extractions'"
    ).fetchone()[0]
    if not n:
        raise db.SchemaError("falta a tabela extractions; corre `go run ./go/cmd/radar migrate`")


def load_adopted_extractions(conn: sqlite3.Connection) -> dict:
    """As extrações do modelo adotado (vazio se não há modelo ou tabela)."""
    from radar.enrich import adoption, run

    try:
        _require_extractions(conn)
    except db.SchemaError:
        return {}
    a = adoption.load()
    models = a.models()
    if not models:
        return {}
    preds = run.load_current(conn, models, a.prompt_version)
    if a.postprocess:
        from radar.enrich import postprocess, source_text

        if a.postprocess not in postprocess.RULESETS:
            raise ValueError(f"adotado com {a.postprocess}, que o código não conhece")
        items = {it.key: it for it in db.load_items(conn)}
        texts = {st.key: st.text for st in source_text.load(conn)}
        preds, _ = postprocess.apply_all(preds, items, texts, postprocess.RULESETS[a.postprocess])
    return preds


def cmd_extract(args: argparse.Namespace) -> int:
    from radar.enrich import adoption, llm, run, source_text

    conn = db.connect(args.db)
    _require_extractions(conn)
    names = args.providers.split(",") if args.providers else []
    chain = (
        [llm.PROVIDERS[n].with_env_overrides() for n in names] if names else adoption.load().chain()
    )
    if not chain:
        print("nenhum modelo adotado nem --providers: nada a fazer (DECISOES D30)")
        return 0
    texts = source_text.load(conn)
    if getattr(args, "ids", None):
        # Só os itens da lista (ex.: o teste 2, D58), para não gastar a quota no resto.
        wanted = set(Path(args.ids).read_text(encoding="utf-8").split())
        texts = [st for st in texts if f"{st.source}:{st.source_id}" in wanted]
        print(f"--ids: {len(texts)} de {len(wanted)} itens da lista têm texto nesta base")
    elif not getattr(args, "include_past", False):
        # Um evento que já acabou ou com as inscrições fechadas nunca entra no ranking:
        # não se gasta uma chamada com ele (D74). As datas vêm do ingest, não da LLM.
        gone = past_or_closed(db.load_items(conn), datetime.now(UTC))
        before = len(texts)
        texts = [st for st in texts if st.key not in gone]
        if before != len(texts):
            print(f"{before - len(texts)} itens já passaram ou fecharam: ficam sem extração")
        texts = by_ranking(conn, texts)
    version = getattr(args, "prompt_version", None) or llm.PROMPT_VERSION
    max_min = getattr(args, "max_minutes", None)
    stats = run.run(
        conn,
        texts,
        [llm.LLM(p, version=version) for p in chain],
        limit=args.limit,
        max_seconds=max_min * 60 if max_min else None,
    )
    print(
        f"extract: {stats.candidates} itens com texto · {stats.skipped} já extraídos · "
        f"{stats.calls} chamadas · ok {stats.ok} · inválidas {stats.invalid} · "
        f"erros {stats.error} · failovers {stats.failovers} · p95 {stats.p95_ms()} ms"
    )
    for u in stats.unavailable:
        print(f"  indisponível: {u}")
    return 0


def by_ranking(conn: sqlite3.Connection, texts: list) -> list:
    """Os textos pela ordem em que contam (D82): primeiro os eventos abertos, do melhor
    lugar para o pior, e depois os outros. A quota grátis do dia pode não chegar a todos.
    Usa o perfil genérico, o do site e do cron."""
    from radar import cli, profile, rank

    prof = profile.load(cli.REPO / "perfil.example.yaml", "generico")
    ctx = cli.ranking_context(conn, prof, datetime.now(UTC))
    ranked = rank.rank_items(db.load_items(conn), ctx)
    place = {r.item.key: r.rank for r in ranked if r.rank is not None}
    return sorted(texts, key=lambda st: (place.get(st.key, 10**9), st.key))


def past_or_closed(items: list, now: datetime) -> set[tuple[str, str]]:
    """As chaves dos eventos que já acabaram ou têm as inscrições fechadas, pelas datas
    do ingest. Sem datas, o item fica (na dúvida, extrai-se)."""
    from radar.text import parse_when

    out = set()
    for it in items:
        end = parse_when(it.ends_at, end=True) or parse_when(it.submission_deadline, end=True)
        reg = parse_when(it.registration_deadline, end=True)
        if (end is not None and end < now) or (reg is not None and reg < now):
            out.add(it.key)
    return out


def cmd_gold_merge(_: argparse.Namespace) -> int:
    from radar.evals import gold

    items = gold.merge_prefill(GOLD_DIR / "prefill", gold.load(GOLD_PATH), "claude (Claude Code)")
    gold.save(GOLD_PATH, items)
    rev = sum(g.reviewed for g in items)
    doubts = sum(bool(g.problems) for g in items)
    print(f"gold: {len(items)} itens, {rev} revistos, {doubts} com dúvidas")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    from radar.enrich import source_text
    from radar.evals import gold, review

    conn = db.connect(args.db)
    sts = source_text.load(conn)
    texts = {f"{st.source}:{st.source_id}": st for st in sts}
    items = gold.load(GOLD_PATH)
    if args.split in ("dev", "test"):
        current = [texts[gid] for g in items
                   if (gid := f"{g.source}:{g.source_id}") in texts
                   and gold.in_split(g, args.split)]  # fmt: skip
        dev, test = gold.split(current)
        chosen = dev if args.split == "dev" else test
        only = {f"{k[0]}:{k[1]}" for k in (getattr(x, "key", x) for x in chosen)}
    else:
        # "all" é a afinação (sem os testes por medir); "test2", "test3"… só esse teste.
        only = {f"{g.source}:{g.source_id}" for g in items if gold.in_split(g, args.split)}
    if args.ids:
        wanted = set(Path(args.ids).read_text(encoding="utf-8").split())
        only = wanted if only is None else only & wanted
    fields = ("is_hackathon", "eligibility", "format") if args.fast else None
    review.serve(review.Store(GOLD_PATH, texts, only, fields), port=args.port)
    return 0


def _call_stats(
    conn: sqlite3.Connection, rep, provider, model: str, keys: set, prompt_version: str
) -> None:
    for r in conn.execute(
        """SELECT e.source, e.source_id, e.status, e.quotes_total, e.quotes_found,
                  e.latency_ms, e.http_429 FROM extractions e
           JOIN hackathons h ON h.source = e.source AND h.source_id = e.source_id
                            AND h.content_hash = e.content_hash
           WHERE e.provider = ? AND e.model = ? AND e.prompt_version = ?""",
        (provider, model, prompt_version),
    ):
        if (r["source"], r["source_id"]) not in keys:
            continue
        rep.http_429 += r["http_429"] or 0
        if r["status"] == "invalid":
            rep.invalid += 1
        if r["status"] == "ok":
            rep.quotes_total += r["quotes_total"] or 0
            rep.quotes_found += r["quotes_found"] or 0
            rep.latencies_ms.append(r["latency_ms"] or 0)


def rules_baseline(texts: dict, items: dict, gold_keys) -> dict:
    """O que as regras das Fases 1–2 já diziam, no formato da extração:
    - tudo o que passou o filtro do Go é hackathon;
    - a regra de texto das rondas regionais diz open_to_portugal=False;
    - a equipa vem dos campos estruturados da fonte (team_min/team_max);
    - as horas vêm da regra do ranking (duração do evento presencial, senão 25 h)."""
    from radar.enrich.schema import Extraction
    from radar.rank import (
        HOURS_IN_PERSON_MAX,
        HOURS_IN_PERSON_MIN,
        HOURS_ML,
        HOURS_REMOTE,
        _restricted_by_text,
    )
    from radar.text import parse_when

    out = {}
    for key in gold_keys:
        st, it = texts.get(key), items.get(key)
        restricted = bool(st and _restricted_by_text(st.text))
        team = {}
        if it is not None and (it.team_min or it.team_max):
            team = {"min": it.team_min, "max": it.team_max, "quote": "(fonte)"}
        hours = HOURS_ML if it is not None and it.kind == "ml_competition" else HOURS_REMOTE
        if it is not None and it.format in ("in_person", "hybrid"):
            a, b = parse_when(it.starts_at), parse_when(it.ends_at, end=True)
            if a and b:
                h = (b - a).total_seconds() / 3600
                hours = min(max(h, HOURS_IN_PERSON_MIN), HOURS_IN_PERSON_MAX)
        out[key] = Extraction.model_validate(
            {
                "is_hackathon": {"value": True, "kind": "hackathon", "quote": "(filtro)"},
                "eligibility": {"open_to_portugal": False, "quote": "(regra)"}
                if restricted
                else {},
                "team": team,
                "hours": {"value": round(hours), "quote": "(regra)"},
            }
        )
    return out


def _fmt_report(
    reports,
    verdicts,
    detections,
    restricted,
    reviewed: int,
    total: int,
    adopted,
    adjudicated: int = 0,
    fields: tuple[str, ...] | None = None,
    judged: str = "",
) -> str:
    from radar.evals.bakeoff import CRITICAL_FIELDS, FIELDS

    fields = fields or FIELDS

    lines = [
        f"# Bake-off ({datetime.now(UTC):%Y-%m-%d %H:%M} UTC)",
        "",
        # Num teste novo (D58, D70) não há LLM-juiz da D41: `judged` já diz quem marcou.
        f"Gold: {total} itens do {judged}"
        if judged
        else f"Gold: {total} itens, **{reviewed} revistos por um humano**, "
        f"{adjudicated} com desacordos adjudicados por um LLM-juiz (D41)."
        + ("" if reviewed else " Sem revisão humana, os números são provisórios."),
        "",
        "| Campo | " + " | ".join(r.name for r in reports) + " |",
        "|---|" + "---|" * len(reports),
    ]
    for f in fields:
        cells = []
        for r in reports:
            fs = r.fields[f]
            lo, hi = fs.ci
            cells.append(f"{fs.accuracy:.0%} [{lo:.0%}–{hi:.0%}] (n={fs.n})")
        star = " ⭐" if f in CRITICAL_FIELDS else ""
        lines.append(f"| {f}{star} | " + " | ".join(cells) + " |")
    for f in ("eligibility.open_to_portugal", "hours"):
        cells = []
        for r in reports:
            a = r.abstention.get(f)
            cells.append(f"{a.coverage:.0%} · {a.precision:.0%}" if a and a.n else "—")
        lines.append(f"| {f}: decide · certo quando decide | " + " | ".join(cells) + " |")
    lines += [
        "| cobertura | " + " | ".join(f"{r.coverage:.0%}" for r in reports) + " |",
        "| citações válidas | " + " | ".join(f"{r.quote_validity:.0%}" for r in reports) + " |",
        "| inválidas | " + " | ".join(f"{r.invalid_rate:.0%}" for r in reports) + " |",
        "| p95 (ms) | " + " | ".join(str(r.p95_ms()) for r in reports) + " |",
        "| 429 | " + " | ".join(str(r.http_429) for r in reports) + " |",
        "| 'não é hackathon' P / R | "
        + " | ".join(f"{d.precision:.0%} / {d.recall:.0%}" for d in detections)
        + " |",
        "| 'restrito, exclui PT' P / R | "
        + " | ".join(f"{d.precision:.0%} / {d.recall:.0%}" for d in restricted)
        + " |",
        "",
        "## Regra de adoção (D30)",
        "",
    ]
    for v in verdicts:
        lines.append(f"- **{v.name}**: {'passa' if v.passed else 'não passa'}")
        lines += [f"  - {x}" for x in v.reasons]
    lines += ["", f"Adotado: {adopted[0]} · failover: {adopted[1]}", ""]
    return "\n".join(lines)


def _sources(conns: list, gold_hash: dict) -> tuple[dict, dict, list[dict], dict]:
    """Os textos e as linhas `hackathons` de uma ou mais bases.

    Com várias bases (`--also-db`), cada chave vem da 1.ª base cujo texto tem o
    content_hash do gold (o mesmo bruto, logo o mesmo texto); se nenhuma o tiver, da
    1.ª que tem a chave. Com uma só base, é tudo dessa base, como sempre. Devolve
    (textos, itens, textos de cada base, índice da base de cada texto)."""
    from radar.enrich import source_text

    per_db = [{st.key: st for st in source_text.load(c)} for c in conns]
    rows = [{it.key: it for it in db.load_items(c)} for c in conns]
    texts: dict = {}
    owner: dict = {}
    for i, by_key in enumerate(per_db):
        for k, st in by_key.items():
            want = gold_hash.get(k)
            if k not in texts or (texts[k].content_hash != want and st.content_hash == want):
                texts[k], owner[k] = st, i
    items: dict = {}
    for r in reversed(rows):
        items.update(r)
    for k, i in owner.items():
        if k in rows[i]:
            items[k] = rows[i][k]
    return texts, items, per_db, owner


def _predictions(conns: list, per_db: list[dict], ref_hash: dict, models, version: str):
    """As extrações dos itens do gold: de cada item, a da 1.ª base onde ele tem o
    content_hash do gold e uma extração ok desta versão. Devolve (previsões, índice
    da base de cada uma). Com uma só base, é o `run.load_current` dos itens do gold."""
    from radar.enrich import run

    preds: dict = {}
    owner: dict = {}
    for i, c in enumerate(conns):
        for k, v in run.load_current(c, models, version).items():
            st = per_db[i].get(k)
            if k in ref_hash and k not in preds and st and st.content_hash == ref_hash[k]:
                preds[k], owner[k] = v, i
    return preds, owner


def _score(name: str, preds: dict, ref: dict, full: set | None = None):
    """`bakeoff.score`, mas os campos que os juízes dos testes novos não marcam (equipa,
    horas, prémios, patrocinadores…) só se medem nos itens `full`, os que têm esses
    campos no gold (os sem divisão). Nos itens de um teste gasto estão vazios (D58)."""
    from radar.evals import bakeoff

    rep = bakeoff.score(name, preds, ref)
    if full is not None and len(full) < len(ref):
        sub = bakeoff.score(name, preds, {k: v for k, v in ref.items() if k in full})
        for f in rep.fields:
            if f not in JUDGED_REPORT_FIELDS:
                rep.fields[f] = sub.fields[f]
        for f in rep.abstention:
            if f not in JUDGED_REPORT_FIELDS:
                rep.abstention[f] = sub.abstention[f]
    return rep


def cmd_bakeoff(args: argparse.Namespace) -> int:
    from radar.enrich import adoption, llm, postprocess, run
    from radar.enrich.schema import PROMPT_VERSION
    from radar.evals import bakeoff, decisions, gold

    version = args.prompt_version or PROMPT_VERSION
    # Só se chama o modelo para a versão atual do prompt, e nunca com --offline:
    # as outras versões medem-se sobre as respostas guardadas.
    offline = args.offline or version != PROMPT_VERSION
    also = list(getattr(args, "also_db", None) or [])
    if also and not offline:
        print("--also-db só mede respostas guardadas: junta --offline")
        return 2
    conns = [db.connect(p) for p in (args.db, *also)]
    for c in conns:
        _require_extractions(c)
    conn = conns[0]
    items = gold.load(GOLD_PATH)
    if not items:
        print(f"sem gold em {GOLD_PATH}; corre `radar-py gold-merge`")
        return 2
    gold_hash = {g.key: g.content_hash for g in items}
    texts, items_by_key, per_db, text_owner = _sources(conns, gold_hash)
    current = [g for g in items if g.key in texts and texts[g.key].content_hash == g.content_hash]
    # Os testes novos (D58, D70) são conjuntos à parte: um teste por medir nunca entra no
    # dev, no teste antigo nem em "all" (a afinação), e só se mede com --split <teste>.
    # Um teste gasto (o test2 desde a D68) conta como afinação em "all".
    judged = gold.TESTS.get(args.split)
    current = [g for g in current if gold.in_split(g, args.split)]
    reviewed = [g for g in current if g.reviewed]
    # A referência é sempre o gold todo: os itens revistos entram com as correções
    # humanas. (Antes: "só os revistos, se houver", o que com 20 revistos mudava a
    # referência e a própria divisão dev/teste; D50.)
    ref = {g.key: g.extraction() for g in current}
    # O que conta como "revisto" para a regra D30. Com --count-adjudicated, os itens
    # adjudicados pelo LLM-juiz também contam: é a decisão do Miguel na D41.
    n_reviewed = len(reviewed) + (
        sum(1 for g in current if g.adjudicated_by and not g.reviewed)
        if getattr(args, "count_adjudicated", False)
        else sum(
            1
            for g in current
            if (
                g.adjudicated_by == OPUS_LABELER
                or g.adjudicated_by.startswith(judges.VALIDATED_PREFIXES)
            )
            and not g.reviewed
        )
        if getattr(args, "count_validated", False)
        else 0
    )
    if judged:
        spent = " (gasto: só reproduz a medição)" if args.split in gold.SPENT_TESTS else ""
        print(f"{judged.title}: {len(ref)} itens; medem-se só os campos que os juízes "
              f"marcaram{spent}")  # fmt: skip
    elif args.split != "all":
        dev, test = gold.split([texts[g.key] for g in current])
        chosen = dev if args.split == "dev" else test
        ref = {k: v for k, v in ref.items() if k in chosen}
        print(f"divisão {args.split}: {len(ref)} itens do gold")
    else:
        print(f"afinação (--split all): {len(ref)} itens do gold, os sem divisão e os dos "
              f"testes gastos ({', '.join(gold.SPENT_TESTS)})")  # fmt: skip
    if args.sample:
        # Amostra estratificada do gold (mesma semente), para modelos lentos.
        keep = {st.key for st in gold.sample([texts[k] for k in ref], n=args.sample)}
        ref = {k: v for k, v in ref.items() if k in keep}
        print(f"amostra estratificada: {len(ref)} itens do gold")
    sample = [texts[k] for k in sorted(ref)]
    ref_hash = {g.key: g.content_hash for g in current if g.key in ref}
    # Os itens com todos os campos no gold (os sem divisão); os outros só têm os que os
    # juízes marcam. Em "all", os outros campos medem-se só nestes (como na D68).
    full = {g.key for g in current if g.key in ref and not g.split}
    if args.split == "all" and len(full) < len(ref):
        print(f"os campos que os juízes não marcam medem-se só nos {len(full)} itens sem divisão")

    reports, verdicts, detections = [], [], []
    base = rules_baseline(texts, items_by_key, ref)
    dec_rules = decisions.score("regras (Fases 1–2)", base, ref)
    dec_reports: list = []
    rep = _score("regras (Fases 1–2)", base, ref, full)
    rep.answered = len(ref)
    reports.append(rep)
    detections.append(bakeoff.not_hackathon_detection(base, ref))
    restricted_det = [bakeoff.restricted_detection(base, ref)]

    names = [n for n in (args.providers or "").split(",") if n]
    ablation: list[str] = []
    for name in names:
        prov = llm.PROVIDERS[name].with_env_overrides()
        if offline:
            print(f"{name} ({prov.model}): offline, prompt {version}, 0 chamadas")
        else:
            stats = run.run(conn, sample, [llm.LLM(prov)], limit=args.limit)
            print(f"{name} ({prov.model}): {stats.calls} chamadas, {stats.skipped} já feitas")
            for u in stats.unavailable:
                print(f"  indisponível: {u}")
        preds, pred_owner = _predictions(
            conns, per_db, ref_hash, [(prov.name, prov.model)], version
        )
        if len(conns) > 1:
            dbs = [Path(p).name for p in (args.db, *also)]
            got = [sum(o == i for o in pred_owner.values()) for i in range(len(conns))]
            print(f"{name}: respostas por base: "
                  + " · ".join(f"{a} {n}" for a, n in zip(dbs, got, strict=True)))  # fmt: skip
        variants = [(name, preds)]
        if args.postprocess:
            plain = {k: st.text for k, st in texts.items()}
            ppv = args.pp_version or postprocess.PP_VERSION
            rules = postprocess.RULESETS[ppv]
            pp, log = postprocess.apply_all(preds, items_by_key, plain, rules)
            variants.append((f"{name}+{ppv}", pp))
            print(f"{name}+{ppv}: {len(log)} mudanças em {len(preds)} itens")
            if args.ablation:
                ablation += _ablation(name, preds, ref, items_by_key, plain, ppv, full)
        for label, p in variants:
            rep = _score(label, p, ref, full)
            for i, c in enumerate(conns):
                # Cada item conta na base de onde veio a resposta (ou o texto, sem ela).
                keys = {k for k in ref if pred_owner.get(k, text_owner.get(k)) == i}
                _call_stats(c, rep, prov.name, prov.model, keys, version)
            reports.append(rep)
            if args.split in gold.DECISION_RULE_TESTS:
                dec = decisions.score(label, p, ref)
                dec_reports.append(dec)
                verdicts.append(decisions.judge(rep, dec, dec_rules, n_reviewed))
            else:
                verdicts.append(bakeoff.judge(rep, n_reviewed))
            detections.append(bakeoff.not_hackathon_detection(p, ref))
            restricted_det.append(bakeoff.restricted_detection(p, ref))

    adopted = bakeoff.adopt(verdicts)
    judged_line = ""
    if judged:
        by_miguel = sum("+miguel" in g.adjudicated_by for g in current)
        by_opus = sum("+opus-desempata" in g.adjudicated_by for g in current)
        judged_line = (
            f"{judged.title}, marcados por dois juízes LLM às cegas: {by_miguel} com "
            f"desacordos decididos pelo Miguel, {by_opus} desempatados pelo Opus, "
            f"{len(reviewed)} revistos por um humano."
        )
    text = _fmt_report(
        reports,
        verdicts,
        detections,
        restricted_det,
        len(reviewed),
        len(current),
        adopted,
        adjudicated=sum(bool(g.adjudicated_by) for g in current),
        fields=JUDGED_REPORT_FIELDS if judged else None,
        judged=judged_line,
    )
    if args.split in gold.DECISION_RULE_TESTS:
        text = text.replace("## Regra de adoção (D30)", "## Regra de adoção (D80)")
        text += "\n\n" + decisions.table(dec_reports, dec_rules) + "\n"
    text = text.replace(
        "\n\nGold:",
        f"\n\nPrompt {version} · divisão {args.split} ({len(ref)} itens)."
        + (
            f" Para a regra D30 contam {n_reviewed} itens (revistos + adjudicados pelo juiz,"
            " --count-adjudicated)."
            if getattr(args, "count_adjudicated", False)
            else f" Para a regra D30 contam {n_reviewed} itens (revistos + marcados pelos "
            "juízes validados, --count-validated)."
            if getattr(args, "count_validated", False)
            else ""
        )
        + "\n\nGold:",
        1,
    )
    if ablation:
        text += "\n" + "\n".join(ablation) + "\n"
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(text, encoding="utf-8")
    print(text)
    if args.write and args.split in gold.SPENT_TESTS:
        # Um teste gasto já é afinação (D68): reproduz a medição, mas não decide nada.
        print(f"--write ignorado: o {judged.title} está gasto e já não decide a adoção")
    elif args.write and adopted[0]:
        # O nome do vencedor pode trazer a camada ("gemini+pp1"): grava-se à parte.
        win, _, pp_used = adopted[0].partition("+")
        adoption.write(
            adoption.ADOPTED_PATH,
            win,
            adopted[1].partition("+")[0] if adopted[1] else None,
            datetime.now(UTC).strftime("%Y-%m-%d"),
            (
                f"{judged.title}: {len(ref)} itens marcados por dois juízes LLM com os "
                "desacordos decididos pelo Miguel"
                if judged
                else f"bake-off com {len(reviewed)} itens revistos por um humano"
            )
            + (" + adjudicados pelo LLM-juiz" if getattr(args, "count_adjudicated", False) else "")
            + "; relatório em out/bakeoff.md",
            prompt_version=version,
            postprocess=pp_used or None,
        )
        print(f"adotado escrito em {adoption.ADOPTED_PATH}")
    return 0


def _ablation(
    name: str, preds: dict, ref: dict, items: dict, texts: dict, ppv: str, full: set | None = None
) -> list[str]:
    """Cada regra da camada sozinha: quantos itens muda e quantos acertos ganha por campo."""
    from radar.enrich import postprocess

    fields = (
        "is_hackathon",
        "eligibility",
        "eligibility.open_to_portugal",
        "team",
        "hours",
        "sponsors",
        "trains_models",
        "format",
    )
    base = _score(name, preds, ref, full)
    lines = [
        f"## Ablação de {ppv} ({name}): cada regra sozinha",
        "",
        "| Regra | itens mudados | " + " | ".join(fields) + " |",
        "|---|---|" + "---|" * len(fields),
    ]
    for rule in postprocess.RULESETS[ppv]:
        only, log = postprocess.apply_all(preds, items, texts, (rule,))
        rep = _score(name, only, ref, full)
        touched = len({k for k, _ in log})
        cells = [f"{rep.fields[f].correct - base.fields[f].correct:+d}" for f in fields]
        lines.append(f"| {rule} | {touched} | " + " | ".join(cells) + " |")
    return lines


FLAG_PREFIX = "Desacordo com "


def cmd_gold_flag(args: argparse.Namespace) -> int:
    """Marca no gold os campos em que um modelo discorda do pré-preenchimento.

    Não muda nenhum label: só acrescenta notas a `problems`, para a revisão humana
    começar pelos itens onde há mais dúvida. Correr outra vez substitui as notas.
    """
    from radar.enrich import llm, run
    from radar.evals import bakeoff, gold

    conn = db.connect(args.db)
    _require_extractions(conn)
    items = gold.load(GOLD_PATH)
    names = [n for n in args.providers.split(",") if n]
    preds = {}
    for name in names:
        prov = llm.PROVIDERS[name].with_env_overrides()
        preds[name] = run.load_current(conn, [(prov.name, prov.model)])
    flagged = fields = 0
    for g in items:
        # Um teste por medir nunca recebe notas com as respostas do modelo.
        if g.reviewed or not gold.is_tuning(g):
            continue
        g.problems = [p for p in g.problems if not p.startswith(FLAG_PREFIX)]
        ref = g.extraction()
        notes = []
        for name, by_key in preds.items():
            p = by_key.get(g.key)
            if p is None:
                continue
            for f, pv, gv in bakeoff.disagreements(p, ref):
                notes.append(f"{FLAG_PREFIX}{name} em {f}: modelo {pv} · pré {gv}")
        if notes:
            flagged += 1
            fields += len(notes)
            g.problems += notes
    gold.save(GOLD_PATH, items)
    print(f"gold-flag: {flagged} itens com desacordos ({fields} campos) marcados para revisão")
    return 0


def cmd_reverify(args: argparse.Namespace) -> int:
    from radar.enrich import llm, run, source_text

    conn = db.connect(args.db)
    _require_extractions(conn)
    prov = llm.PROVIDERS[args.provider].with_env_overrides()
    s = run.reverify(conn, source_text.load(conn), prov.name, prov.model)
    print(
        f"reverify {prov.name}: {s.rows} extrações · {s.changed} mudaram · "
        f"{s.without_raw} sem resposta bruta · citações {s.quotes_found}/{s.quotes_total}"
    )
    return 0


def cmd_gold_judge(args: argparse.Namespace) -> int:
    """Aplica ao gold as decisões do LLM-juiz (dados/gold/juiz/decisoes_*.jsonl)."""
    import json

    from radar.enrich import source_text
    from radar.evals import gold
    from radar.evals.judge_check import check_decision

    conn = db.connect(args.db)
    texts = {f"{t.source}:{t.source_id}": t.text for t in source_text.load(conn)}
    jdir = GOLD_DIR / "juiz"
    mapping = json.loads((jdir / "mapping.json").read_text(encoding="utf-8"))
    cases, decisions = {}, {}
    for f in sorted(Path(args.batches).glob("judge_*.jsonl")):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                c = json.loads(ln)
                cases[c["id"]] = c
    for f in sorted(jdir.glob("decisoes_*.jsonl")):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                d = json.loads(ln)
                decisions[d["id"]] = d
    bad = [
        (gid, fld, p)
        for gid, d in decisions.items()
        for fld, dd in d["fields"].items()
        for p in check_decision(fld, dd, texts.get(gid, ""))
    ]
    if bad:
        for b in bad[:20]:
            print("problema:", *b)
        return 1
    items = gold.load(GOLD_PATH)
    changed, wins = gold.apply_judgments(items, cases, decisions, mapping, args.judge)
    gold.save(GOLD_PATH, items)
    total = sum(wins.values())
    print(
        f"gold-judge: {len(decisions)} itens adjudicados por {args.judge}, {changed} mudaram; "
        f"{total} campos: Gemini {wins['gemini']}, pré-preenchimento {wins['pre']}, "
        f"ambos {wins['ambos']}, nenhum {wins['nenhum']}"
    )
    return 0


def cmd_gold_merge_fields(args: argparse.Namespace) -> int:
    from radar.evals import gold

    fields = tuple(f for f in args.fields.split(",") if f)
    items = gold.load(GOLD_PATH)
    n = gold.merge_fields(GOLD_DIR / args.dir, items, fields)
    gold.save(GOLD_PATH, items)
    print(f"gold-merge-fields: {n} itens atualizados nos campos {', '.join(fields)}")
    return 0


def cmd_structured_check(args: argparse.Namespace) -> int:
    """Concordância entre a LLM e os campos estruturados do ingest (sem gold)."""
    from radar.enrich import llm, run
    from radar.evals.bakeoff import wilson

    conn = db.connect(args.db)
    _require_extractions(conn)
    prov = llm.PROVIDERS[args.provider].with_env_overrides()
    preds = run.load_current(conn, [(prov.name, prov.model)])
    items = {it.key: it for it in db.load_items(conn)}
    fmt = [0, 0]
    prize = [0, 0]
    for key, ex in preds.items():
        it = items.get(key)
        if it is None:
            continue
        if it.format and ex.format.value:
            fmt[1] += 1
            fmt[0] += it.format == ex.format.value
        totals = ex.prizes.cash_total()
        if it.prize_total and it.prize_currency and it.prize_currency in totals:
            prize[1] += 1
            got = totals[it.prize_currency]
            prize[0] += abs(got - it.prize_total) <= max(0.01 * it.prize_total, 1)
    for name, (k, n) in (("formato", fmt), ("prémio total", prize)):
        lo, hi = wilson(k, n)
        pct = k / n if n else 0.0
        print(f"{name}: {k} de {n} iguais ao ingest ({pct:.0%}, IC 95% {lo:.0%}–{hi:.0%})")
    return 0


def cmd_ensemble_check(args: argparse.Namespace) -> int:
    """Duas versões do prompt nos mesmos itens: concordância, ensemble com abstenção e
    seleção (D49). 0 chamadas: só as respostas guardadas."""
    from radar.enrich import llm, postprocess, run, source_text
    from radar.evals import ensemble, gold
    from radar.evals.bakeoff import field_correct

    conn = db.connect(args.db)
    _require_extractions(conn)
    texts = {st.key: st for st in source_text.load(conn)}
    items = gold.load(GOLD_PATH)
    ref = {
        g.key: g.extraction()
        for g in items
        if g.key in texts
        and texts[g.key].content_hash == g.content_hash
        and gold.in_split(g, args.split)
    }
    if args.split != "all":
        dev, test = gold.split([texts[k] for k in ref])
        chosen = dev if args.split == "dev" else test
        ref = {k: v for k, v in ref.items() if k in chosen}
    prov = llm.PROVIDERS[args.provider].with_env_overrides()
    m = [(prov.name, prov.model)]
    rules = postprocess.RULESETS[args.pp_version]
    hk = {it.key: it for it in db.load_items(conn)}
    plain = {k: st.text for k, st in texts.items()}
    a, _ = postprocess.apply_all(run.load_current(conn, m, args.a), hk, plain, rules)
    b, _ = postprocess.apply_all(run.load_current(conn, m, args.b), hk, plain, rules)
    both = {k: v for k, v in ref.items() if k in a and k in b}
    print(f"ensemble {args.a} × {args.b} + {args.pp_version} · {args.split}: {len(both)} itens")

    print(f"\n| Campo | concordam | exatidão ({args.b}) quando concordam | quando discordam |")
    print("|---|---|---|---|")
    for f in ("is_hackathon", "eligibility", "eligibility.open_to_portugal",
              "eligibility.students_ok", "team", "hours", "trains_models"):  # fmt: skip
        r = ensemble.agreement(a, b, both, f)
        dis = f"{r.disagree_correct}/{r.disagree}" if r.disagree else "—"
        print(f"| {f} | {r.agree}/{r.n} | {r.agree_correct}/{r.agree} | {dis} |")

    print(f"\n| Ensemble (null onde discordam) | acertos em {len(both)}: is_hackathon · "
          "eligibility · open_to_portugal · trains_models |")  # fmt: skip
    print("|---|---|")
    crit = ("is_hackathon", "eligibility", "eligibility.open_to_portugal", "trains_models")

    def hits(p: dict) -> str:
        return " · ".join(str(sum(field_correct(f, p[k], both[k]) for k in both)) for f in crit)

    print(f"| {args.b} + {args.pp_version} sozinho | {hits(b)} |")
    print(f"| {args.a} + {args.pp_version} sozinho | {hits(a)} |")
    for fields in (("open_to_portugal",), ("is_hackathon",), ("students_ok",),
                   ("trains_models",), tuple(ensemble.ABSTAIN_PATHS)):  # fmt: skip
        e = ensemble.abstain_on_disagreement(a, b, fields)
        print(f"| + abstenção em {', '.join(fields)} | {hits(e)} |")

    def strong(q: str | None, pat) -> int:
        return int(q is None or bool(pat.search(postprocess._fold(q))))

    curves = {
        "eligibility": lambda k: (
            int(field_correct("eligibility", a[k], b[k]))
            + strong(b[k].eligibility.quote, postprocess._ELIGIBILITY_CUE)
        ),
        "trains_models": lambda k: (
            int(field_correct("trains_models", a[k], b[k]))
            + strong(b[k].trains_models.quote, postprocess._DELIVERABLE)
        ),
    }
    for f, conf in curves.items():
        print(f"\nSeleção em {f} (confiança = concordância + citação forte, 0–2):")
        print("| confiança ≥ | cobertura | exatidão [IC 95%] |")
        print("|---|---|---|")
        for pt in ensemble.selective_curve(b, both, f, conf):
            lo, hi = pt.ci
            print(f"| {pt.threshold} | {pt.kept}/{pt.n} ({pt.coverage:.0%}) | "
                  f"{pt.correct}/{pt.kept} = {pt.accuracy:.0%} [{lo:.0%}–{hi:.0%}] |")  # fmt: skip
    return 0


def cmd_review_queue(args: argparse.Namespace) -> int:
    from radar.evals import gold

    items = gold.load(GOLD_PATH)
    picked = gold.review_queue(items, n=args.n)
    gold.save(GOLD_PATH, items)
    print(f"review-queue: {len(picked)} decisões do juiz marcadas com ★ para confirmar")
    for gid, fld in picked:
        print(f"  {gid}  {fld}")
    return 0


def judge_agreement(before: list, after: list) -> tuple[int, int, list[str]]:
    """Concordância juiz × humano nos campos ★ que o humano reviu (T3).

    `before`: o gold antes da revisão (com as decisões do juiz); `after`: o gold depois.
    Um campo concorda se o rótulo do juiz e o do humano são "iguais" pela regra do
    bake-off (`field_correct`). Devolve (concordam, total, discordâncias); cada
    discordância diz que lado o juiz tinha escolhido ("pre", "gemini"…), para medir a
    auto-preferência (o juiz e o pré-preenchimento são ambos Claude; D50)."""
    from radar.evals import bakeoff
    from radar.evals.gold import STAR

    prev = {g.key: g for g in before}
    agree = total = 0
    diffs = []
    for g in after:
        b = prev.get(g.key)
        if not g.reviewed or b is None:
            continue
        for p in b.problems:
            if not p.startswith(STAR):
                continue
            fld = p.split("campo ", 1)[1].split(" ", 1)[0]
            side = p.rsplit("escolheu: ", 1)[-1].rstrip(")") if "escolheu: " in p else "?"
            total += 1
            if bakeoff.field_correct(fld, b.extraction(), g.extraction()):
                agree += 1
            else:
                diffs.append(f"{g.source}:{g.source_id} {fld} (juiz: {side})")
    return agree, total, diffs


SNAPSHOT_PATH = GOLD_DIR / "gold.antes-revisao.jsonl"


def cmd_judge_agreement(args: argparse.Namespace) -> int:
    from radar.evals import gold
    from radar.evals.bakeoff import wilson

    if not SNAPSHOT_PATH.exists():
        print(f"falta a fotografia do gold antes da revisão ({SNAPSHOT_PATH})")
        return 2
    agree, total, diffs = judge_agreement(gold.load(SNAPSHOT_PATH), gold.load(GOLD_PATH))
    if not total:
        print("nenhum campo ★ revisto ainda")
        return 0
    lo, hi = wilson(agree, total)
    print(f"juiz × humano: {agree} de {total} campos ★ iguais ({agree / total:.0%}, "
          f"IC 95% {lo:.0%}–{hi:.0%})")  # fmt: skip
    for d in diffs:
        print("  discordam:", d)
    # Auto-preferência: o humano desfaz mais as escolhas "pre" (Claude) do que as outras?
    from collections import Counter

    from radar.evals.gold import STAR

    chosen = Counter(
        p.rsplit("escolheu: ", 1)[-1].rstrip(")")
        for g in gold.load(SNAPSHOT_PATH)
        for p in g.problems
        if p.startswith(STAR) and "escolheu: " in p
    )
    lost = Counter(d.rsplit("(juiz: ", 1)[-1].rstrip(")") for d in diffs)
    for side, n in sorted(chosen.items()):
        print(f"  escolhas '{side}': {n}, desfeitas pelo humano: {lost[side]}")
    return 0


def cmd_finalize(args: argparse.Namespace) -> int:
    """O fecho da Fase 3 depois da revisão do Miguel, num só comando:
    concordância do juiz → bake-off final no teste (x3 + camada) → adoção, se a
    regra D30 passar → ranking, página e Sheet (dry-run) com o modelo adotado."""
    from radar import cli

    split = getattr(args, "split", "test")
    # A T3 mede o juiz da D41 contra o Miguel; nada a ver com os testes novos (D58, D70).
    if split not in gold.TESTS:
        print("== 1. Concordância juiz × humano (T3)")
        cmd_judge_agreement(args)
    print("\n== 2. Bake-off final no teste")
    ns = argparse.Namespace(
        db=args.db, also_db=[], providers="gemini", limit=None, sample=None, split=split,
        write=args.write, prompt_version=args.prompt_version, offline=True,
        postprocess=True, ablation=False, pp_version=args.pp_version,
        count_adjudicated=args.count_adjudicated,
        count_validated=args.count_validated,
    )  # fmt: skip
    cmd_bakeoff(ns)
    print("\n== 3. Ranking, página e Sheet com o que ficou adotado")
    for argv in (
        ["rank", "--db", str(args.db), "--top", "10"],
        ["site", "--db", str(args.db)],
        ["sheet", "--db", str(args.db), "--dry-run"],
    ):
        cli.main(argv)
    return 0


OPUS_LABELER = "opus-5.5:guia-d52"
OPUS_MAPPING = GOLD_DIR / "opus_mapping.json"


def _opus_outputs(folder: Path, prefix: str, suffix: str = ".out.jsonl") -> dict[str, dict]:
    """As marcações de um juiz por id real ("fonte:id"), lidas de <prefix>*<suffix>
    (".out.jsonl" para o Opus, ".son.jsonl" para o Sonnet)."""
    mapping = json.loads(OPUS_MAPPING.read_text(encoding="utf-8"))
    out = {}
    for f in sorted(folder.glob(f"{prefix}*{suffix}")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                out[mapping[d["id"]]] = d
    return out


def _opus_labels(d: dict) -> dict:
    return judges.labels_of(d)


def _quote_problems(labels: dict, text: str) -> list[str]:
    from radar.evals import gold

    return gold.check(labels, text)


def cmd_opus_agreement(args: argparse.Namespace) -> int:
    """D52: o Opus (às cegas) contra as revisões do Miguel, campo a campo."""
    from radar.enrich import source_text
    from radar.evals import agreement as ag
    from radar.evals import gold

    texts = {f"{st.source}:{st.source_id}": st.text for st in source_text.load(db.connect(args.db))}
    opus = _opus_outputs(Path(args.dir), args.prefix)
    fields = [f for f in (args.fields or ",".join(ag.FIELDS)).split(",") if f]
    human = {f"{g.source}:{g.source_id}": g for g in gold.load(GOLD_PATH) if g.reviewed}
    keys = sorted(k for k in opus if k in human)
    bad = {k: _quote_problems(_opus_labels(opus[k]), texts.get(k, "")) for k in keys}
    print(f"{len(keys)} itens com as duas marcações; citações do Opus inválidas em "
          f"{sum(bool(v) for v in bad.values())}")  # fmt: skip
    pairs = [(human[k].labels, _opus_labels(opus[k])) for k in keys]
    print("| Campo | n | acordo | kappa | AC1 | conta | passa (≥ 0,8) |")
    print("|---|---|---|---|---|---|---|")
    fmt = lambda x: "—" if x is None else f"{x:.2f}"  # noqa: E731
    for f in fields:
        r = ag.compare(pairs, f)
        print(f"| {f} | {r.n} | {r.agree}/{r.n} ({r.percent:.0%}) | {fmt(r.kappa)} | "
              f"{fmt(r.ac1)} | {r.metric} | {'sim' if r.passes else 'NÃO'} |")  # fmt: skip
    print("\nDesacordos (Miguel → Opus):")
    for k in keys:
        for f in fields:
            a, b = ag.get(human[k].labels, f), ag.get(_opus_labels(opus[k]), f)
            if a != b:
                top = f.split(".")[0]
                print(f"  {k} {f}: {a} → {b}")
                print(f"     Miguel: {(human[k].labels.get(top) or {}).get('quote')!r}")
                doubt = f"  (dúvida: {opus[k]['doubt']})" if opus[k].get("doubt") else ""
                print(f"     Opus:   {(opus[k].get(top) or {}).get('quote')!r}{doubt}")
    return 0


def cmd_opus_merge(args: argparse.Namespace) -> int:
    """D52: grava no gold os campos validados do Opus nos itens do teste ainda não revistos."""
    from radar.enrich import source_text
    from radar.evals import gold

    fields = [f for f in args.fields.split(",") if f]
    texts = {f"{st.source}:{st.source_id}": st.text for st in source_text.load(db.connect(args.db))}
    opus = _opus_outputs(Path(args.dir), "r")
    items = gold.load(GOLD_PATH)
    backup = GOLD_DIR / "gold.antes-opus.jsonl"
    if not backup.exists():
        backup.write_text(GOLD_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    n = skipped = 0
    for g in items:
        k = f"{g.source}:{g.source_id}"
        if k not in opus or g.reviewed:
            continue
        o = _opus_labels(opus[k])
        new = json.loads(json.dumps(g.labels))
        for f in fields:
            top, sub = f.split(".")
            src = o.get(top) or {}
            new.setdefault(top, {})[sub] = src.get(sub)
            if top == "is_hackathon":
                new[top]["kind"] = src.get("kind")
            if top == "format" and sub == "value":
                new[top]["location"] = src.get("location")
            if top == "eligibility" and sub == "open_to_portugal":
                new[top]["restricted_to"] = src.get("restricted_to")
            # A citação do Opus, se a dele prova o valor; senão fica a que havia.
            if src.get("quote") or not any(
                v is not None for kk, v in new[top].items() if kk != "quote"
            ):
                new[top]["quote"] = src.get("quote")
        probs = gold.check(new, texts.get(k, ""))
        if probs:
            skipped += 1
            print(f"  {k}: não gravado ({probs[0]})")
            continue
        g.labels = gold.Extraction.model_validate(new).model_dump()
        g.adjudicated_by = OPUS_LABELER
        n += 1
    gold.save(GOLD_PATH, items)
    print(f"gravados {n} itens ({', '.join(fields)}); {skipped} com problemas; cópia em {backup}")
    return 0


JUDGES_LABELER = judges.LABELER_D54
DISAGREEMENTS_PATH = GOLD_DIR / "desacordos_d54.json"
DECISIONS_PATH = GOLD_DIR / "decisoes_miguel_d54.json"
# Cada teste novo tem os ficheiros dele (`gold.TESTS`): no teste 2 (D58), lotes n1…n8 e
# desacordos_d58.json / decisoes_miguel_d58.json; no teste 3 (D70), t1… e os _d70.
DISAGREEMENTS_D58 = GOLD_DIR / gold.TESTS["test2"].disagreements_name
DECISIONS_D58 = GOLD_DIR / gold.TESTS["test2"].decisions_name


def _judges(folder: Path, prefix: str | None = None) -> tuple[dict, dict]:
    """Opus e Sonnet por id real. Sem `prefix`: os lotes k e v (guia v2/v3, D54/D55);
    com `prefix` ("n" no teste 2, "t" no 3): os <prefix>*.out.jsonl e <prefix>*.son.jsonl."""
    if prefix:
        return _opus_outputs(folder, prefix), _opus_outputs(folder, prefix, ".son.jsonl")
    opus = {**_opus_outputs(folder, "k"), **_opus_outputs(folder, "v")}
    son = {**_opus_outputs(folder, "ks", ".son.jsonl"), **_opus_outputs(folder, "v", ".son.jsonl")}
    return opus, son


def _new_test(value) -> str | None:
    """O nome do teste pedido em --new-test. Um `True` (o antigo `--new-test` sem valor,
    da D58) é o teste 2."""
    return "test2" if value is True else value or None


def cmd_judges_agreement(args: argparse.Namespace) -> int:
    """D54: Opus × Sonnet nos itens por rever, e cada juiz × Miguel nos 24 revistos.
    Num teste novo (--new-test test3, ou --prefix n do teste 2, D58): Opus × Sonnet nesse
    teste, também em min_age e partners_only, e os desacordos no ficheiro desse teste."""
    from radar.enrich import source_text
    from radar.evals import agreement as ag
    from radar.evals import gold

    folder = Path(args.dir)
    prefix = getattr(args, "prefix", None)
    test_name = _new_test(getattr(args, "new_test", None))
    test = gold.TESTS[test_name] if test_name else judges.by_id_prefix(prefix) if prefix else None
    if prefix and test is None:
        print(f"o prefixo {prefix!r} não é de nenhum teste novo ({', '.join(gold.TESTS)}); "
              "usa --new-test <teste>")  # fmt: skip
        return 2
    prefix = prefix or (test.id_prefix if test else None)
    texts = {f"{st.source}:{st.source_id}": st for st in source_text.load(db.connect(args.db))}
    opus, son = _judges(folder, prefix)
    fmt = lambda x: "—" if x is None else f"{x:.2f}"  # noqa: E731

    def table(title: str, pairs: list) -> None:
        print(f"\n{title} (n = {len(pairs)})\n")
        print("| Campo | acordo | kappa | AC1 | dominante | conta | ≥ 0,8 |")
        print("|---|---|---|---|---|---|---|")
        for f in ag.FIELDS:
            r = ag.compare(pairs, f)
            print(f"| {f} | {r.agree}/{r.n} ({r.percent:.0%}) | {fmt(r.kappa)} | {fmt(r.ac1)} | "
                  f"{r.dominant:.0%} | {r.metric} | {'sim' if r.passes else 'NÃO'} |")  # fmt: skip
        if test:
            for f in judges.EXTRA_FIELDS:
                same = sum(ag.get(a, f) == ag.get(b, f) for a, b in pairs)
                print(f"| {f} | {same}/{len(pairs)} ({same / max(len(pairs), 1):.0%}) "
                      "| — | — | — | acordo | — |")  # fmt: skip

    keys = sorted(set(opus) & set(son))
    bad = sum(
        bool(_quote_problems(_opus_labels(j[k]), texts[k].text)) for j in (opus, son) for k in keys
    )
    print(f"{len(keys)} itens com os dois juízes; marcações com citações inválidas: {bad}")
    table(
        "Opus × Sonnet (fiabilidade do guia)",
        [(_opus_labels(opus[k]), _opus_labels(son[k])) for k in keys],
    )
    if not test:
        human = {f"{g.source}:{g.source_id}": g for g in gold.load(GOLD_PATH) if g.reviewed}
        for name, suffix in (("Opus", ".out.jsonl"), ("Sonnet", ".son.jsonl")):
            w = _opus_outputs(folder, "w", suffix)
            ks = sorted(k for k in w if k in human)
            table(f"Miguel × {name} nos revistos (limite superior: o guia v2 viu estes itens)",
                  [(human[k].labels, _opus_labels(w[k])) for k in ks])  # fmt: skip
    fields = judges.TEST_FIELDS if test else tuple(ag.FIELDS)
    out = []
    for k in keys:
        a, b = _opus_labels(opus[k]), _opus_labels(son[k])
        for f in judges.disagreements(a, b, fields):
            top = f.split(".")[0]
            out.append({"id": k, "name": texts[k].name, "field": f,
                        "opus": ag.get(a, f), "opus_quote": (a.get(top) or {}).get("quote"),
                        "opus_doubt": opus[k].get("doubt"),
                        "sonnet": ag.get(b, f), "sonnet_quote": (b.get(top) or {}).get("quote"),
                        "sonnet_doubt": son[k].get("doubt")})  # fmt: skip
    path = GOLD_DIR / test.disagreements_name if test else DISAGREEMENTS_PATH
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(out)} desacordos (campo × item) em {len({o['id'] for o in out})} itens; {path}")
    return 0


def cmd_judges_merge(args: argparse.Namespace) -> int:
    """D54: grava no gold os campos críticos dos juízes nos itens por rever. Onde concordam,
    o valor deles; onde discordam, a decisão do Miguel ({"fonte:id": {"campo": valor}});
    sem decisão, o Opus (fica dito em adjudicated_by).

    Com --new-test [teste] (D58: test2, o valor por omissão; D70: test3): os itens dos
    lotes que ainda não estão no gold (em nenhuma divisão) entram como itens novos, com
    split=<teste>, só os campos marcados pelos juízes, o rótulo desse teste em
    adjudicated_by ("juizes-d70:opus+sonnet"…) e as decisões do Miguel do ficheiro dele."""
    from radar.enrich import source_text
    from radar.evals import gold
    from radar.evals.agreement import FIELDS as AG_FIELDS
    from radar.evals.agreement import get as ag_get

    sts = {f"{st.source}:{st.source_id}": st for st in source_text.load(db.connect(args.db))}
    texts = {k: st.text for k, st in sts.items()}
    folder = Path(args.dir)
    test_name = _new_test(getattr(args, "new_test", None))
    test = gold.TESTS[test_name] if test_name else None
    # Num teste novo, os lotes são os do prefixo dele, se --prefix não disser outro.
    prefix = getattr(args, "prefix", None) or (test.id_prefix if test else None)
    opus, son = _judges(folder, prefix)
    # Itens revistos pelo Miguel: só se reescrevem os campos que mudaram de significado
    # (D55: format e open_to_portugal no guia v3); o resto fica como ele marcou.
    reviewed_fields = [f for f in (args.reviewed_fields or "").split(",") if f]
    if reviewed_fields:
        opus.update(_opus_outputs(folder, "w"))
        son.update(_opus_outputs(folder, "w", ".son.jsonl"))
    dpath = Path(args.decisions) if getattr(args, "decisions", None) else (
        GOLD_DIR / test.decisions_name if test else DECISIONS_PATH
    )  # fmt: skip
    decisions = json.loads(dpath.read_text(encoding="utf-8")) if dpath.exists() else {}
    items = gold.load(GOLD_PATH)
    backup = GOLD_DIR / (test.backup_name if test else "gold.antes-juizes.jsonl")
    if not backup.exists():
        backup.write_text(GOLD_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    stats = {"concordam": 0, "miguel": 0, "opus": 0, "itens": 0, "novos": 0, "falhas": 0}

    def merge(k: str, base: dict, fields) -> tuple[dict, set] | None:
        a, b = _opus_labels(opus[k]), _opus_labels(son[k])
        new, who = judges.combine(a, b, base, fields, decisions.get(k, {}))
        for f in fields:
            if ag_get(a, f) == ag_get(b, f):
                stats["concordam"] += 1
            else:
                stats["miguel" if f in decisions.get(k, {}) else "opus"] += 1
        probs = gold.check(new, texts.get(k, ""))
        if probs:
            stats["falhas"] += 1
            print(f"  {k}: não gravado ({probs[0]})")
            return None
        return gold.Extraction.model_validate(new).model_dump(), who

    if test:
        known = {f"{g.source}:{g.source_id}" for g in items}  # qualquer divisão
        for k in sorted(set(opus) & set(son)):
            if k in known or k not in sts:
                continue
            got = merge(k, gold.Extraction().model_dump(), judges.TEST_FIELDS)
            if got is None:
                continue
            source, source_id = k.split(":", 1)
            items.append(gold.GoldItem(
                source=source, source_id=source_id, content_hash=sts[k].content_hash,
                labels=got[0], prefilled_by="", adjudicated_by=judges.labeler(
                    test.labeler, got[1]), split=test.name,
            ))  # fmt: skip
            stats["novos"] += 1
        items.sort(key=lambda g: g.key)
    else:
        for g in items:
            k = f"{g.source}:{g.source_id}"
            if k not in opus or k not in son or (g.reviewed and not reviewed_fields):
                continue
            got = merge(k, g.labels, reviewed_fields if g.reviewed else tuple(AG_FIELDS))
            if got is None:
                continue
            g.labels = got[0]
            if g.reviewed:
                note = "D55: " + ", ".join(reviewed_fields) + " reescritos no significado v3."
                if note not in g.notes:
                    g.notes = (g.notes + " " + note).strip()
            else:
                g.adjudicated_by = judges.labeler(JUDGES_LABELER, got[1])
            stats["itens"] += 1
    gold.save(GOLD_PATH, items)
    print(f"gravado: {stats}; decisões de {dpath.name}; cópia em {backup}")
    return 0


TEST2_PATH = GOLD_DIR / gold.TESTS["test2"].list_name
# Nos testes novos só se medem os campos que os juízes marcaram (D58, D70).
JUDGED_REPORT_FIELDS = (
    "is_hackathon",
    "eligibility",
    "eligibility.open_to_portugal",
    "eligibility.students_ok",
    "format",
)
TEST2_REPORT_FIELDS = JUDGED_REPORT_FIELDS  # o nome antigo (D58)
_PLATFORM = {"remote": "online", "in_person": "presencial", "hybrid": "híbrido"}
# O teste que o `new-test` constrói por omissão: o 1.º que ainda não foi medido.
NEXT_TEST = next((t for t in gold.TESTS if t not in gold.SPENT_TESTS), None)


def cmd_new_test(args: argparse.Namespace) -> int:
    """T13: o teste novo. Conta os eventos com texto que não estão no gold (em nenhuma
    divisão: nem a afinação nem os testes anteriores) e, com --build, escreve os lotes às
    cegas para os juízes, com ids opacos ("t001"… no teste 3, "n001"… no 2) e o formato
    da plataforma, o mapa id → chave e a lista do teste (dados/gold/teste3.txt)."""
    from radar.enrich import source_text

    name = getattr(args, "split", None) or NEXT_TEST
    if name is None:
        print("todos os testes de gold.TESTS estão gastos: acrescenta o próximo (D58, D70)")
        return 2
    test = gold.TESTS[name]
    prefix = getattr(args, "id_prefix", None) or test.id_prefix
    conn = db.connect(args.db)
    texts = {st.key: st for st in source_text.load(conn)}
    items = {it.key: it for it in db.load_items(conn)}
    in_gold = {g.key for g in gold.load(GOLD_PATH)}  # todos, de qualquer divisão
    cand = sorted(k for k in texts if k not in in_gold)
    print(f"{len(cand)} eventos com texto fora do gold (o {test.title} precisa de {args.min})")
    if not args.build:
        return 0
    listing = GOLD_DIR / test.list_name
    mapping = json.loads(OPUS_MAPPING.read_text(encoding="utf-8")) if OPUS_MAPPING.exists() else {}
    used = sorted(k for k in mapping if re.fullmatch(rf"{re.escape(prefix)}\d+", k))
    if test.name in gold.SPENT_TESTS:
        print(f"o {test.title} já foi medido (está gasto): não se constrói outra vez")
        return 1
    if listing.exists():
        # A lista é o teste: entra tudo por ordem de chave e nada sai depois (D58, D70).
        print(f"{listing} já existe: o {test.title} já foi construído e não se refaz")
        return 1
    if used:
        print(f"o prefixo {prefix!r} já tem {len(used)} ids no mapa ({used[0]}…): escolhe "
              "outro com --id-prefix")  # fmt: skip
        return 1
    if len(cand) < args.min and not args.force:
        print("ainda não chega; usa --force para construir na mesma")
        return 1
    out = Path(args.build)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for b in range((len(cand) + args.per_batch - 1) // args.per_batch):
        with open(out / f"{prefix}{b + 1}.jsonl", "w", encoding="utf-8") as f:
            for key in cand[b * args.per_batch : (b + 1) * args.per_batch]:
                n += 1
                i = f"{prefix}{n:03d}"
                mapping[i] = f"{key[0]}:{key[1]}"
                fmt = getattr(items.get(key), "format", None)
                row = {
                    "id": i,
                    "name": texts[key].name,
                    "platform_format": f"{key[0]}: {_PLATFORM.get(fmt, 'não diz')}",
                    "text": texts[key].text,
                }
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    OPUS_MAPPING.parent.mkdir(parents=True, exist_ok=True)
    OPUS_MAPPING.write_text(json.dumps(mapping, indent=1), encoding="utf-8")
    listing.write_text("\n".join(f"{k[0]}:{k[1]}" for k in cand) + "\n", encoding="utf-8")
    nb = (len(cand) + args.per_batch - 1) // args.per_batch
    print(f"{test.title}: {len(cand)} itens em {nb} lotes ({prefix}1…{prefix}{nb}) em {out}; "
          f"lista em {listing}")  # fmt: skip
    return 0


def register(sub, common) -> None:
    p = sub.add_parser("extract", help="extração com LLM (só o que mudou)")
    common(p, perfil=False)
    p.add_argument("--providers", default="", help="por omissão, o adotado + failover")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument(
        "--max-minutes",
        type=float,
        default=None,
        help="para ao fim deste tempo; o que falta fica para a corrida seguinte",
    )
    p.add_argument("--ids", default=None, help="ficheiro com as chaves fonte:id a extrair")
    p.add_argument(
        "--include-past",
        action="store_true",
        help="extrai também os que já passaram ou fecharam (por omissão, saltam-se)",
    )
    p.add_argument("--prompt-version", default=None, choices=("x5", "x6", "x6b"),
                   help="por omissão, o PROMPT_VERSION (x5); x6 = menos tokens (D74)")  # fmt: skip
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("gold-merge", help="junta o pré-preenchimento ao gold")
    p.set_defaults(func=cmd_gold_merge)

    p = sub.add_parser("review", help="página local de revisão do gold")
    common(p, perfil=False)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--split", choices=gold.SPLITS, default="all",
                   help="all = a afinação (sem os testes por medir); test2, test3… = só "
                   "esse teste")  # fmt: skip
    p.add_argument("--ids", default=None, help="ficheiro com os ids a mostrar, um por linha")
    p.add_argument(
        "--fast",
        action="store_true",
        help="só os campos críticos no formulário: is_hackathon, eligibility e format (D51)",
    )
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("gold-flag", help="marca no gold os desacordos modelo × pré-preenchimento")
    common(p, perfil=False)
    p.add_argument("--providers", default="gemini")
    p.set_defaults(func=cmd_gold_flag)

    p = sub.add_parser("gold-judge", help="aplica ao gold as decisões do LLM-juiz (D41)")
    common(p, perfil=False)
    p.add_argument("--batches", required=True, help="pasta com os judge_*.jsonl")
    p.add_argument("--judge", default="llm-judge:claude-sonnet")
    p.set_defaults(func=cmd_gold_judge)

    p = sub.add_parser("gold-merge-fields", help="junta campos novos ao gold (ex.: x3)")
    p.add_argument("--dir", default="prefill_x3", help="pasta dentro de dados/gold")
    p.add_argument("--fields", default="format,prizes,sponsors")
    p.set_defaults(func=cmd_gold_merge_fields)

    p = sub.add_parser("structured-check", help="LLM contra os campos estruturados do ingest")
    common(p, perfil=False)
    p.add_argument("--provider", default="gemini")
    p.set_defaults(func=cmd_structured_check)

    p = sub.add_parser("ensemble-check", help="x2 × x3: concordância e abstenção (D49)")
    common(p, perfil=False)
    p.add_argument("--provider", default="gemini")
    p.add_argument("--a", default="x2", help="versão do prompt mais antiga")
    p.add_argument("--b", default="x3", help="versão do prompt atual")
    p.add_argument("--pp-version", default="pp7")
    p.add_argument("--split", choices=("all", "dev", "test"), default="dev")
    p.set_defaults(func=cmd_ensemble_check)

    p = sub.add_parser("review-queue", help="sorteia decisões do juiz para o Miguel (T3)")
    p.add_argument("--n", type=int, default=20)
    p.set_defaults(func=cmd_review_queue)

    p = sub.add_parser("reverify", help="volta a verificar citações sem chamar o modelo")
    common(p, perfil=False)
    p.add_argument("--provider", default="gemini")
    p.set_defaults(func=cmd_reverify)

    p = sub.add_parser("bakeoff", help="bake-off dos modelos contra o gold")
    common(p, perfil=False)
    p.add_argument("--providers", default="", help="ex.: gemini,github,groq,ollama")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--sample", type=int, default=None, help="amostra estratificada do gold")
    p.add_argument("--split", choices=gold.SPLITS, default="all",
                   help="all = a afinação (os 150 e os testes gastos, 346 na D68); dev e "
                   "test = a divisão antiga dos 150 (D38); test2, test3… = só esse teste "
                   "(D58, D70)")  # fmt: skip
    p.add_argument("--also-db", type=Path, action="append", default=[],
                   help="mais uma base (repetível; só com --offline): cada item do gold "
                   "mede-se na 1.ª base com o texto dele e uma extração desta versão "
                   "(a afinação da D68 está em duas bases)")  # fmt: skip
    p.add_argument("--write", action="store_true", help="grava o adotado se a regra passar")
    p.add_argument(
        "--prompt-version",
        default=None,
        help="mede as respostas guardadas de outra versão (ex.: x2), sem chamar",
    )
    p.add_argument("--offline", action="store_true", help="nunca chama o modelo")
    p.add_argument(
        "--postprocess",
        action="store_true",
        help="mede também com a camada determinística (pp1, D44)",
    )
    p.add_argument("--ablation", action="store_true", help="com --postprocess: regra a regra")
    p.add_argument("--pp-version", default=None, help="versão da camada (pp1, pp2…)")
    p.add_argument(
        "--count-adjudicated",
        action="store_true",
        help="os itens adjudicados pelo LLM-juiz contam como revistos (decisão D41 do Miguel)",
    )
    p.add_argument(
        "--count-validated",
        action="store_true",
        help="os itens marcados pelo Opus validado (D52) contam para o mínimo da D30",
    )
    p.set_defaults(func=cmd_bakeoff)

    p = sub.add_parser("opus-agreement", help="Opus × Miguel nos itens revistos (D52)")
    common(p, perfil=False)
    p.add_argument("--dir", required=True, help="pasta com os <prefixo>*.out.jsonl do Opus")
    p.add_argument("--prefix", default="c", help="c (D52) ou k (D53)")
    p.add_argument("--fields", default=None, help="por omissão, os 4 campos críticos")
    p.set_defaults(func=cmd_opus_agreement)

    p = sub.add_parser("new-test", help="conta e prepara o teste novo (T13, D70)")
    common(p, perfil=False)
    p.add_argument("--split", choices=tuple(gold.TESTS), default=NEXT_TEST,
                   help=f"o teste a construir (por omissão, {NEXT_TEST})")  # fmt: skip
    p.add_argument("--id-prefix", default=None,
                   help="prefixo dos ids opacos (por omissão, o do teste: t no test3)")  # fmt: skip
    p.add_argument("--min", type=int, default=100)
    p.add_argument("--build", default=None, help="pasta para os lotes dos juízes")
    p.add_argument("--per-batch", type=int, default=20)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_new_test)

    p = sub.add_parser("judges-agreement", help="Opus × Sonnet e cada um × Miguel (D54)")
    common(p, perfil=False)
    p.add_argument("--dir", required=True)
    p.add_argument("--prefix", default=None,
                   help="prefixo dos lotes (n: teste 2, D58); por omissão, o do teste")  # fmt: skip
    p.add_argument("--new-test", choices=tuple(gold.TESTS), default=None,
                   help="o teste novo (test3: lotes t…, desacordos_d70.json)")  # fmt: skip
    p.set_defaults(func=cmd_judges_agreement)

    p = sub.add_parser("judges-merge", help="grava no gold os campos críticos dos juízes (D54)")
    common(p, perfil=False)
    p.add_argument("--dir", required=True)
    p.add_argument("--prefix", default=None,
                   help="prefixo dos lotes (n: teste 2, D58); por omissão, o do teste")  # fmt: skip
    p.add_argument(
        "--new-test",
        nargs="?",
        const="test2",
        default=None,
        choices=tuple(gold.TESTS),
        help="os itens que não estão no gold entram como esse teste (sem valor: test2, "
        "D58; test3: split=test3, juizes-d70, decisoes_miguel_d70.json)",
    )
    p.add_argument("--decisions", default=None, help="JSON com as decisões do Miguel")
    p.add_argument(
        "--reviewed-fields",
        default="",
        help="nos itens revistos, reescreve só estes campos (D55: format.value,"
        "eligibility.open_to_portugal)",
    )
    p.set_defaults(func=cmd_judges_merge)

    p = sub.add_parser("opus-merge", help="grava no gold os campos validados do Opus (D52)")
    common(p, perfil=False)
    p.add_argument("--dir", required=True, help="pasta com os r*.out.jsonl do Opus")
    p.add_argument("--fields", required=True, help="ex.: is_hackathon.value,format.value")
    p.set_defaults(func=cmd_opus_merge)

    p = sub.add_parser("judge-agreement", help="concordância juiz × humano nos ★ (T3)")
    p.set_defaults(func=cmd_judge_agreement)

    p = sub.add_parser("finalize", help="fecho da Fase 3 depois da revisão do Miguel")
    common(p, perfil=False)
    p.add_argument("--split", choices=("test", *gold.TESTS), default="test",
                   help="test2, test3…: a medição única num teste novo (D58, D70)")  # fmt: skip
    p.add_argument("--prompt-version", default="x5")  # o candidato (D68)
    p.add_argument("--pp-version", default="pp9")
    p.add_argument("--count-adjudicated", action="store_true")
    p.add_argument(
        "--count-validated",
        action="store_true",
        help="os itens marcados pelo Opus validado (D52) contam para o mínimo da D30",
    )
    p.add_argument("--write", action="store_true", help="grava o adotado se a regra passar")
    p.set_defaults(func=cmd_finalize)
