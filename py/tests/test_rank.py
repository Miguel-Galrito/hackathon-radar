import json

import pytest

from radar import db, rank
from radar.profile import Profile
from tests.conftest import NOW, make_item


def ctx(profile, rates, **kw) -> rank.Context:
    return rank.Context(profile=profile, rates=rates, now=NOW, **kw)


def by_id(ranked):
    return {r.item.source_id: r for r in ranked}


@pytest.mark.parametrize(
    ("item", "status", "reason_part"),
    [
        (make_item("open", ends_at="2027-01-31T23:00:00Z"), "open", None),
        (make_item("soon", ends_at="2026-12-12T23:00:00Z"), "closing", None),
        (make_item("past", ends_at="2026-12-01T10:00:00Z"), "past", None),
        (
            make_item("closed", registration_deadline="2026-12-05T10:00:00Z"),
            "closed",
            "inscrições",
        ),
        (
            make_item(
                "tec",
                source="tecnico",
                name="Maratona HackX'27",
                format="in_person",
                location="Lisboa",
                starts_at="2027-04-16",
                ends_at="2027-04-18",
            ),
            "ineligible",
            "organização",
        ),  # fmt: skip
        (make_item("aws", eligibility="Only AWS Partner Network employees"), "ineligible", "AWS"),
        (make_item("hs", source="hackclub", eligibility="high school"), "ineligible", "secundário"),
        (
            make_item(
                "far",
                format="in_person",
                location="Pune, India",
                country_code="IN",
                starts_at="2027-01-10T04:00:00Z",
                ends_at="2027-01-11T04:00:00Z",
            ),
            "ineligible",
            "presencial fora de Lisboa",
        ),  # fmt: skip
        (
            make_item(
                "hyb",
                format="hybrid",
                location="Delhi",
                country_code="IN",
                starts_at="2027-01-10T04:00:00Z",
                ends_at="2027-01-11T04:00:00Z",
            ),
            "ineligible",
            "híbrido fora",
        ),  # fmt: skip
        (
            make_item(
                "map",
                format="in_person",
                location="Carcavelos, Portugal",
                starts_at="2026-12-14T12:00:00Z",
                ends_at="2026-12-14T22:00:00Z",
            ),
            "unavailable",
            "exame 14 dez",
        ),  # fmt: skip
        (
            make_item(
                "lx",
                format="in_person",
                location="Lisbon, Portugal",
                starts_at="2026-12-20T09:00:00Z",
                ends_at="2026-12-21T18:00:00Z",
            ),
            "open",
            None,
        ),  # fmt: skip
    ],
)
def test_status(item, status, reason_part, personal, rates) -> None:
    [r] = rank.rank_items([item], ctx(personal, rates))
    assert r.status == status
    if reason_part:
        assert reason_part in (r.reason or "")
    assert (r.rank is not None) == (status in rank.OPEN_STATUSES)


def test_text_rule_regional_round(personal, rates) -> None:
    it = make_item("cnc", source="unstop")
    text = "<p><strong>This State Round is exclusively for students studying in colleges</strong>"
    [r] = rank.rank_items([it], ctx(personal, rates, texts={it.key: text}))
    assert (r.status, r.reason_kind) == ("ineligible", "text")


def test_decision_no_removes_from_ranking(personal, rates) -> None:
    it = make_item("a", prize_total=1000, prize_currency="USD")
    [r] = rank.rank_items([it], ctx(personal, rates, decisions={it.key: "Não vou"}))
    assert r.status == "declined" and r.rank is None
    [r] = rank.rank_items([it], ctx(personal, rates, decisions={it.key: "Talvez"}))
    assert r.status == "open" and r.decision == "Talvez"


def test_score_formula(personal, rates) -> None:
    # 10 846 USD = 10 000 EUR; 200 inscritos; remoto = 25 h; Meta = CV 5 → fator 2
    it = make_item("m", organizers=("Meta",), prize_total=10846, prize_currency="USD",
                   participants=200, prize_cash_count=4)  # fmt: skip
    [r] = rank.rank_items([it], ctx(personal, rates))
    assert r.prize_eur == pytest.approx(10000, abs=0.01)
    assert (r.hours, r.cv, r.p_any) == (25.0, 5, 0.02)
    assert r.score == pytest.approx(10000 / 200 / 25 * 2.0, rel=1e-6)


def test_cv_weight_matches_whole_words(personal, rates) -> None:
    [r] = rank.rank_items([make_item("x", name="Metaverse Jam")], ctx(personal, rates))
    assert r.cv == 1


def test_participants_imputed_with_floor(personal, rates) -> None:
    items = [
        make_item("a", participants=10, prize_total=100, prize_currency="USD"),
        make_item("b", participants=20),
        make_item("c", prize_total=100, prize_currency="USD"),  # sem inscritos
    ]
    rs = by_id(rank.rank_items(items, ctx(personal, rates)))
    assert rs["a"].participants_eff == rank.PARTICIPANTS_FLOOR  # 10 < mínimo
    assert rs["c"].participants_imputed and rs["c"].participants_eff == 30  # mediana 15 → 30


