"""Verifica um ficheiro de pré-preenchimento do gold contra o lote de origem.

    uv run python -m radar.evals.prefill_check LOTE.jsonl SAIDA.jsonl

Cada linha da saída: {"id", "content_hash", "labels"}. Falha (código 1) se faltar
algum item, se o esquema não validar ou se uma citação não existir no texto.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from radar.evals.gold import check


def main(argv: list[str]) -> int:
    src = {
        (d := json.loads(ln))["id"]: d
        for ln in Path(argv[0]).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    out = [
        json.loads(ln)
        for ln in Path(argv[1]).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    problems = 0
    seen = set()
    for d in out:
        item = src.get(d.get("id"))
        if item is None:
            print(f"{d.get('id')}: id desconhecido")
            problems += 1
            continue
        seen.add(d["id"])
        for p in check(d.get("labels", {}), item["text"]):
            print(f"{d['id']}: {p}")
            problems += 1
    for missing in sorted(set(src) - seen):
        print(f"{missing}: em falta")
        problems += 1
    print(f"{len(out)} linhas, {problems} problemas")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
