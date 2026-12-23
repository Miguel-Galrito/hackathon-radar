"""A regra D80 (decisões do ranking), pré-registada antes do teste 4."""

from radar.enrich.schema import Extraction
from radar.evals import decisions, gold


def ex(open_pt=None, students=None, is_h=True, kind="hackathon") -> Extraction:
    q = "Hackathon aberto a todos."
    return Extraction.model_validate({
        "is_hackathon": {"quote": q, "value": is_h, "kind": kind},
        "eligibility": {"quote": q if (open_pt is not None or students is not None) else None,
                        "open_to_portugal": open_pt, "students_ok": students},
    })  # fmt: skip


def test_decide_follows_the_ranking() -> None:
    assert decisions.decide(ex()) == "fica"
    assert decisions.decide(ex(students=True)) == "fica"  # true contra null não muda nada
    assert decisions.decide(ex(open_pt=False)) == "sai"
    assert decisions.decide(ex(is_h=False, kind="meetup")) == "sai"
    assert decisions.decide(ex(is_h=False, kind="competition")) == "extra"


def test_score_counts_wrong_out_and_missed() -> None:
    g = {("s", str(i)): ex() for i in range(8)} | {("s", "x"): ex(open_pt=False)}
    p = dict(g) | {("s", "0"): ex(open_pt=False), ("s", "x"): ex()}
    r = decisions.score("m", p, g)
    assert (r.n, r.correct, r.gold_stays, r.wrong_out, r.missed) == (9, 7, 8, 1, 1)


def test_test4_is_registered_with_the_decision_rule() -> None:
    t4 = gold.TESTS["test4"]
    assert (t4.decision, t4.id_prefix) == ("D80", "u")
    assert (
        "test4" in gold.DECISION_RULE_TESTS and "test4" in gold.SPENT_TESTS
    )  # medido a 23/12/2026
    assert decisions.D80.min_accuracy == 0.90 and decisions.D80.max_wrong_out == 0.02
