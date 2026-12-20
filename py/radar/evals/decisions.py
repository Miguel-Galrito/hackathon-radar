"""A regra de adoção orientada à decisão (D80), pré-registada antes do teste 4.

A D30 conta a `eligibility` certa só com os 4 subcampos iguais ao gold. O ranking só
usa a extração para tirar um item da lista (`rank._ineligible_by_extraction`), por
isso a D80 mede o que muda no ranking: para cada item, a decisão "fica", "sai" ou
"extra", tirada da extração do modelo e da do gold com a mesma função.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from radar.enrich.schema import Extraction
from radar.evals.bakeoff import ADOPTION, ModelReport, Verdict, wilson


@dataclass(frozen=True)
class DecisionRule:
    min_accuracy: float = 0.90  # decisões certas
    min_wilson_low: float = 0.80  # limite inferior do IC de 95% das decisões certas
    max_wrong_out: float = 0.02  # itens que deviam ficar e o modelo tira (sobre os que ficam)
    bootstrap_iters: int = 10_000
    seed: int = 80


D80 = DecisionRule()


def decide(ex: Extraction) -> str:
    from radar.rank import _ineligible_by_extraction

    r = _ineligible_by_extraction(ex)
    if r is None:
        return "fica"
    return "extra" if r[0] == "extra" else "sai"


@dataclass
class DecisionReport:
    name: str
    n: int = 0
    correct: int = 0
    gold_stays: int = 0  # itens que, pelo gold, ficam no ranking
    wrong_out: int = 0  # desses, os que o modelo tira
    missed: int = 0  # itens que deviam sair ou ir para "extra" e o modelo deixa ficar
    per_item: dict | None = None

    @property
    def accuracy(self) -> float:
        return self.correct / self.n if self.n else 0.0

    @property
    def wrong_out_rate(self) -> float:
        return self.wrong_out / self.gold_stays if self.gold_stays else 0.0


def score(name: str, preds: dict, gold: dict) -> DecisionReport:
    rep = DecisionReport(name=name, per_item={})
    for key, g in gold.items():
        p = preds.get(key)
        if p is None:
            continue
        a, b = decide(g), decide(p)
        rep.n += 1
        rep.correct += a == b
        rep.per_item[key] = a == b
        if a == "fica":
            rep.gold_stays += 1
            rep.wrong_out += b != "fica"
        elif b == "fica":
            rep.missed += 1
    return rep


def paired_diff(a: DecisionReport, b: DecisionReport, rule: DecisionRule = D80):
    """Diferença de decisões certas a − b nos mesmos itens, com IC de 95% (bootstrap)."""
    keys = sorted(set(a.per_item or {}) & set(b.per_item or {}))
    if not keys:
        return (0.0, 0.0, 0.0)
    diffs = [int(a.per_item[k]) - int(b.per_item[k]) for k in keys]
    rng = random.Random(rule.seed)
    n, it = len(diffs), rule.bootstrap_iters
    boots = sorted(sum(rng.choice(diffs) for _ in range(n)) / n for _ in range(it))
    return (sum(diffs) / n, boots[int(0.025 * it)], boots[int(0.975 * it) - 1])


def judge(
    rep: ModelReport,
    dec: DecisionReport,
    rules: DecisionReport,
    reviewed: int,
    rule: DecisionRule = D80,
) -> Verdict:
    """A D80: as condições técnicas da D30 (gold, cobertura, citações, inválidas, p95)
    mais as de decisão, em vez da exatidão dos campos críticos."""
    reasons = []
    a = ADOPTION
    if reviewed < a.min_reviewed_gold:
        reasons.append(f"gold marcado: {reviewed} < {a.min_reviewed_gold}")
    if rep.coverage < a.min_coverage:
        reasons.append(f"cobertura {rep.coverage:.0%} < {a.min_coverage:.0%}")
    if rep.quote_validity < a.min_quote_validity:
        reasons.append(f"citações válidas {rep.quote_validity:.0%} < {a.min_quote_validity:.0%}")
    if rep.invalid_rate > a.max_invalid_rate:
        reasons.append(f"inválidas {rep.invalid_rate:.0%} > {a.max_invalid_rate:.0%}")
    p95 = rep.p95_ms()
    if p95 is not None and p95 > a.max_p95_ms:
        reasons.append(f"p95 {p95} ms > {a.max_p95_ms} ms")
    lo, _ = wilson(dec.correct, dec.n)
    if dec.accuracy < rule.min_accuracy:
        reasons.append(f"decisões certas {dec.accuracy:.0%} < {rule.min_accuracy:.0%}")
    if lo < rule.min_wilson_low:
        reasons.append(f"decisões: Wilson inferior {lo:.0%} < {rule.min_wilson_low:.0%}")
    if dec.wrong_out_rate > rule.max_wrong_out:
        reasons.append(f"tirou indevidamente {dec.wrong_out_rate:.1%} > {rule.max_wrong_out:.0%}")
    d, dlo, _ = paired_diff(dec, rules, rule)
    if dlo <= 0:
        reasons.append(f"contra as regras: {d * 100:+.1f} pp, IC inferior {dlo * 100:+.1f} pp ≤ 0")
    return Verdict(rep.name, not reasons, reasons)


def table(reports: list[DecisionReport], rules: DecisionReport) -> str:
    lines = [
        "## Decisões do ranking (D80)",
        "",
        "| | decisões certas [Wilson] | tirou indevidamente | deixou ficar indevidamente "
        "| contra as regras (IC 95%) |",
        "|---|---|---|---|---|",
    ]
    for r in [rules, *reports]:
        lo, hi = wilson(r.correct, r.n)
        vs = "—"
        if r is not rules:
            d, dlo, dhi = paired_diff(r, rules)
            vs = f"{d * 100:+.1f} pp [{dlo * 100:+.1f}; {dhi * 100:+.1f}]"
        lines.append(
            f"| {r.name} | {r.correct}/{r.n} ({r.accuracy:.1%}) [{lo:.0%}–{hi:.0%}] "
            f"| {r.wrong_out}/{r.gold_stays} | {r.missed} | {vs} |"
        )
    return "\n".join(lines)
