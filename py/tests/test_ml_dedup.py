"""Deduplicação com embeddings (D65): só as partes que não precisam do torch."""

import json
from pathlib import Path

import pytest

from radar.evals.bakeoff import wilson
from radar.ml import dedup_ml as dm
from tests.conftest import make_item


def test_dates_ok_end_day_and_start_when_both_have_it() -> None:
    a = make_item("a", starts_at="2027-01-10T09:00:00Z", ends_at="2027-01-11T18:00:00Z")
    b = make_item("b", starts_at="2027-01-10T20:00:00Z", ends_at="2027-01-12T03:00:00Z")
    c = make_item("c", starts_at="2027-01-05T09:00:00Z", ends_at="2027-01-11T18:00:00Z")
    unstop = make_item("u", source="unstop", starts_at=None, ends_at="2027-01-11T23:00:00Z")
    other_end = make_item("o", starts_at=None, ends_at="2027-01-20T23:00:00Z")
    assert dm.dates_ok(a, b)  # fim no dia seguinte (fuso), início igual
    assert not dm.dates_ok(a, c)  # o mesmo fim, mas começa 5 dias antes
    assert dm.dates_ok(a, unstop)  # o Unstop não dá o início: conta só o fim
    assert not dm.dates_ok(a, other_end)


def _f(e5: float, bge: float, rule: bool = False, dates: bool = False) -> dict:
    return {
        "cos": {"e5-small": e5, "bge-small": bge},
        "rule": rule,
        "url_same": rule,
        "dates_ok": dates,
    }


def test_predict_three_methods() -> None:
    p = dm.predict(_f(0.96, 0.85))
    assert p == {
        "regras": False,
        "emb:e5-small": True,
        "comb:e5-small": False,  # parecido, mas as datas não batem
        "emb:bge-small": False,
        "comb:bge-small": False,
    }
    p = dm.predict(_f(0.90, 0.82, dates=True))
    assert p["comb:e5-small"] and p["comb:bge-small"] and not p["emb:e5-small"]
    assert all(dm.predict(_f(0.1, 0.1, rule=True))[m] for m in ("regras", "comb:e5-small"))


def test_strata() -> None:
    assert dm.stratum(_f(0.96, 0.5)) == "censo"
    assert dm.stratum(_f(0.5, 0.5, dates=True)) == "datas"
    assert dm.stratum(_f(0.90, 0.5)) == "perto"  # acima do comb do e5, datas diferentes
    assert dm.stratum(_f(0.5, 0.5)) == "resto"


def test_sample_pairs_census_all_and_fixed_seed() -> None:
    strata = {(0, i): "censo" for i in range(1, 4)}
    strata |= {(1, i): "datas" for i in range(2, 60)}
    strata |= {(2, i): "resto" for i in range(3, 200)}
    chosen, info = dm.sample_pairs(strata, {"datas": 10, "perto": 5, "resto": 4}, seed=1)
    assert info == {
        "censo": {"population": 3, "sampled": 3},
        "datas": {"population": 58, "sampled": 10},
        "perto": {"population": 0, "sampled": 0},
        "resto": {"population": 197, "sampled": 4},
    }
    assert {(0, 1), (0, 2), (0, 3)} <= set(chosen)
    assert dm.sample_pairs(strata, {"datas": 10, "resto": 4}, seed=1)[0] == chosen


def _built(n_pairs: int = 30):
    items = [make_item(str(i), source="luma" if i % 2 else "devevents") for i in range(2 * n_pairs)]
    pairs = [(2 * k, 2 * k + 1) for k in range(n_pairs)]
    feats = {p: _f(0.97 if k < 5 else 0.5, 0.5) for k, p in enumerate(pairs)}
    strata = {p: dm.stratum(f) for p, f in feats.items()}
    return items, feats, strata


def test_make_batches_ids_blind_rows_and_weights() -> None:
    items, feats, strata = _built()
    chosen, info = dm.sample_pairs(strata, {"resto": 20}, seed=3)
    texts = {items[0].key: "palavra " * 200}
    batches, mapa = dm.make_batches(chosen, items, texts, feats, strata, info, {"db": "x"})
    assert [len(b) for b in batches] == [25]
    rows = [r for b in batches for r in b]
    assert [r["id"] for r in rows] == [f"d{i:03d}" for i in range(1, 26)]
    # O juiz não vê o estrato, o cosseno nem as decisões dos métodos.
    assert all(set(r) == {"id", "a", "b"} for r in rows)
    assert all("cos" not in r["a"] and "stratum" not in r["a"] for r in rows)
    w = {p["stratum"]: p["weight"] for p in mapa["pairs"].values()}
    assert w == {"censo": 1.0, "resto": 25 / 20}
    excerpt = next(r[s]["excerpt"] for r in rows for s in "ab" if r[s]["excerpt"] is not None)
    assert len(excerpt) <= dm.EXCERPT_CHARS + 1 and excerpt.endswith("…")


