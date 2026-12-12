"""Dois juízes → um rótulo do gold (D54, D58) e o teste 2 à parte da divisão antiga."""

from __future__ import annotations

import json

from radar.enrich.schema import Extraction
from radar.evals import gold, judges


def _j(hack=True, kind="hackathon", students=True, pt=None, age=None, partners=None,
       restricted=None, fmt="in_person", loc="Pune, Índia", q="q"):  # fmt: skip
    return {
        "is_hackathon": {"quote": f"{q}-h", "value": hack, "kind": kind},
        "eligibility": {
            "quote": f"{q}-e",
            "students_ok": students,
            "open_to_portugal": pt,
            "min_age": age,
            "partners_only": partners,
            "restricted_to": restricted,
        },
        "format": {"quote": f"{q}-f" if fmt else None, "value": fmt, "location": loc},
    }


EMPTY = Extraction().model_dump()


def test_agree_keeps_value_and_opus_quote():
    a, b = _j(q="opus"), _j(q="sonnet")
    new, who = judges.combine(a, b, EMPTY, judges.TEST2_FIELDS)
    assert who == {"concordam"}
    assert new["is_hackathon"] == {"quote": "opus-h", "value": True, "kind": "hackathon"}
    assert new["format"]["location"] == "Pune, Índia"
    assert new["eligibility"]["quote"] == "opus-e"
    Extraction.model_validate(new)


def test_miguel_decides_and_quote_comes_from_the_judge_he_followed():
    a = _j(pt=None, q="opus")
    b = _j(pt=False, restricted="students across India", q="sonnet")
    decided = {"eligibility.open_to_portugal": False}
    new, who = judges.combine(a, b, EMPTY, judges.TEST2_FIELDS, decided)
    assert "miguel" in who
    assert new["eligibility"]["open_to_portugal"] is False
    assert new["eligibility"]["restricted_to"] == "students across India"
    assert new["eligibility"]["quote"] == "sonnet-e"


def test_without_decision_opus_wins_and_labeler_says_so():
    a, b = _j(fmt="remote", loc=None), _j(fmt=None, loc=None)
    new, who = judges.combine(a, b, EMPTY, judges.TEST2_FIELDS)
    assert new["format"]["value"] == "remote"
    assert judges.labeler(judges.LABELER_D58, who) == "juizes-d58:opus+sonnet+opus-desempata"


def test_null_format_clears_location_and_quote():
    a = _j(fmt=None, loc="Goa, Índia")
    new, _ = judges.combine(a, a, EMPTY, judges.TEST2_FIELDS)
    assert new["format"] == {"quote": None, "value": None, "location": None}


def test_hackathon_decision_takes_kind_and_quote_from_that_judge():
    a = _j(hack=False, kind="meetup", q="opus")
    b = _j(hack=True, kind="hackathon", q="sonnet")
    new, _ = judges.combine(a, b, EMPTY, judges.TEST2_FIELDS, {"is_hackathon.value": True})
    assert new["is_hackathon"] == {"quote": "sonnet-h", "value": True, "kind": "hackathon"}


def test_min_age_and_partners_only_are_judged_in_test2():
    a, b = _j(age=18), _j(age=None)
    assert judges.disagreements(a, b, judges.TEST2_FIELDS) == ["eligibility.min_age"]
    new, _ = judges.combine(a, b, EMPTY, judges.TEST2_FIELDS, {"eligibility.min_age": None})
    assert new["eligibility"]["min_age"] is None


def test_old_gold_lines_load_without_split(tmp_path):
    g = gold.GoldItem("unstop", "1", "h", Extraction().model_dump())
    line = {k: v for k, v in json.loads(json.dumps(g.__dict__)).items() if k != "split"}
    p = tmp_path / "gold.jsonl"
    p.write_text(json.dumps(line) + "\n", encoding="utf-8")
    (back,) = gold.load(p)
    assert back.split == ""
    back.split = "test2"
    gold.save(p, [back])
    assert gold.load(p)[0].split == "test2"


def test_labels_of_cuts_restricted_to_to_the_schema_limit():
    d = _j(pt=False, restricted="x" * 200)
    assert len(judges.labels_of(d)["eligibility"]["restricted_to"]) == 120
