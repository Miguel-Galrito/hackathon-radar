"""Comandos da Fase 4 com embeddings (D65 e D66), chamados pelo radar-py.

radar-py dedup-pairs --db ../out/ml-dedup.db [--dir <pasta dos lotes>] [--report F] [--force]
radar-py dedup-check d1 out [--dir <pasta>]      verifica a saída de um juiz (formato)
radar-py dedup-eval  [--dir <pasta>] [--report F] acordo entre juízes e P/R por método
radar-py distill     --dbs A.db,B.db [--gold F] [--models e5-small,bge-small] [--report F]

`dedup-pairs` e `distill` precisam do grupo opcional ml (`uv sync --group ml`);
`dedup-check` e `dedup-eval` só leem JSON.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DEDUP_DIR = REPO / "dados" / "gold" / "juizes" / "dedup"
GOLD_PATH = REPO / "dados" / "gold" / "gold.jsonl"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"relatório em {path}")


def cmd_dedup_pairs(args: argparse.Namespace) -> int:
    from radar import db
    from radar.ml import dedup_ml, embed

    conn = db.connect(args.db)
    built = dedup_ml.build(conn)
    chosen, info = dedup_ml.sample_pairs(built["strata"])
    meta = {
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "db": Path(args.db).name,
        "items": len(built["items"]),
        "pairs_universe": len(built["feats"]),
        "models": {
            m: f"{embed.MODELS[m].repo}@{embed.MODELS[m].revision}" for m in dedup_ml.MODELS
        },
        "primary": dedup_ml.PRIMARY,
        "thresholds": {m: vars(t) for m, t in dedup_ml.THRESHOLDS.items()},
        "date_tol_days": dedup_ml.DATE_TOL_DAYS,
        "positives": built["positives"],
    }
    batches, mapa = dedup_ml.make_batches(
        chosen, built["items"], built["texts"], built["feats"], built["strata"], info, meta
    )
    dedup_ml.write_batches(Path(args.dir), batches, mapa, force=args.force)
    print(
        f"{len(chosen)} pares em {len(batches)} lotes em {args.dir} "
        + " · ".join(f"{s} {v['sampled']}/{v['population']}" for s, v in info.items())
    )
    if args.report:
        _write(Path(args.report), dedup_ml.pairs_report(built, info, meta))
    return 0


def cmd_dedup_check(args: argparse.Namespace) -> int:
    from radar.ml import dedup_ml

    folder = Path(args.dir)
    batch = dedup_ml.read_jsonl(folder / f"{args.lote}.jsonl")
    path = folder / f"{args.lote}.{args.suffix}.jsonl"
    if not path.exists():
        print(f"falta {path.name}")
        return 1
    probs = dedup_ml.check_output(batch, dedup_ml.read_jsonl(path))
    for p in probs:
        print("PROBLEMA", p)
    print(f"{len(probs)} problemas")
    return 1 if probs else 0


def cmd_dedup_eval(args: argparse.Namespace) -> int:
    from radar.ml import dedup_ml

    text = dedup_ml.evaluate(Path(args.dir))
    print(text)
    if args.report:
        _write(Path(args.report), text)
    return 0


def cmd_distill(args: argparse.Namespace) -> int:
    from radar.ml import distill

    dbs = [Path(p) for p in args.dbs.split(",") if p]
    models = [m for m in args.models.split(",") if m]
    text, res = distill.run(Path(args.gold), dbs, models)
    print(text)
    if args.report:
        _write(Path(args.report), text)
        Path(args.report).with_suffix(".json").write_text(
            json.dumps(res, ensure_ascii=False, indent=1, default=str),
            encoding="utf-8",
            newline="\n",
        )
    return 0


def register(sub, common) -> None:
    p = sub.add_parser("dedup-pairs", help="pares entre fontes e lotes para os juízes (D65)")
    common(p, perfil=False)
    p.add_argument("--dir", default=str(DEDUP_DIR))
    p.add_argument("--report", default=str(REPO / "out" / "ml-dedup-pares.md"))
    p.add_argument("--force", action="store_true", help="refaz os lotes (só antes dos juízes)")
    p.set_defaults(func=cmd_dedup_pairs)

    p = sub.add_parser("dedup-check", help="verifica o formato da saída de um juiz (D65)")
    p.add_argument("lote", help="ex.: d1")
    p.add_argument("suffix", help="out (Opus) ou son (Sonnet)")
    p.add_argument("--dir", default=str(DEDUP_DIR))
    p.set_defaults(func=cmd_dedup_check)

    p = sub.add_parser("dedup-eval", help="acordo entre juízes e P/R por método (D65)")
    p.add_argument("--dir", default=str(DEDUP_DIR))
    p.add_argument("--report", default=str(REPO / "out" / "ml-dedup-eval.md"))
    p.set_defaults(func=cmd_dedup_eval)

    p = sub.add_parser("distill", help="classificador destilado: curva e comparação (D66)")
    p.add_argument("--dbs", required=True, help="bases com as extrações x4, separadas por vírgula")
    p.add_argument("--gold", default=str(GOLD_PATH))
    p.add_argument("--models", default="e5-small,bge-small")
    p.add_argument("--report", default=str(REPO / "out" / "ml-distill.md"))
    p.set_defaults(func=cmd_distill)
