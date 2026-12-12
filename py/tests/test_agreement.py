"""Kappa de Cohen e AC1 de Gwet (D52), com valores calculados à mão."""

import pytest

from radar.evals import agreement as ag


def test_kappa_and_ac1_hand_computed() -> None:
    a, b = [1, 1, 0, 0], [1, 0, 0, 0]
    # po = 0.75; pe = .5*.25 + .5*.75 = .5 → kappa = .5
    assert ag.cohen_kappa(a, b) == pytest.approx(0.5)
    # π1 = .375, π0 = .625; pe = 2 * .375 * .625 = .46875 → AC1 = .28125 / .53125
    assert ag.gwet_ac1(a, b, (0, 1)) == pytest.approx(0.28125 / 0.53125)


def test_kappa_paradox_and_ac1_stability() -> None:
    # 19 de 20 "true" nos dois e um só desacordo: o kappa vai a 0, o AC1 fica alto.
    a = [True] * 19 + [False]
    b = [True] * 20
    assert ag.cohen_kappa(a, b) == pytest.approx(0.0)
    assert ag.gwet_ac1(a, b, (True, False)) > 0.9


def test_perfect_agreement_on_one_category() -> None:
    assert ag.cohen_kappa([True] * 5, [True] * 5) == 1.0


def test_compare_uses_ac1_when_one_category_dominates() -> None:
    h = {"is_hackathon": {"value": True}}
    pairs = [(h, h)] * 19 + [({"is_hackathon": {"value": False}}, h)]
    r = ag.compare(pairs, "is_hackathon.value")
    assert r.n == 20 and r.agree == 19 and r.metric == "AC1" and r.passes
    mixed = [
        ({"format": {"value": v}}, {"format": {"value": v}}) for v in ("remote", "in_person", None)
    ]
    r = ag.compare(mixed * 3, "format.value")
    assert r.metric == "kappa" and r.kappa == 1.0 and r.passes
