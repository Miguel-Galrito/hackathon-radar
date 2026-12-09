"""Bake-off: exatidão por campo contra o gold, com IC de Wilson, e a regra de adoção.

A regra de adoção (ADOPTION) foi escrita e posta no git ANTES de haver
resultados (docs/DECISOES.md D31). Não se muda depois de ver os números; se
mudar, é uma decisão nova, com data, e o bake-off corre outra vez.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from radar.enrich.schema import Extraction
from radar.enrich.source_text import norm

# ── Regra de adoção (pré-registada) ─────────────────────────────────────────

CRITICAL_FIELDS = ("is_hackathon", "eligibility")


@dataclass(frozen=True)
class Adoption:
    min_reviewed_gold: int = 100  # itens do gold revistos por um humano
    min_accuracy: float = 0.90  # em cada campo crítico
    min_wilson_low: float = 0.80  # limite inferior do IC de 95% em cada campo crítico
    min_quote_validity: float = 0.95  # citações dadas que existem mesmo no texto
    max_invalid_rate: float = 0.05  # respostas que não validam no esquema
    max_p95_ms: int = 15_000
    min_coverage: float = 0.95  # itens do gold respondidos (sem quota esgotada)
    preference: tuple[str, ...] = ("gemini", "github", "groq", "ollama")


ADOPTION = Adoption()


# ── Métricas ────────────────────────────────────────────────────────────────


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de Wilson a 95% para uma proporção k/n."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def _same_text(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a is b
    na, nb = norm(a), norm(b)
    return na in nb or nb in na


def field_correct(name: str, pred: Extraction, gold: Extraction) -> bool:
    """Regra de "certo" por campo. A citação não entra: verifica-se à parte."""
    p, g = getattr(pred, name.split(".")[0]), getattr(gold, name.split(".")[0])
    if name == "is_hackathon":
        return p.value == g.value
    if name == "eligibility.open_to_portugal":
        return pred.eligibility.open_to_portugal == gold.eligibility.open_to_portugal
    if name == "eligibility.students_ok":
        return pred.eligibility.students_ok == gold.eligibility.students_ok
    if name == "eligibility":
        return (p.students_ok, p.open_to_portugal, p.partners_only, p.min_age) == (
            g.students_ok,
            g.open_to_portugal,
            g.partners_only,
            g.min_age,
        )
    if name == "team":
        return (p.min, p.max) == (g.min, g.max)
    if name == "platform":
        return _same_text(p.required, g.required)
    if name in ("trains_models", "travel"):
        return p.value == g.value
    if name == "how_it_works":
        # O resumo não se compara à letra: conta se ambos dizem (ou não dizem) algo.
        return (p.summary is None) == (g.summary is None)
    if name == "hours":
        if p.value is None or g.value is None:
            return p.value is g.value
        return abs(p.value - g.value) <= max(0.5 * g.value, 2)
    if name == "format":
        return p.value == g.value
    if name == "prizes":
        return _cash_multiset(pred) == _cash_multiset(gold)
    if name == "prizes.total":
        return _totals_match(pred.prizes.cash_total(), gold.prizes.cash_total())
    if name == "sponsors":
        return _jaccard(pred.sponsors.names, gold.sponsors.names) >= 0.8
    raise KeyError(name)


def _cash_multiset(ex: Extraction) -> list[tuple[str | None, int]]:
    return sorted((it.currency, round(it.amount)) for it in ex.prizes.items if it.cash)


def _totals_match(a: dict[str, float], b: dict[str, float]) -> bool:
    if set(a) != set(b):
        return False
    return all(abs(a[c] - b[c]) <= max(0.01 * b[c], 1) for c in b)


def _jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = {norm(x) for x in a}, {norm(x) for x in b}
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)


FIELDS = (
    "is_hackathon",
    "eligibility",
    "eligibility.open_to_portugal",
    "eligibility.students_ok",
    "team",
    "platform",
    "trains_models",
    "travel",
    "how_it_works",
    "hours",
    "format",
    "prizes",
    "prizes.total",
    "sponsors",
)


@dataclass
class FieldScore:
    correct: int = 0
    n: int = 0

    @property
    def accuracy(self) -> float:
        return self.correct / self.n if self.n else 0.0

    @property
    def ci(self) -> tuple[float, float]:
        return wilson(self.correct, self.n)


# Campos em que um null é uma abstenção: mede-se quantas vezes o modelo decide e,
# quando decide, quantas vezes acerta (o trade-off cobertura × exatidão, D44).
ABSTAIN_FIELDS = {
    "eligibility.open_to_portugal": lambda e: e.eligibility.open_to_portugal,
    "hours": lambda e: e.hours.value,
}


@dataclass
class Abstention:
    decided: int = 0  # o modelo deu um valor (não null)
    correct_when_decided: int = 0
    n: int = 0

    @property
    def coverage(self) -> float:
        return self.decided / self.n if self.n else 0.0

    @property
    def precision(self) -> float:
        return self.correct_when_decided / self.decided if self.decided else 0.0


@dataclass
class ModelReport:
    name: str
    gold_items: int = 0
    answered: int = 0
    invalid: int = 0
    quotes_total: int = 0
    quotes_found: int = 0
    http_429: int = 0
    latencies_ms: list[int] = field(default_factory=list)
    fields: dict[str, FieldScore] = field(default_factory=dict)
    abstention: dict[str, Abstention] = field(default_factory=dict)
    per_item: dict[tuple[str, str], dict[str, bool]] = field(default_factory=dict)

    @property
    def coverage(self) -> float:
        return self.answered / self.gold_items if self.gold_items else 0.0

    @property
    def quote_validity(self) -> float:
        return self.quotes_found / self.quotes_total if self.quotes_total else 1.0

    @property
    def invalid_rate(self) -> float:
        done = self.answered + self.invalid
        return self.invalid / done if done else 0.0

    def p95_ms(self) -> int | None:
        from radar.enrich.run import percentile

        return percentile(self.latencies_ms, 0.95)


def score(
    name: str,
    preds: dict[tuple[str, str], Extraction],
    gold: dict[tuple[str, str], Extraction],
) -> ModelReport:
    rep = ModelReport(name=name, gold_items=len(gold))
    rep.fields = {f: FieldScore() for f in FIELDS}
    rep.abstention = {f: Abstention() for f in ABSTAIN_FIELDS}
    for key, g in gold.items():
        p = preds.get(key)
        if p is None:
            continue
        rep.answered += 1
        marks = {f: field_correct(f, p, g) for f in FIELDS}
        rep.per_item[key] = marks
        for f, ok in marks.items():
            rep.fields[f].n += 1
            rep.fields[f].correct += ok
        for f, get in ABSTAIN_FIELDS.items():
            a = rep.abstention[f]
            a.n += 1
            if get(p) is not None:
                a.decided += 1
                a.correct_when_decided += marks[f]
    return rep


@dataclass
class Detection:
    """Classificador "não é hackathon": a classe positiva é is_hackathon=False
    (é o que tira um falso positivo do filtro por regras)."""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0


def _detect(preds, gold, positive) -> Detection:
    d = Detection()
    for key, g in gold.items():
        p = preds.get(key)
        if p is None:
            continue
        pos_p, pos_g = positive(p), positive(g)
        if pos_p and pos_g:
            d.tp += 1
        elif pos_p:
            d.fp += 1
        elif pos_g:
            d.fn += 1
        else:
            d.tn += 1
    return d


def restricted_detection(
    preds: dict[tuple[str, str], Extraction], gold: dict[tuple[str, str], Extraction]
) -> Detection:
    """Positivo = open_to_portugal=False (restrito a um sítio que exclui Portugal)."""
    return _detect(preds, gold, lambda e: e.eligibility.open_to_portugal is False)


def not_hackathon_detection(
    preds: dict[tuple[str, str], Extraction], gold: dict[tuple[str, str], Extraction]
) -> Detection:
    d = Detection()
    for key, g in gold.items():
        p = preds.get(key)
        if p is None:
            continue
        pos_p = p.is_hackathon.value is False
        pos_g = g.is_hackathon.value is False
        if pos_p and pos_g:
            d.tp += 1
        elif pos_p:
            d.fp += 1
        elif pos_g:
            d.fn += 1
        else:
            d.tn += 1
    return d


TOP_FIELDS = tuple(f for f in FIELDS if "." not in f)


def _values(ex: Extraction, name: str) -> dict:
    return {k: v for k, v in getattr(ex, name).model_dump().items() if k != "quote"}


def disagreements(pred: Extraction, gold: Extraction) -> list[tuple[str, dict, dict]]:
    """Os campos em que `pred` e `gold` discordam, com os valores de cada um."""
    return [
        (f, _values(pred, f), _values(gold, f))
        for f in TOP_FIELDS
        if not field_correct(f, pred, gold)
    ]


def paired_bootstrap(
    a: ModelReport, b: ModelReport, fld: str, iters: int = 2000, seed: int = 7
) -> tuple[float, float, float]:
    """Diferença de exatidão a − b no mesmo conjunto de itens, com IC de 95% (bootstrap pareado)."""
    keys = sorted(set(a.per_item) & set(b.per_item))
    if not keys:
        return (0.0, 0.0, 0.0)
    diffs = [int(a.per_item[k][fld]) - int(b.per_item[k][fld]) for k in keys]
    rng = random.Random(seed)
    n = len(diffs)
    boots = sorted(sum(rng.choice(diffs) for _ in range(n)) / n for _ in range(iters))
    return (sum(diffs) / n, boots[int(0.025 * iters)], boots[int(0.975 * iters) - 1])


@dataclass
class Verdict:
    name: str
    passed: bool
    reasons: list[str]


def judge(rep: ModelReport, reviewed: int, rule: Adoption = ADOPTION) -> Verdict:
    reasons = []
    if reviewed < rule.min_reviewed_gold:
        reasons.append(f"gold revisto por humano: {reviewed} < {rule.min_reviewed_gold}")
    if rep.coverage < rule.min_coverage:
        reasons.append(f"cobertura {rep.coverage:.0%} < {rule.min_coverage:.0%}")
    for f in CRITICAL_FIELDS:
        fs = rep.fields.get(f, FieldScore())
        lo, _ = fs.ci
        if fs.accuracy < rule.min_accuracy:
            reasons.append(f"{f}: exatidão {fs.accuracy:.0%} < {rule.min_accuracy:.0%}")
        if lo < rule.min_wilson_low:
            reasons.append(f"{f}: Wilson inferior {lo:.0%} < {rule.min_wilson_low:.0%}")
    if rep.quote_validity < rule.min_quote_validity:
        reasons.append(f"citações válidas {rep.quote_validity:.0%} < {rule.min_quote_validity:.0%}")
    if rep.invalid_rate > rule.max_invalid_rate:
        reasons.append(f"inválidas {rep.invalid_rate:.0%} > {rule.max_invalid_rate:.0%}")
    p95 = rep.p95_ms()
    if p95 is not None and p95 > rule.max_p95_ms:
        reasons.append(f"p95 {p95} ms > {rule.max_p95_ms} ms")
    return Verdict(rep.name, not reasons, reasons)


def adopt(verdicts: list[Verdict], rule: Adoption = ADOPTION) -> tuple[str | None, str | None]:
    """(adotado, failover): os dois primeiros fornecedores que passam, pela ordem de
    preferência. Uma variante com camada ("gemini+pp1") conta como o seu fornecedor;
    se as duas passam, fica a sem camada (menos peças)."""
    passed = [v.name for v in verdicts if v.passed]
    order: list[str] = []
    for prov in rule.preference:
        names = [n for n in passed if n.partition("+")[0] == prov]
        if names:
            order.append(min(names, key=lambda n: ("+" in n, n)))
    return (order[0] if order else None, order[1] if len(order) > 1 else None)
