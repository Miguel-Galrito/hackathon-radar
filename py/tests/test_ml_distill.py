"""Classificador destilado (D66): métricas e partes em Python puro; o treino só com o
grupo ml (importorskip, o CI não o instala)."""

import random

import pytest

from radar.enrich.schema import Extraction
from radar.ml import distill as ds
from radar.ml.embed import chunks


def test_label_and_trainable() -> None:
    ex = Extraction.model_validate(
        {
            "is_hackathon": {"value": False, "kind": "meetup", "quote": "a meetup"},
            "eligibility": {"open_to_portugal": None},
        }
    )
    assert ds.label(ex, "is_hackathon") == "false"
    assert ds.label(ex, "open_to_portugal") == "null"
    assert ds.label(None, "is_hackathon") is None
    assert not ds.trainable("is_hackathon", "null")  # abstenção do professor
    assert ds.trainable("open_to_portugal", "null")  # "o texto não diz" é uma classe
    assert not ds.trainable("open_to_portugal", None)


def test_f1_macro_by_hand() -> None:
    gold = ["true"] * 8 + ["false"] * 2
    pred = ["true"] * 7 + ["false"] + ["false", "true"]
    # true: TP 7, FP 1, FN 1 → 14/16; false: TP 1, FP 1, FN 1 → 2/4
    assert ds.f1_macro(gold, pred, ("true", "false")) == pytest.approx((14 / 16 + 0.5) / 2)
    # uma previsão fora das classes (null em is_hackathon) só conta como erro
    assert ds.f1_macro(["true", "false"], ["null", "false"], ("true", "false")) == pytest.approx(
        (0 + 1) / 2
    )
    # uma classe ausente do gold e das previsões não entra na média
    assert ds.f1_macro(["true"], ["true"], ("true", "false", "null")) == 1.0


def test_bootstrap_ci() -> None:
    gold = ["true"] * 30 + ["false"] * 10
    assert ds.bootstrap_ci(gold, [gold], ("true", "false"), iters=200) == (1.0, 1.0)
    rng = random.Random(1)
    noisy = [g if rng.random() < 0.8 else ("false" if g == "true" else "true") for g in gold]
    lo, hi = ds.bootstrap_ci(gold, [noisy], ("true", "false"), iters=300)
    point = ds.f1_macro(gold, noisy, ("true", "false"))
    assert lo <= point <= hi and lo < hi
    assert ds.bootstrap_ci(gold, [noisy], ("true", "false"), iters=300) == (lo, hi)


def test_curve_points() -> None:
    assert ds.curve_points(277) == [100, 250, 277]
    assert ds.curve_points(80) == [80]
    assert ds.curve_points(1200) == [100, 250, 500, 1000, 1200]


def _ex(i: int, group: str = "", source: str = "unstop", teacher: str = "true") -> ds.Example:
    return ds.Example(
        key=(source, str(i)),
        split="",
        source=source,
        text=f"texto {i}",
        gold={"is_hackathon": teacher, "open_to_portugal": "null"},
        teacher={"is_hackathon": teacher, "open_to_portugal": "null"},
        teacher_raw={"is_hackathon": teacher, "open_to_portugal": "null"},
        rules={"is_hackathon": "true", "open_to_portugal": "null"},
        group=group or f"{source}:{i}",
    )


def test_assign_folds_keeps_groups_and_balances() -> None:
    exs = [_ex(i) for i in range(48)] + [_ex(100, "g"), _ex(101, "g")]
    exs += [_ex(200 + i, teacher="false") for i in range(5)]
    folds = ds.assign_folds(exs, k=5, seed=3)
    assert folds[("unstop", "100")] == folds[("unstop", "101")]
    sizes = [list(folds.values()).count(k) for k in range(5)]
    assert max(sizes) - min(sizes) <= 2
    neg = {folds[e.key] for e in exs if e.teacher["is_hackathon"] == "false"}
    assert len(neg) == 5  # as 5 negativas do professor, uma por parte
    assert ds.assign_folds(exs, k=5, seed=3) == folds
    assert ds.assign_folds(exs, k=5, seed=4) != folds


def test_chunks() -> None:
    assert chunks("") == [""]
    text = " ".join(f"w{i}" for i in range(650))
    parts = chunks(text, words=300)
    assert [len(p.split()) for p in parts] == [300, 300, 50]
    assert len(chunks(text, words=10, max_chunks=8)) == 8


def test_cross_fit_learns_and_never_sees_its_test_item() -> None:
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    rng = np.random.default_rng(0)
    exs, rows = [], []
    for i in range(120):
        t = "true" if i % 4 else "false"
        e = _ex(i, teacher=t)
        exs.append(e)
        rows.append(rng.normal(1.0 if t == "true" else -1.0, 0.3, size=8))
    x = np.vstack(rows)
    pts = ds.cross_fit(exs, x, "is_hackathon", seeds=(0, 1), points=(50,))
    assert [p.n for p in pts] == [50, "todos"]
    gold = [e.gold["is_hackathon"] for e in exs]
    for p in pts:
        assert len(p.preds) == 2
        assert all(ds.f1_macro(gold, pr, ("true", "false")) > 0.95 for pr in p.preds)
    # um item com o vetor "errado" é previsto pelo que as outras partes ensinam
    x2 = x.copy()
    x2[0] = 5.0  # o item 0 é "false" no professor; o vetor puxa para "true"
    pts = ds.cross_fit(exs, x2, "is_hackathon", seeds=(0,), points=())
    assert pts[-1].preds[0][0] == "true"


def test_fit_predict_single_class() -> None:
    assert ds.fit_predict(None, ["true", "true"], [1, 2, 3]) == ["true"] * 3
