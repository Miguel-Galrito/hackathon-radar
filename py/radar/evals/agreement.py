"""Concordância entre dois marcadores (D52): % de acordo, kappa de Cohen e AC1 de Gwet.

`null` conta como uma categoria. O kappa desconta o acordo esperado por acaso a partir
das distribuições de cada marcador; quando uma categoria domina (ex.: 95% "true"), esse
acordo esperado fica perto de 1 e o kappa cai a pique com um só desacordo (o "paradoxo
do kappa", Feinstein & Cicchetti 1990). O AC1 de Gwet (2008) usa outro acordo esperado,
estável nesses casos. Reportam-se os dois.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

# Os campos críticos da D52 e as categorias possíveis de cada um (null incluído).
FIELDS: dict[str, tuple] = {
    "is_hackathon.value": (True, False),
    "eligibility.students_ok": (True, False, None),
    "eligibility.open_to_portugal": (True, False, None),
    "format.value": ("in_person", "hybrid", "remote", None),
}
DOMINANT = 0.85  # acima disto, conta o AC1 em vez do kappa (D52)
THRESHOLD = 0.8


def get(labels: dict, path: str):
    top, sub = path.split(".")
    return (labels.get(top) or {}).get(sub)


@dataclass
class Agreement:
    field: str
    n: int
    agree: int
    kappa: float | None
    ac1: float | None
    dominant: float  # fração da categoria mais frequente (nos dois marcadores juntos)

    @property
    def percent(self) -> float:
        return self.agree / self.n if self.n else 0.0

    @property
    def metric(self) -> str:
        return "AC1" if self.dominant > DOMINANT else "kappa"

    @property
    def value(self) -> float | None:
        return self.ac1 if self.metric == "AC1" else self.kappa

    @property
    def passes(self) -> bool:
        return self.value is not None and self.value >= THRESHOLD


def cohen_kappa(a: Sequence, b: Sequence) -> float | None:
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if pe == 1:
        return 1.0 if po == 1 else None
    return (po - pe) / (1 - pe)


def gwet_ac1(a: Sequence, b: Sequence, categories: Sequence) -> float | None:
    n, q = len(a), len(categories)
    if n == 0 or q < 2:
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(((ca[k] + cb[k]) / (2 * n)) * (1 - (ca[k] + cb[k]) / (2 * n)) for k in categories)
    pe /= q - 1
    return (po - pe) / (1 - pe)


def compare(pairs: Sequence[tuple[dict, dict]], field: str) -> Agreement:
    a = [get(x, field) for x, _ in pairs]
    b = [get(y, field) for _, y in pairs]
    both = Counter(a) + Counter(b)
    dom = max(both.values()) / (2 * len(a)) if a else 0.0
    return Agreement(
        field,
        len(a),
        sum(x == y for x, y in zip(a, b, strict=True)),
        cohen_kappa(a, b),
        gwet_ac1(a, b, FIELDS[field]),
        dom,
    )
