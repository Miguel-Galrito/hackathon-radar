"""Comandos da T7 (D63): a revocação do filtro "é um hackathon?" do Go.

radar-py rejected-build --db ../out/rej-ingest.db    amostra → lotes r1… e mapa.json
radar-py rejected-check r1 out                       verifica as marcações de um juiz
radar-py rejected-eval  --db ../out/rej-ingest.db    acordo dos juízes e fração de hackathons

A pasta dos lotes é, por omissão, dados/gold/juizes/rejeitados (privada).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from radar import db
from radar.evals import rejected as rj

REPO = Path(__file__).resolve().parents[1].parent
DEFAULT_DIR = REPO / "dados" / "gold" / "juizes" / "rejeitados"


def cmd_build(args: argparse.Namespace) -> int:
    items = rj.load(db.connect(args.db))
    by = Counter((it.source, it.rule) for it in items)
    print(f"{len(items)} rejeitados fora de hackathons: "
          + ", ".join(f"{s}/{r} {n}" for (s, r), n in sorted(by.items())))  # fmt: skip
    picked = rj.sample(items, args.n, args.seed)
    lots, mapping = rj.batches(picked, args.per_batch, args.prefix)
    folder = Path(args.dir)
    try:
        paths = rj.write_batches(folder, lots, mapping, args.prefix)
    except FileExistsError as e:
        print(e)
        return 1
    empty = sum(1 for it in picked if not it.excerpt.strip())
    print(f"amostra: {len(picked)} (semente {args.seed}); {len(paths)} lotes de até "
          f"{args.per_batch} em {folder}; {empty} com o texto vazio")  # fmt: skip
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    folder = Path(args.dir)
    lot = rj.read_jsonl(folder / f"{args.lot}.jsonl")
    path = folder / f"{args.lot}.{args.suffix}.jsonl"
    if not path.exists():
        print(f"falta {path.name}")
        return 1
    marks = rj.read_jsonl(path)
    probs = rj.check(lot, marks)
    for p in probs:
        print("PROBLEMA", p)
    print(f"{len(marks)} itens; {len(probs)} problemas")
    return 1 if probs else 0


def cmd_eval(args: argparse.Namespace) -> int:
    folder = Path(args.dir)
    mapping = json.loads((folder / "mapa.json").read_text(encoding="utf-8"))
    lots = rj.load_lots(folder, args.prefix)
    opus, sonnet = rj.load_marks(folder, rj.OPUS), rj.load_marks(folder, rj.SONNET)
    rules, pop = {}, {}
    if args.db:
        items = rj.load(db.connect(args.db))
        rules = {it.key: it.rule for it in items}
        pop = rj.population(items)
    decisions = {}
    if args.decisions:
        decisions = json.loads(Path(args.decisions).read_text(encoding="utf-8"))
    missing = [i for i in lots if i not in opus or i not in sonnet]
    if missing:
        print(f"aviso: {len(missing)} itens sem as duas marcações (ex.: {missing[:3]})")
    rep = rj.evaluate(lots, opus, sonnet, mapping, rules, decisions, pop)
    out = rj.render(rep)
    print(out)
    if args.report:
        Path(args.report).write_bytes(out.encode("utf-8"))
    dis = folder / "desacordos.json"
    dis.write_bytes(json.dumps(rep.disagreements, ensure_ascii=False, indent=1).encode("utf-8"))
    print(f"{len(rep.disagreements)} desacordos em {dis}")
    return 0


def register(sub, common) -> None:
    p = sub.add_parser("rejected-build", help="amostra dos rejeitados pelo filtro do Go (T7)")
    common(p, perfil=False)
    p.add_argument("--dir", default=str(DEFAULT_DIR))
    p.add_argument("--n", type=int, default=rj.SAMPLE_MAX)
    p.add_argument("--seed", type=int, default=rj.SEED)
    p.add_argument("--per-batch", type=int, default=rj.PER_BATCH)
    p.add_argument("--prefix", default=rj.PREFIX)
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("rejected-check", help="verifica as marcações de um juiz (T7)")
    p.add_argument("lot", help="o lote, ex.: r1")
    p.add_argument("suffix", choices=("out", "son"), help="out = Opus, son = Sonnet")
    p.add_argument("--dir", default=str(DEFAULT_DIR))
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("rejected-eval", help="acordo dos juízes e fração de hackathons (T7)")
    p.add_argument("--dir", default=str(DEFAULT_DIR))
    p.add_argument("--db", type=Path, default=None, help="para a regra e a população")
    p.add_argument("--prefix", default=rj.PREFIX)
    p.add_argument("--decisions", default=None, help='JSON {"r001": true, …} do Miguel')
    p.add_argument("--report", default=None, help="grava também o relatório em Markdown")
    p.set_defaults(func=cmd_eval)
