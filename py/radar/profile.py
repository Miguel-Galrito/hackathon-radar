"""Perfil usado na elegibilidade e no ranking.

O perfil pessoal (`perfil.yaml`) é privado e está fora do git. A página pública
usa o `perfil.example.yaml`, que é genérico. Os dois têm o mesmo formato.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from radar.text import fold

_FORMATS = {"remoto": "remote", "presencial": "in_person", "hibrido": "hybrid", "híbrido": "hybrid"}


@dataclass(frozen=True)
class Exclusion:
    motivo: str
    organizador: str | None = None
    evento: str | None = None
    regra_elegibilidade: str | None = None


@dataclass(frozen=True)
class Unavailable:
    day: date
    motivo: str


@dataclass(frozen=True)
class Profile:
    name: str
    student_level: str | None = None
    formats: frozenset[str] = frozenset({"remote", "in_person", "hybrid"})
    places: tuple[str, ...] = ()
    exclusions: tuple[Exclusion, ...] = ()
    unavailable: tuple[Unavailable, ...] = ()
    cv_weights: dict[str, int] = field(default_factory=dict)
    ml_partner: str | None = None  # quem treina modelos na equipa (nota "Bom para …")


def load(path: str | Path, name: str) -> Profile:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    pessoa = data.get("pessoa") or {}
    estudante = pessoa.get("estudante") or {}

    formats = frozenset(
        _FORMATS[fold(f)] for f in data.get("formatos_aceites") or [] if fold(f) in _FORMATS
    )
    exclusions = tuple(
        Exclusion(
            motivo=str(e.get("motivo", "")),
            organizador=e.get("organizador"),
            evento=e.get("evento"),
            regra_elegibilidade=e.get("regra_elegibilidade"),
        )
        for e in data.get("exclusoes") or []
    )
    unavailable = tuple(
        Unavailable(day=_as_date(u["data"]), motivo=str(u.get("motivo", "indisponível")))
        for u in data.get("indisponivel") or []
    )

    cv_weights: dict[str, int] = {}
    ranking = data.get("ranking") or {}
    for weight, names in (ranking.get("peso_cv_organizadores") or {}).items():
        for n in names or []:
            # "eventos pequenos ou organizadores desconhecidos" é uma nota, não um nome
            if len(str(n).split()) <= 3:
                cv_weights[str(n)] = int(weight)

    # ex.: perfil "doutoramento em IA; bom a criar e treinar modelos"
    ml_partner = next(
        (
            str(m.get("nome") or "a equipa")
            for m in data.get("equipa") or []
            if re.search(r"trein|modelo|\bIA\b|\bML\b", str(m.get("perfil", "")))
        ),
        None,
    )
    return Profile(
        name=name,
        student_level=estudante.get("nivel"),
        formats=formats or frozenset({"remote", "in_person", "hybrid"}),
        places=tuple(str(p) for p in data.get("locais_presenciais") or []),
        exclusions=exclusions,
        unavailable=unavailable,
        cv_weights=cv_weights,
        ml_partner=ml_partner,
    )


def _as_date(v: object) -> date:
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))