def test_write_batches_refuses_to_overwrite(tmp_path: Path) -> None:
    dm.write_batches(tmp_path, [[{"id": "d001"}]], {"meta": {}, "pairs": {}})
    assert (tmp_path / "d1.jsonl").read_bytes().endswith(b"}\n")
    with pytest.raises(FileExistsError):
        dm.write_batches(tmp_path, [[{"id": "d001"}]], {"meta": {}, "pairs": {}})


def test_check_output() -> None:
    batch = [{"id": "d001"}, {"id": "d002"}]
    good = [
        {"id": "d001", "same": "sim", "reason": "o mesmo URL"},
        {"id": "d002", "same": "nao", "reason": "outra edição"},
    ]
    assert dm.check_output(batch, good) == []
    bad = [
        {"id": "d002", "same": "talvez", "reason": ""},
        {"id": "d001", "reason": "x", "same": "sim"},
    ]
    probs = dm.check_output(batch, bad)
    assert any("ordem" in p for p in probs)
    assert any("talvez" in p for p in probs)
    assert any("porquê" in p for p in probs)
    assert any("chaves" in p for p in probs)


def test_reference_agree_decided_unresolved() -> None:
    opus = {"d1": "sim", "d2": "não", "d3": "sim", "d4": "incerto"}
    son = {"d1": "sim", "d2": "sim", "d3": "não", "d4": "incerto"}
    ref = dm.reference(opus, son, {"d2": "não"})
    assert ref == {"d1": "sim", "d2": "não", "d3": None, "d4": None}


def test_rate_reduces_to_wilson_with_unit_weights() -> None:
    r = dm.Rate()
    for hit in (True, True, True, False):
        r.add(1.0, hit)
    assert r.value == 0.75 and r.n_eff == 4
    assert r.ci == wilson(3, 4)


def _pairs() -> dict:
    # censo: 3 pares; resto: 2 amostrados de uma população de 100.
    def p(stratum: str, e5: bool, comb: bool, weight: float) -> dict:
        return {
            "stratum": stratum,
            "weight": weight,
            "cos": {"e5-small": 0.0},
            "rule": False,
            "dates_ok": False,
            "pred": {"regras": False, "emb:e5-small": e5, "comb:e5-small": comb},
        }

    return {
        "d1": p("censo", True, True, 1),
        "d2": p("censo", True, False, 1),
        "d3": p("censo", False, True, 1),
        "d4": p("resto", False, False, 50),
        "d5": p("resto", False, False, 50),
    }


def test_precision_recall_weighted_and_sample() -> None:
    pairs = _pairs()
    ref = {"d1": "sim", "d2": "não", "d3": "sim", "d4": "não", "d5": "sim"}
    pops = {"censo": 3, "resto": 100}
    p, r = dm.precision_recall(pairs, ref, "emb:e5-small")
    assert (p.value, r.value) == (0.5, 1 / 3)
    p, r = dm.precision_recall(pairs, ref, "emb:e5-small", pops)
    assert p.value == 0.5  # os positivos estão todos no censo (peso 1)
    # revocação: 1 de (1 + 1 + 50): o duplicado do resto vale 50
    assert r.value == pytest.approx(1 / 52)
    # um par por resolver no resto: o outro passa a valer 100
    ref["d4"] = None
    _, r = dm.precision_recall(pairs, ref, "comb:e5-small", pops)
    assert r.value == pytest.approx(2 / 102)


def test_evaluate_end_to_end(tmp_path: Path) -> None:
    pairs = _pairs()
    mapa = {
        "meta": {
            "strata": {
                "censo": {"population": 3, "sampled": 3},
                "resto": {"population": 100, "sampled": 2},
            },
            "positives": {"emb:e5-small": 2},
        },
        "pairs": pairs,
    }
    (tmp_path / "mapa.json").write_text(json.dumps(mapa), encoding="utf-8")
    out = [
        {"id": k, "same": v, "reason": "porque sim"}
        for k, v in (("d1", "sim"), ("d2", "não"), ("d3", "sim"), ("d4", "não"), ("d5", "não"))
    ]
    son = [dict(r) for r in out]
    son[2]["same"] = "incerto"
    for name, rows in (("d1.out.jsonl", out), ("d1.son.jsonl", son)):
        lines = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
        (tmp_path / name).write_text(lines, encoding="utf-8")
    text = dm.evaluate(tmp_path)
    assert "| 5 | 4/5 (80%) |" in text
    assert "por resolver 1" in text
    assert "| emb:e5-small | 2 | 50% [" in text
    assert "Sensibilidade" in text
