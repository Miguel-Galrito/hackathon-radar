"""Verifica as decisões de um LLM-juiz sobre os desacordos do gold (D41).

    uv run python -m radar.evals.judge_check LOTE.jsonl DECISOES.jsonl

Cada linha das decisões: {"id", "fields": {campo: {"choice", "value"?, "quote"?, "reason"}}}.
- choice "A" ou "B": a resposta escolhida (cega: o juiz não sabe de quem é);
- choice "ambos": as duas são equivalentes;
- choice "nenhum": nenhuma está certa; o juiz dá `value` (os valores do campo, sem a
  quote) e `quote`, que tem de existir à letra no texto.
Falha (código 1) se faltar um item ou um campo, ou se uma decisão não validar.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import ValidationError

from radar.enrich.schema import Extraction
from radar.enrich.source_text import quote_found

CHOICES = ("A", "B", "ambos", "nenhum")


def check_decision(field: str, d: dict, text: str) -> list[str]:
    choice = d.get("choice")
    if choice not in CHOICES:
        return [f"{field}: choice inválido {choice!r}"]
    if not str(d.get("reason") or "").strip():
        return [f"{field}: falta reason"]
    if choice != "nenhum":
        return []
    value = d.get("value")
    if not isinstance(value, dict):
        return [f"{field}: 'nenhum' exige value (objeto)"]
    data = {**value, "quote": d.get("quote")}
    try:
        Extraction.model_validate({field: data})
    except ValidationError as e:
        return [f"{field}: {err['msg']}" for err in e.errors()]
    if d.get("quote") and not quote_found(d["quote"], text):
        return [f"{field}: citação não encontrada"]
    return []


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
        case = src.get(d.get("id"))
        if case is None:
            print(f"{d.get('id')}: id desconhecido")
            problems += 1
            continue
        seen.add(d["id"])
        fields = d.get("fields") or {}
        for f in case["fields"]:
            if f not in fields:
                print(f"{d['id']}: falta o campo {f}")
                problems += 1
                continue
            for p in check_decision(f, fields[f], case["text"]):
                print(f"{d['id']}: {p}")
                problems += 1
    for missing in sorted(set(src) - seen):
        print(f"{missing}: em falta")
        problems += 1
    print(f"{len(out)} linhas, {problems} problemas")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
