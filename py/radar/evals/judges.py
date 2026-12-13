"""Dois juízes LLM às cegas → um rótulo do gold (D54, D55, D58, D70).

Onde os juízes concordam, fica o valor deles; onde discordam, a decisão do Miguel;
sem decisão, o Opus (o juiz principal), e isso fica dito em `adjudicated_by`.
Funções puras: o CLI (`radar-py judges-merge`) lê os ficheiros e grava o gold.
"""

from __future__ import annotations

import json

from radar.evals import agreement as ag
from radar.evals import gold

# Nos testes novos (D58, D70) os juízes também marcam estes dois campos, que a D30
# conta na `eligibility`; no gold antigo vinham do pré-preenchimento.
EXTRA_FIELDS = ("eligibility.min_age", "eligibility.partners_only")
TEST_FIELDS = (*ag.FIELDS, *EXTRA_FIELDS)
TEST2_FIELDS = TEST_FIELDS  # o nome antigo (D58)

LABELER_D54 = "juizes-d54:opus+sonnet"
LABELER_D58 = gold.TESTS["test2"].labeler
LABELER_D70 = gold.TESTS["test3"].labeler
# Os rótulos que contam para o mínimo da D30 com `--count-validated` (D54, D58, D70).
VALIDATED_PREFIXES = (LABELER_D54, *(t.labeler for t in gold.TESTS.values()))


def by_id_prefix(prefix: str) -> gold.JudgedTest | None:
    """O teste novo cujos lotes têm este prefixo de ids ("n" → teste 2), ou None."""
    return next((t for t in gold.TESTS.values() if t.id_prefix == prefix), None)


def labels_of(d: dict) -> dict:
    """Os campos críticos de uma linha de um juiz, prontos para o esquema."""
    out = {k: dict(d[k]) for k in ("is_hackathon", "eligibility", "format") if k in d}
    el = out.get("eligibility") or {}
    if el.get("restricted_to"):
        el["restricted_to"] = el["restricted_to"][:120]  # o limite do esquema
    return out


def disagreements(a: dict, b: dict, fields) -> list[str]:
    return [f for f in fields if ag.get(a, f) != ag.get(b, f)]


def combine(
    a: dict, b: dict, base: dict, fields, decided: dict | None = None
) -> tuple[dict, set[str]]:
    """Junta as marcações de dois juízes (`a` = Opus, `b` = Sonnet) sobre `base`.

    Para cada campo ("topo.sub"): se concordam, o valor deles com a citação de `a`;
    se discordam e há decisão em `decided[campo]`, esse valor com a citação do juiz
    que o deu (o de `a` se nenhum o deu); senão, o de `a`. Devolve (labels, quem
    decidiu: {"concordam", "miguel", "opus"})."""
    decided = decided or {}
    new = json.loads(json.dumps(base))
    who: set[str] = set()
    for f in fields:
        top, sub = f.split(".")
        va, vb = ag.get(a, f), ag.get(b, f)
        if va == vb:
            value, src, tag = va, a, "concordam"
        elif f in decided:
            value = decided[f]
            src = a if value == va else b if value == vb else a
            tag = "miguel"
        else:
            value, src, tag = va, a, "opus"
        who.add(tag)
        part = src.get(top) or {}
        new.setdefault(top, {})[sub] = value
        if f == "is_hackathon.value":
            new[top]["kind"] = (
                part.get("kind")
                if value == ag.get(src, f)
                else ("hackathon" if value else "competition")
            )
        if f == "format.value":
            new[top]["location"] = part.get("location") if value else None
        if f == "eligibility.open_to_portugal":
            new[top]["restricted_to"] = part.get("restricted_to") if value is False else None
        if value is not None and part.get("quote"):
            new[top]["quote"] = part.get("quote")
        if all(v is None for kk, v in new[top].items() if kk != "quote"):
            new[top]["quote"] = None
    return new, who


def labeler(prefix: str, who: set[str]) -> str:
    return (
        prefix
        + ("+miguel" if "miguel" in who else "")
        + ("+opus-desempata" if "opus" in who else "")
    )
