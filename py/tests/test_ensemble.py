"""Ensemble x2 × x3 e seleção por confiança (D49)."""

import pytest

from radar.enrich.schema import Extraction
from radar.evals import ensemble


def ex(**kw) -> Extraction:
    return Extraction.model_validate(kw)


def stu(v):
    return ex(eligibility={"students_ok": v, "quote": "x"} if v is not None else {})


def test_agreement_splits_accuracy_by_whether_the_versions_agree() -> None:
    gold = {("s", str(i)): stu(None) for i in range(4)}
    a = {("s", "0"): stu(None), ("s", "1"): stu(None), ("s", "2"): stu(True), ("s", "3"): stu(None)}
    b = {("s", "0"): stu(None), ("s", "1"): stu(True), ("s", "2"): stu(True), ("s", "3"): stu(None)}
    r = ensemble.agreement(a, b, gold, "eligibility.students_ok")
    assert (r.agree, r.agree_correct, r.disagree, r.disagree_correct) == (3, 2, 1, 0)
    assert r.n == 4


def test_abstain_on_disagreement_only_touches_the_named_fields() -> None:
    a = {("s", "1"): ex(eligibility={"students_ok": None, "open_to_portugal": True, "quote": "x"})}
    b = {("s", "1"): ex(eligibility={"students_ok": True, "open_to_portugal": False, "quote": "x"})}
    out = ensemble.abstain_on_disagreement(a, b, ("students_ok",))[("s", "1")]
    assert out.eligibility.students_ok is None
    assert out.eligibility.open_to_portugal is False  # não estava na lista
    both = ensemble.abstain_on_disagreement(a, b, ("students_ok", "open_to_portugal"))
    assert both[("s", "1")].eligibility.open_to_portugal is None


def test_abstain_keeps_items_missing_from_the_other_version() -> None:
    b = {("s", "1"): stu(True)}
    assert ensemble.abstain_on_disagreement({}, b, ("students_ok",)) == b


def test_selective_curve_goes_from_strict_to_full_coverage() -> None:
    gold = {("s", str(i)): stu(True) for i in range(4)}
    preds = {("s", "0"): stu(True), ("s", "1"): stu(True), ("s", "2"): stu(None),
             ("s", "3"): stu(True)}  # fmt: skip
    conf = {("s", "0"): 2, ("s", "1"): 2, ("s", "2"): 0, ("s", "3"): 1}
    pts = ensemble.selective_curve(preds, gold, "eligibility.students_ok", conf.__getitem__)
    assert [(p.threshold, p.kept, p.correct) for p in pts] == [(2, 2, 2), (1, 3, 3), (0, 4, 3)]
    assert pts[0].coverage == pytest.approx(0.5) and pts[-1].accuracy == pytest.approx(0.75)
