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


def kaggle_item(source_id: str, **kw):
    # NOW = 8 dez 12:00; aberta há 30 dias, fecha daqui a 60 → fator 90/30 = 3
    d = dict(source="kaggle", kind="ml_competition", participants=100, team_max=5,
             starts_at="2026-11-08T12:00:00Z", ends_at="2027-02-06T12:00:00Z",
             prize_total=10846, prize_currency="USD")  # fmt: skip
    d.update(kw)
    return make_item(source_id, **d)


@pytest.mark.parametrize(
    ("kw", "profile_name", "eff", "note"),
    [
        # 100 equipas × 3 (projeção) × 2 (com parceiro de ML)
        ({}, "pessoal", 600,
         "Conta equipas: 100 hoje, ~300 no prazo ao ritmo atual; "
         "prémio por pessoa numa equipa de 2."),
        # perfil sem parceiro: equipa de 1
        ({}, "generico", 300, "Conta equipas: 100 hoje, ~300 no prazo ao ritmo atual."),
        # competição a solo: nunca mais do que o team_max
        ({"team_max": 1}, "pessoal", 300, "Conta equipas: 100 hoje, ~300 no prazo ao ritmo atual."),
        # aberta há 2 dias: conta como 7 → 92/7 ≈ 13,1
        ({"starts_at": "2026-12-06T12:00:00Z", "ends_at": "2027-03-08T12:00:00Z"}, "generico", 1314,
         "Conta equipas: 100 hoje, ~1314 no prazo ao ritmo atual."),
        # sem datas: sem projeção
        ({"starts_at": None}, "generico", 100,
         "Conta equipas: 100 hoje, ~100 no prazo ao ritmo atual."),
    ],
)  # fmt: skip
def test_team_sources_projected_and_per_person(kw, profile_name, eff, note, personal, rates):
    profile = personal if profile_name == "pessoal" else Profile(name="generico")
    [r] = rank.rank_items([kaggle_item("k", **kw)], ctx(profile, rates))
    assert r.participants_eff == eff
    assert note in r.notes
    assert r.score == pytest.approx(10000 / eff / rank.HOURS_ML * r.deadline_mult, rel=1e-4)


def test_people_sources_unchanged_and_medians_skip_teams(personal, rates) -> None:
    # Uma fonte que conta pessoas não muda; as equipas do Kaggle não entram na mediana.
    zindi = make_item("z", source="zindi", kind="ml_competition", participants=100)
    k = kaggle_item("k", participants=5000)
    missing = make_item("m", source="zindi", kind="ml_competition",
                        prize_total=100, prize_currency="USD")  # fmt: skip
    rs = by_id(rank.rank_items([zindi, k, missing], ctx(personal, rates)))
    assert rs["z"].participants_eff == 100
    assert not any("equipas" in n for n in rs["z"].notes)
    assert rs["m"].participants_imputed and rs["m"].participants_eff == 100  # só o Zindi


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
    assert row["model"] == "rank-v2/pessoal"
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


# ── rank-v3: submissões previstas (D67) ─────────────────────────────────────


def stump_model(ml_ratio: float | None = 0.4) -> rank.TreeModel:
    """Uma árvore só: razão 0,25 até 500 inscritos, 0,1 acima (o log1p é o atributo 0)."""
    import math

    return rank.TreeModel.from_dict(
        {
            "format": "conc-v1",
            "ml_ratio": ml_ratio,
            "vocab": {"source": ["topcoder"], "group": [], "kind": ["hackathon"]},
            "trees": [
                {
                    "split_feature": 0,
                    "threshold": math.log1p(500),
                    "decision_type": "<=",
                    "default_left": True,
                    "missing_type": "None",
                    "left_child": {"leaf_value": 0.25},
                    "right_child": {"leaf_value": 0.1},
                }
            ],
        }
    )


def test_rank_v3_divides_by_predicted_submissions(personal, rates) -> None:
    small = make_item("s", prize_total=10846, prize_currency="USD", participants=200,
                      prize_cash_count=4)  # fmt: skip
    big = make_item("b", prize_total=10846, prize_currency="USD", participants=1000,
                    prize_cash_count=4)  # fmt: skip
    zindi = make_item("z", source="zindi", kind="ml_competition", participants=200,
                      prize_total=10846, prize_currency="USD")  # fmt: skip
    k = kaggle_item("k")
    items = [small, big, zindi, k]
    v2 = by_id(rank.rank_items(items, ctx(personal, rates)))
    c = ctx(personal, rates, concurrency=stump_model())
    v3 = by_id(rank.rank_items(items, c))
    assert c.model == "rank-v3/pessoal" and ctx(personal, rates).model == "rank-v2/pessoal"
    # Hackathon com 200 inscritos: 50 submissões previstas; o score sobe 4 vezes.
    assert v3["s"].submissions_eff == 50.0 and v3["s"].participants_eff == 200
    assert v3["s"].score == pytest.approx(v2["s"].score * 4, rel=1e-6)
    assert (v3["s"].p_any, v3["s"].p_win) == (0.02, 0.08)
    assert "Submissões previstas: ~50 de 200 inscritos" in " ".join(v3["s"].notes)
    # Acima de 500 inscritos a razão desce para 0,1.
    assert v3["b"].submissions_eff == 100.0
    # Competição de ML de uma fonte que conta pessoas: a mediana à parte (0,4).
    assert v3["z"].submissions_eff == 80.0
    assert v3["z"].submissions_basis == "mediana das competições de ML do histórico"
    # As equipas do Kaggle não mudam (já contam quem submete).
    assert v3["k"].submissions_eff == v3["k"].participants_eff == v2["k"].participants_eff
    assert v3["k"].score == pytest.approx(v2["k"].score, rel=1e-6)
    assert v2["s"].submissions_eff is None and v2["s"].p_win is None


def test_rank_v3_without_ml_ratio_uses_the_trees(personal, rates) -> None:
    zindi = make_item("z", source="zindi", kind="ml_competition", participants=200)
    [r] = rank.rank_items([zindi], ctx(personal, rates, concurrency=stump_model(None)))
    assert r.submissions_eff == 50.0 and r.submissions_basis == "modelo de concorrência"


def test_shipped_concurrency_model_is_valid() -> None:
    # O modelo no git (D67) carrega sem o LightGBM e dá razões entre 0 e 1.
    model = rank.TreeModel.load()
    assert model.meta["trained_on"]["events"] >= 200
    assert 0 < model.ml_ratio < 1
    ev = rank.PastEvent("devfolio", "x", "hackathon", None, None, "", 100, 0, None, None)
    assert 0 < model.ratio(ev) < 1
