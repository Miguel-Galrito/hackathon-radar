"""radar-py: o lado Python do Hackathon Radar.

    radar-py rank    [--db] [--perfil] [--top N]     ranking por regras → predictions
    radar-py sheet   [--db] [--perfil] [--tab Radar] [--dry-run]
                                                     lê U/V → decisions, ranking, escreve A–T
    radar-py site    [--db] [--out out/site]         página pública (perfil genérico) e saúde
    radar-py health  [--db] [--out out/site]         só a página de saúde (saude.html)
    radar-py parity  [--db] [--perfil] --manual F    revocação face à pesquisa manual
    radar-py fx-update                               taxas do BCE → radar/fx_rates.json
    radar-py concurrency [--db] [--no-ml] [--d71]   Fase 4: concorrência prevista (D67, D71)
    radar-py mcp     [--db] [--perfil]               servidor MCP local, só leitura (D73)
    radar-py extract | gold-merge | review | bakeoff  Fase 3 (ver radar/cli_llm.py)
    radar-py rejected-build | rejected-check | rejected-eval  T7 (ver radar/cli_rejected.py)
    radar-py dedup-pairs | dedup-check | dedup-eval | distill  Fase 4 (radar/ml/cli_embed.py)

O caminho da base vem de --db ou de RADAR_DB (por omissão, out/radar.db na raiz).
O perfil vem de --perfil ou de RADAR_PERFIL (por omissão, perfil.yaml se existir,
senão perfil.example.yaml).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from radar import cli_llm, cli_rejected, db, fx, profile, rank
from radar.cli_llm import load_adopted_extractions
from radar.ml import cli_embed
from radar.text import url_key

REPO = Path(__file__).resolve().parents[2]


def _default_db() -> Path:
    return Path(os.environ.get("RADAR_DB") or REPO / "out" / "radar.db")


def _default_profile() -> tuple[Path, str]:
    env = os.environ.get("RADAR_PERFIL")
    if env:
        return Path(env), "pessoal"
    personal = REPO / "perfil.yaml"
    if personal.exists():
        return personal, "pessoal"
    return REPO / "perfil.example.yaml", "generico"


def _profile(args: argparse.Namespace) -> profile.Profile:
    if args.perfil:
        name = "generico" if Path(args.perfil).name.startswith("perfil.example") else "pessoal"
        return profile.load(args.perfil, name)
    path, name = _default_profile()
    return profile.load(path, name)


def _concurrency_model():
    """O modelo de concorrência do rank-v3 (D67), em Python puro; sem ele, rank-v2."""
    from radar.ml import concurrency

    if not concurrency.MODEL_PATH.exists():
        print(f"sem {concurrency.MODEL_PATH.name}: ranking rank-v2", file=sys.stderr)
        return None
    return concurrency.TreeModel.load()


_DEFAULT = object()  # "usa o que está no repo" (câmbio e modelo de concorrência)


def ranking_context(
    conn, prof: profile.Profile, now: datetime, *, rates=None, concurrency=_DEFAULT
) -> rank.Context:
    """O contexto do ranking, só com leituras da base (o servidor MCP usa-o, D73).

    `rates` e `concurrency` vêm do repo por omissão; os testes podem fixá-los.
    """
    return rank.Context(
        profile=prof,
        rates=rates if rates is not None else fx.load(),
        now=now,
        decisions=rank.latest_decisions(conn),
        texts=db.load_texts(conn),
        source_runs=db.latest_ok_runs(conn),
        extractions=load_adopted_extractions(conn),
        concurrency=_concurrency_model() if concurrency is _DEFAULT else concurrency,
    )


def _rank(conn, prof: profile.Profile, now: datetime):
    """Contexto → rank_items → save (escreve em `predictions`)."""
    ctx = ranking_context(conn, prof, now)
    items = db.load_items(conn)
    t0 = time.perf_counter()
    ranked = rank.rank_items(items, ctx)
    elapsed = time.perf_counter() - t0
    stats = rank.save(conn, ranked, ctx)
    return ctx, ranked, stats, elapsed


def _summary(ctx: rank.Context, ranked, stats, elapsed: float) -> None:
    by = Counter(r.status for r in ranked)
    print(
        f"{ctx.model}: {len(ranked)} itens em {elapsed * 1000:.0f} ms · "
        + " · ".join(f"{k} {v}" for k, v in sorted(by.items()))
    )
    print(f"predictions: {stats.new} novas, {stats.changed} mudadas, {stats.unchanged} iguais")


def cmd_rank(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    now = datetime.now(UTC)
    ctx, ranked, stats, elapsed = _rank(conn, _profile(args), now)
    _summary(ctx, ranked, stats, elapsed)
    top = sorted((r for r in ranked if r.rank), key=lambda r: r.rank)[: args.top]
    for r in top:
        prize = f"{r.prize_eur:,.0f} €".replace(",", " ") if r.prize_eur else "—"
        print(
            f"{r.rank:>3}. {r.item.name[:50]:<50} {r.item.source:<16} {prize:>10}  "
            f"inscritos {r.participants_eff}{'*' if r.participants_imputed else ''}  "
            + (f"submissões ~{r.submissions_eff:.0f}  " if r.submissions_eff else "")
            + f"{r.hours:g} h  CV {r.cv}  score {r.score:.3f}  prazo {r.deadline}"
        )
    return 0


def cmd_sheet(args: argparse.Namespace) -> int:
    from radar.publish import sheet

    conn = db.connect(args.db)
    now = datetime.now(UTC)
    prof = _profile(args)
    backend = None
    if not args.dry_run:
        sheet_id = os.environ.get("RADAR_SHEET_ID")
        if not sheet_id:
            print("falta RADAR_SHEET_ID (o id da Google Sheet)", file=sys.stderr)
            return 2
        backend = sheet.GSheet(sheet.credentials_from_env(), sheet_id, args.tab)

    # 1. Ler U e V antes do ranking, para a decisão "Não vou" contar já neste run.
    if backend is not None:
        existing = backend.read()
        items = db.load_items(conn)
        url_to_key = {url_key(it.url): it.key for it in items}
        n = sheet.store_decisions(conn, sheet.read_decisions(existing), url_to_key, now)
        print(f"decisions: {n} mudanças lidas das colunas U/V")

    ctx, ranked, stats, elapsed = _rank(conn, prof, now)
    _summary(ctx, ranked, stats, elapsed)
    rows = sheet.sheet_rows(ranked, ctx.today, ctx.extractions)  # trilhas: T11, D68

    if backend is None:
        plan = sheet.plan_sync([], rows, ctx.today)
        out = Path(args.preview)
        out.parent.mkdir(parents=True, exist_ok=True)
        values = [u[1][0] for u in plan.updates]
        out.write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")
        print(
            f"dry-run: {plan.appended} linhas ({plan.ranked_rows} com rank) "
            f"de {len(rows)} itens; pré-visualização em {out}"
        )
        return 0

    plan = sheet.sync(backend, rows, ctx.today)
    print(
        f"sheet '{args.tab}': {plan.updated} atualizadas, {plan.appended} novas, "
        f"{plan.orphaned} já não listadas, {plan.total_rows - 1} linhas no total"
    )
    return 0


def cmd_site(args: argparse.Namespace) -> int:
    """Os dados do site público (D72): data/ranking.json e data/health.json.

    O site em si (web/, Vue) é construído com `npm run build`; o daily junta as duas
    coisas antes de publicar.
    """
    from radar.publish import health, site

    conn = db.connect(args.db)
    now = datetime.now(UTC)
    prof = profile.load(REPO / "perfil.example.yaml", "generico")
    ctx, ranked, stats, elapsed = _rank(conn, prof, now)
    _summary(ctx, ranked, stats, elapsed)
    ranking = site.export_ranking(ranked, generated_at=now, fx_day=ctx.rates.day, model=ctx.model)
    h = health.collect(conn, now)
    paths = site.write_data(Path(args.out), ranking, site.export_health(h))
    size = sum(p.stat().st_size for p in paths) / 1024
    n, hidden = ranking["counts"]["published"], ranking["counts"]["hidden_by_terms"]
    print(f"site: {n} eventos em {paths[0].parent} ({size:.0f} KB); "
          f"{hidden} abertos de fontes sem autorização ficaram de fora")  # fmt: skip
    _print_health(h, paths[1])
    return 0


def _print_health(h, where: Path) -> None:
    """O resumo da saúde e os alertas, também como anotações no Actions (D64)."""
    from radar.publish import health

    n_alerts = sum(1 for a in h.alerts if a.level == "alerta")
    print(
        f"saúde: {len(h.sources)} fontes, {n_alerts} alertas, "
        f"{len(h.alerts) - n_alerts} avisos em {where}"
    )
    for line in health.alert_lines(h, github=os.environ.get("GITHUB_ACTIONS") == "true"):
        print(line)


def _write_health(conn, out_dir: Path, now: datetime) -> None:
    """saude.html para ver no PC (desde a D72, o site público usa o health.json)."""
    from radar.publish import health

    h = health.collect(conn, now)
    path = out_dir / "saude.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(health.render(h), encoding="utf-8")
    _print_health(h, path)


def cmd_health(args: argparse.Namespace) -> int:
    _write_health(db.connect(args.db), Path(args.out), datetime.now(UTC))
    return 0


def cmd_parity(args: argparse.Namespace) -> int:
    from radar.evals import parity

    conn = db.connect(args.db)
    manual = json.loads(Path(args.manual).read_text(encoding="utf-8"))
    ranked = rank.rank_items(
        db.load_items(conn),
        rank.Context(
            profile=_profile(args),
            rates=fx.load(),
            now=datetime.now(UTC),
            decisions=rank.latest_decisions(conn),
            texts=db.load_texts(conn),
            source_runs=db.latest_ok_runs(conn),
            concurrency=_concurrency_model(),
        ),
    )
    p = parity.compare(manual, ranked)
    print(f"revocação: {len(p.matched)} de {p.manual_total} ({p.recall:.0%})")
    for name, src in p.matched:
        print(f"  encontrado  {name}  ← {src}")
    print("em falta, por site: " + ", ".join(f"{h} {n}" for h, n in p.missing_by_host().items()))
    for name, host in p.missing:
        print(f"  em falta    {name}  ({host})")
    print(f"abertos e elegíveis que a pesquisa manual não tinha: {p.radar_only_open}")
    return 0


def cmd_fx(_: argparse.Namespace) -> int:
    r = fx.update()
    print(f"taxas do BCE de {r.day}: {len(r.per_eur)} moedas → {fx.RATES_PATH}")
    return 0


def cmd_concurrency(args: argparse.Namespace) -> int:
    from radar.ml import concurrency

    conn = db.connect(args.db)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'past_events'").fetchone():
        print(f"{args.db} sem past_events: corre `radar backfill` (Go) antes", file=sys.stderr)
        return 2
    events = concurrency.load_events(conn)
    if args.d71:
        return _concurrency_d71(events, args.export)
    rep = concurrency.compare(events, with_ml=not args.no_ml)
    print(concurrency.format_report(rep))
    if not args.export:
        return 0
    if not rep.gain:
        print("sem ganho sobre a B1 (D67): não se exporta nenhum modelo", file=sys.stderr)
        return 1
    # O modelo final treina com o histórico todo (o teste já foi usado, uma vez).
    final = concurrency.LGBMRatio().fit(events)
    test = {r.name: {"mae": round(r.mae, 3), "rel_mae": round(r.rel_mae, 4)} for r in rep.rows}
    model = concurrency.export_model(final, events, test)
    if not _check_pure_python(model, final, events):
        return 1
    return _write_model(model, args.export)


def _check_pure_python(model: dict, final, events) -> bool:
    """O avaliador em Python puro (o do ranking) tem de bater com o LightGBM."""
    from radar.ml import concurrency

    tree = concurrency.TreeModel.from_dict(model)
    diff = max(
        abs(a - tree.ratio(e)) for a, e in zip(final.predict_ratio(events), events, strict=True)
    )
    print(f"final: {model['params']} · importância {concurrency.feature_gain(final)}")
    print(f"Python puro contra o LightGBM: diferença máxima na razão {diff:.2e}")
    if diff > 1e-6:
        print("o avaliador em Python puro não bate com o LightGBM", file=sys.stderr)
        return False
    return True


def _write_model(model: dict, path: str) -> int:
    text = json.dumps(model, ensure_ascii=False, separators=(",", ":"))
    Path(path).write_text(text + "\n", encoding="utf-8")
    print(f"modelo escrito em {path} ({Path(path).stat().st_size} bytes)")
    return 0


def _concurrency_d71(events, export: str | None) -> int:
    """A medição única da D71 e, com --export, o JSON que a tabela de casos pede."""
    from radar.ml import concurrency as cc

    rep = cc.compare_d71(events)
    print(cc.format_report_d71(rep))
    if not export:
        return 0
    meta = cc.d71_meta(rep)
    zindi = {cc.D71_SOURCE: cc.source_median(events, cc.D71_SOURCE)}
    if rep.rule_a:
        # O modelo final treina com o histórico todo, Zindi incluído (procedimento da D67).
        final = cc.LGBMRatio().fit(events)
        model = cc.export_model(final, events, meta["test"])
        model["ml_by_trees"] = True
        if rep.rule_c:
            model["ml_ratio_by_source"] = zindi
        if not _check_pure_python(model, final, events):
            return 1
    elif rep.rule_b:
        # As árvores da D67 ficam iguais; só se junta a mediana do Zindi.
        model = json.loads(cc.MODEL_PATH.read_text(encoding="utf-8"))
        model["ml_ratio_by_source"] = zindi
    else:
        print("D71, caso 'nem A nem B': o modelo e o rank-v3 não mudam")
        return 0
    model["d71"] = meta
    return _write_model(model, export)


def cmd_mcp(args: argparse.Namespace) -> int:
    """Servidor MCP local, por stdio e só de leitura (D73). Nada vai para o stdout."""
    from radar import mcp_server

    try:
        server = mcp_server.build_server(mcp_server.Radar(args.db, _profile(args)))
    except (FileNotFoundError, db.SchemaError) as e:
        print(str(e), file=sys.stderr)
        return 2
    except ModuleNotFoundError as e:
        if not (e.name or "").startswith("mcp"):
            raise
        print(
            "falta o SDK do MCP: corre `uv sync --group mcp` em py/ "
            "(ou arranca com `uv run --group mcp radar-py mcp`)",
            file=sys.stderr,
        )
        return 2
    server.run("stdio")
    return 0


def load_dotenv(path: Path = REPO / ".env") -> None:
    """Lê VAR=valor do .env da raiz (privado), sem sobrepor o ambiente."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser(prog="radar-py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser, *, perfil: bool = True) -> None:
        p.add_argument("--db", type=Path, default=_default_db())
        if perfil:
            p.add_argument("--perfil", type=Path, default=None)

    p = sub.add_parser("rank", help="ranking por regras")
    common(p)
    p.add_argument("--top", type=int, default=15)
    p.set_defaults(func=cmd_rank)

    p = sub.add_parser("sheet", help="sync da Google Sheet")
    common(p)
    p.add_argument("--tab", default="Radar")
    p.add_argument("--dry-run", action="store_true", help="não escreve na Sheet")
    p.add_argument("--preview", default=str(REPO / "out" / "sheet_preview.json"))
    p.set_defaults(func=cmd_sheet)

    p = sub.add_parser("site", help="dados do site público (data/*.json)")
    common(p, perfil=False)
    p.add_argument("--out", default=str(REPO / "out" / "site"))
    p.set_defaults(func=cmd_site)

    p = sub.add_parser("health", help="página de saúde do pipeline")
    common(p, perfil=False)
    p.add_argument("--out", default=str(REPO / "out" / "site"))
    p.set_defaults(func=cmd_health)

    p = sub.add_parser("parity", help="comparação com a pesquisa manual")
    common(p)
    p.add_argument("--manual", required=True, help="JSON com as linhas da Sheet manual")
    p.set_defaults(func=cmd_parity)

    p = sub.add_parser("fx-update", help="taxas de câmbio do BCE")
    p.set_defaults(func=cmd_fx)

    p = sub.add_parser("concurrency", help="Fase 4: concorrência prevista (D67)")
    common(p, perfil=False)
    p.add_argument("--no-ml", action="store_true", help="só as baselines (sem LightGBM nem MLP)")
    p.add_argument("--export", help="com ganho, escreve o modelo final (JSON) neste caminho")
    p.add_argument("--d71", action="store_true", help="a medição da D71 (o Zindi no histórico)")
    p.set_defaults(func=cmd_concurrency)

    p = sub.add_parser("mcp", help="servidor MCP local, só de leitura (D73)")
    common(p)
    p.set_defaults(func=cmd_mcp)

    cli_llm.register(sub, common)
    cli_rejected.register(sub, common)
    cli_embed.register(sub, common)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