def test_hours_in_person_from_duration(personal, rates) -> None:
    it = make_item("lx", format="in_person", location="Lisboa",
                   starts_at="2026-12-20T09:00:00Z", ends_at="2026-12-20T19:00:00Z")  # fmt: skip
    [r] = rank.rank_items([it], ctx(personal, rates))
    assert (r.hours, r.hours_basis) == (10.0, "duração do evento")


def test_deadline_near_map_is_penalised(personal, rates) -> None:
    near = make_item("near", ends_at="2026-12-15T22:00:00Z", prize_total=100,
                     prize_currency="USD", participants=100)  # fmt: skip
    far = make_item("far", ends_at="2026-12-25T22:00:00Z", prize_total=100,
                    prize_currency="USD", participants=100)  # fmt: skip
    rs = by_id(rank.rank_items([near, far], ctx(personal, rates)))
    assert rs["near"].deadline_mult == rank.NEAR_UNAVAILABLE_MULT
    assert rs["far"].deadline_mult == 1.0
    assert rs["far"].rank == 1 and rs["near"].rank == 2


def test_ml_competition_note_for_partner(personal, rates) -> None:
    [r] = rank.rank_items([make_item("z", kind="ml_competition")], ctx(personal, rates))
    assert any("Bom para Rita" in n for n in r.notes)
    generic = Profile(name="generico")
    [r] = rank.rank_items([make_item("z", kind="ml_competition")], ctx(generic, rates))
    assert r.notes == []


def test_ranking_order_and_duplicates(personal, rates) -> None:
    items = [
        make_item("low", prize_total=100, prize_currency="USD", participants=100),
        make_item("high", prize_total=5000, prize_currency="USD", participants=100),
        make_item("dup", source="hackathonmaxxing", url="https://example.org/high/"),
    ]
    rs = by_id(rank.rank_items(items, ctx(personal, rates)))
    assert (rs["high"].rank, rs["low"].rank) == (1, 2)
    assert rs["dup"].status == "duplicate" and rs["dup"].duplicate_of == "devfolio:high"


def test_save_is_idempotent(seeded, personal, rates) -> None:
    items = [make_item("a", prize_total=100, prize_currency="USD"), make_item("b")]
    conn = db.connect(seeded(items))
    c = ctx(personal, rates)
    first = rank.save(conn, rank.rank_items(db.load_items(conn), c), c)
    second = rank.save(conn, rank.rank_items(db.load_items(conn), c), c)
    assert (first.new, first.changed) == (2, 0)
    assert (second.new, second.changed, second.unchanged) == (0, 0, 2)
    row = conn.execute("SELECT model, details FROM predictions WHERE source_id='a'").fetchone()
    assert row["model"] == "rank-v1/pessoal"
    assert json.loads(row["details"])["fx_date"] == "2026-12-08"


def test_save_counts_changes(seeded, personal, rates) -> None:
    conn = db.connect(seeded([make_item("a")]))
    c = ctx(personal, rates)
    rank.save(conn, rank.rank_items(db.load_items(conn), c), c)
    c2 = ctx(personal, rates, decisions={("devfolio", "a"): "Não vou"})
    stats = rank.save(conn, rank.rank_items(db.load_items(conn), c2), c2)
    assert stats.changed == 1


def test_latest_decisions(seeded) -> None:
    conn = db.connect(seeded([make_item("a"), make_item("b")]))
    with conn:
        for sid, dec in (("a", "Talvez"), ("a", "Não vou"), ("b", None)):
            conn.execute(
                "INSERT INTO decisions (source, source_id, decision, read_at) "
                "VALUES ('devfolio', ?, ?, 't')",
                (sid, dec),
            )
    assert rank.latest_decisions(conn) == {("devfolio", "a"): "Não vou"}


def test_item_missing_from_latest_run_is_closed(personal, rates) -> None:
    gone = make_item("gone", last_seen_at="2026-12-07T10:00:00Z")
    here = make_item("here", last_seen_at="2026-12-08T10:00:05Z")
    c = ctx(personal, rates, source_runs={"devfolio": "2026-12-08T10:00:00Z"})
    rs = by_id(rank.rank_items([gone, here], c))
    assert (rs["gone"].status, rs["gone"].reason) == ("closed", "já não aparece na fonte")
    assert rs["here"].status == "open"


def test_latest_ok_runs(seeded) -> None:
    import sqlite3

    path = seeded([make_item("a")])
    raw = sqlite3.connect(path)
    raw.executemany(
        "INSERT INTO runs (run_id, source, started_at, status) VALUES (?, ?, ?, ?)",
        [("r1", "devfolio", "2026-12-07T10:00:00Z", "ok"),
         ("r2", "devfolio", "2026-12-08T10:00:00Z", "error")],
    )  # fmt: skip
    raw.commit()
    raw.close()
    assert db.latest_ok_runs(db.connect(path)) == {"devfolio": "2026-12-07T10:00:00Z"}
