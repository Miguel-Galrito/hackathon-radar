"""Concorrência prevista (D67): divisão temporal, baselines, bootstrap e modelos."""

from __future__ import annotations

import random
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from radar import db
from radar.ml import concurrency as cc


def ev(i: int, reg: int, sub: int, *, source="topcoder", category="Development/Challenge",
       days: float = 10.0, prize: float | None = None) -> cc.PastEvent:  # fmt: skip
    end = datetime(2022, 1, 1, tzinfo=UTC) + timedelta(days=i)
    start = end - timedelta(days=days)
    return cc.PastEvent(
        source=source,
        source_id=str(i),
        kind="hackathon",
        category=category,
        starts_at=start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        ends_at=end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        registrants=reg,
        target=sub,
        prize_usd=prize,
        prize_count=3 if prize else None,
    )


def test_load_events_reads_past_events(db_path: Path) -> None:
    raw = sqlite3.connect(db_path)
    raw.executemany(
        """INSERT INTO past_events (source, source_id, kind, category, name, url, starts_at,
           ends_at, registrants, submitters, submissions, prize_total, prize_currency,
           prize_count, content_hash, first_seen_at, last_seen_at, changed_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'h','t','t','t')""",
        [
            ("topcoder", "a", "hackathon", "Design/Challenge", "A", "https://x/a",
             "2026-11-01T00:00:00Z", "2026-11-09T00:00:00Z", 59, 29, 56, 1050, "USD", 3),
            ("hackster", "513", "hackathon", "competition", "B", "https://x/b",
             "2026-07-07T19:00:00Z", "2026-08-17T06:59:00Z", 141, None, 19, None, None, None),
        ],
    )  # fmt: skip
    raw.commit()
    raw.close()
    conn = db.connect(db_path)
    events = cc.load_events(conn)
    assert [e.source_id for e in events] == ["513", "a"]  # pelo fim
    hs, tc = events
    assert hs.target == 19 and hs.prize_usd is None and hs.group == "hackster/competition"
    # Com as duas contagens, o alvo são as pessoas (29), não as entregas (56).
    assert tc.target == 29 and tc.prize_usd == 1050.0 and tc.duration_days == 8.0
    # O Python lê past_events, mas não escreve: a tabela é do Go.
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM past_events")


def test_temporal_split_is_by_end_date() -> None:
    events = [ev(i, 10, 2) for i in range(10)]
    random.Random(1).shuffle(events)
    train, test, cutoff = cc.temporal_split(events, 0.2)
    assert len(train) == 8 and len(test) == 2
    assert max(e.ends_at for e in train) < cutoff <= min(e.ends_at for e in test)


def test_median_ratio_baselines() -> None:
    train = [
        ev(0, 100, 10, category="Development/Challenge"),
        ev(1, 100, 20, category="Development/Challenge"),
        ev(2, 100, 50, category="Design/Challenge"),
        ev(3, 10, 5, source="hackster", category="competition"),
    ]
    b1 = cc.MedianRatio().fit(train)
    b2 = cc.MedianRatio(by_category=True).fit(train)
    assert b1.ratios == {"topcoder": 0.2, "hackster": 0.5}
    assert b2.ratios["topcoder/Development/Challenge"] == pytest.approx(0.15)
    new = ev(9, 200, 0, category="QA/Challenge")
    # Uma categoria nova cai na mediana da fonte.
    assert b2.predict([new]) == [pytest.approx(40.0)]
    assert b1.predict([ev(9, 40, 0, source="hackster")]) == [20.0]


def test_metrics_and_bootstrap() -> None:
    y = [10.0, 20.0, 30.0]
    assert cc.mae(y, [12.0, 18.0, 30.0]) == pytest.approx(4 / 3)
    assert cc.relative_mae(y, [12.0, 18.0, 30.0]) == pytest.approx(4 / 60)
    better, worse = [10.0, 21.0, 29.0], [15.0, 25.0, 35.0]
    d, lo, hi = cc.bootstrap_diff(y, better, worse, reps=500)
    assert d == pytest.approx((2 - 15) / 3) and lo <= d <= hi < 0
    # Mesma semente, mesmo resultado.
    assert cc.bootstrap_diff(y, better, worse, reps=500) == (d, lo, hi)


def synthetic(n: int = 600) -> list[cc.PastEvent]:
    """A razão depende da categoria e da duração: a mediana por fonte não o vê."""
    rng = random.Random(cc.SEED)
    out = []
    for i in range(n):
        cat = rng.choice(["Development/Challenge", "Development/First2Finish", "Design/Challenge"])
        days = rng.uniform(1, 30)
        base = {"Development/Challenge": 0.1, "Development/First2Finish": 0.3}.get(cat, 0.45)
        ratio = min(0.95, base + 0.01 * days)
        reg = rng.randint(10, 200)
        out.append(ev(i, reg, round(reg * ratio), category=cat, days=days))
    return out


def test_compare_without_ml_has_only_baselines() -> None:
    rep = cc.compare(synthetic(200), with_ml=False)
    assert [r.name for r in rep.rows][:2] == [
        "B1: mediana por fonte",
        "B2: mediana por fonte e categoria",
    ]
    assert rep.gain is None and rep.n_train + rep.n_test == 200
    assert rep.diff_b2_vs_b1[0] < 0  # a categoria ajuda nestes dados
    assert "B2 − B1" in cc.format_report(rep)


def test_lightgbm_beats_source_median_when_signal_exists() -> None:
    pytest.importorskip("lightgbm")
    pytest.importorskip("torch")
    rep = cc.compare(synthetic())
    names = [r.name for r in rep.rows]
    assert names[2:] == ["LightGBM (candidato)", "MLP (informativo)"]
    lgbm, b1 = rep.rows[2], rep.rows[0]
    assert lgbm.mae < b1.mae and rep.gain is True
    assert rep.lgbm_params["num_leaves"] in cc.LGBM_GRID
    # Determinístico: a mesma corrida dá o mesmo MAE.
    assert cc.compare(synthetic()).rows[2].mae == pytest.approx(lgbm.mae)


def test_lightgbm_without_signal_is_not_a_gain() -> None:
    pytest.importorskip("lightgbm")
    rng = random.Random(3)
    noise = [
        ev(i, (r := rng.randint(10, 200)), round(r * rng.uniform(0.1, 0.3))) for i in range(300)
    ]
    rep = cc.compare(noise, with_ml=True)
    # Sem sinal, o IC da diferença não fica todo abaixo de 0.
    assert rep.gain is False


def test_exported_trees_match_lightgbm_in_pure_python() -> None:
    pytest.importorskip("lightgbm")
    events = synthetic(400)
    # Valores em falta e categorias que o treino não viu, como no ranking.
    events += [
        cc.PastEvent("devfolio", "x1", "hackathon", None, None, "2023-01-01T00:00:00Z", 50, 5,
                     None, None),
        cc.PastEvent("topcoder", "x2", "ml_competition", "Nova/Coisa", None,
                     "2023-01-02T00:00:00Z", 500, 50, 10_000.0, 2),
    ]  # fmt: skip
    lg = cc.LGBMRatio().fit(events[:300])
    model = cc.export_model(lg, events[:300], {"B1": {"mae": 1.0}})
    tree = cc.TreeModel.from_dict(model)
    got = [tree.ratio(e) for e in events]
    want = lg.predict_ratio(events)
    assert max(abs(a - b) for a, b in zip(got, want, strict=True)) < 1e-9
    assert model["trained_on"]["events"] == 300 and "name" not in str(model["trained_on"])
    with pytest.raises(ValueError):
        cc.TreeModel.from_dict({**model, "format": "outro"})
