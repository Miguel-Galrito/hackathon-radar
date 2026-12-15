"""Dados do site público (D28, D72): só fontes publicáveis, só factos, chaves fixas."""

import json
import sqlite3
from pathlib import Path

from radar import rank
from radar.cli import main
from radar.profile import Profile
from radar.publish import site
from tests.conftest import NOW, make_item

FORBIDDEN = ("mlh", "zindi", "topcoder", "watch", "devpost", "eventbrite", "meetup", "hackquest",
             "kaggle")  # fmt: skip


def export(items, rates) -> dict:
    ctx = rank.Context(profile=Profile(name="generico"), rates=rates, now=NOW)
    ranked = rank.rank_items(items, ctx)
    return site.export_ranking(ranked, generated_at=NOW, fx_day=rates.day, model=ctx.model)


def test_only_publishable_sources(rates) -> None:
    items = [
        make_item("d", source="devfolio", name="Devfolio Jam"),
        make_item("m", source="mlh", name="MLH Event"),
        make_item("z", source="zindi", kind="ml_competition", name="Zindi Challenge"),
        make_item("t", source="topcoder", name="Topcoder Thing"),
        make_item("k", source="kaggle", kind="ml_competition", name="Kaggle Comp"),
        make_item("n", source="fonte-nova", name="Fonte Nova"),
    ]
    data = export(items, rates)
    assert [e["name"] for e in data["events"]] == ["Devfolio Jam"]
    assert data["counts"] == {"published": 1, "hidden_by_terms": 5}
    text = site.dumps(data)
    for hidden in ("MLH Event", "Zindi Challenge", "Topcoder Thing", "Kaggle Comp", "Fonte Nova"):
        assert hidden not in text


def test_never_publishable() -> None:
    for source in FORBIDDEN:
        assert source not in site.PUBLISHABLE


def test_events_have_only_allowed_keys(rates) -> None:
    items = [
        make_item("a", prize_total=5000, prize_currency="USD", prize_cash_count=3,
                  participants=7357, themes=("ThemeXYZ",), eligibility="Students only"),
        make_item("b", source="luma", format="in_person", location="Lisboa",
                  starts_at="2026-12-20T09:00:00Z", ends_at="2026-12-21T18:00:00Z"),
    ]  # fmt: skip
    data = export(items, rates)
    assert len(data["events"]) == 2
    for e in data["events"]:
        assert tuple(e) == site.EVENT_KEYS
        assert tuple(e["why"]) == site.WHY_KEYS
        if e["prize"] is not None:
            assert tuple(e["prize"]) == site.PRIZE_KEYS
    text = site.dumps(data)
    # inscritos, temas e elegibilidade não estão na lista do TERMOS ("O que a página mostra")
    assert "7357" not in text and "ThemeXYZ" not in text and "Students" not in text


def test_why_explains_the_score(rates) -> None:
    data = export([make_item("a", prize_total=1000, prize_currency="EUR")], rates)
    (e,) = data["events"]
    w = e["why"]
    assert w["hours"] == 25.0 and w["hours_basis"] == "rule_online"
    assert w["cv_factor"] == 1.0 and w["deadline_factor"] == 1.0
    assert e["prize"] == {"amount": 1000, "currency": "EUR", "eur": 1000.0}
    # rank-v2 (sem o modelo no Context): divide pelos inscritos imputados, sem submissões
    assert w["submissions"] is None and w["submissions_basis"] is None


def test_location_only_for_physical_events(rates) -> None:
    items = [
        make_item("r", location="Bangalore"),
        make_item("p", source="luma", format="in_person", location="Lisboa",
                  starts_at="2026-12-20T09:00:00Z", ends_at="2026-12-20T18:00:00Z"),
    ]  # fmt: skip
    by_name = {e["name"]: e for e in export(items, rates)["events"]}
    assert by_name["Evento r"]["location"] is None
    assert by_name["Evento p"]["location"] == "Lisboa"
    assert by_name["Evento p"]["starts_on"] == "2026-12-20"


def test_positions_follow_rank(rates) -> None:
    items = [
        make_item("low", prize_total=100, prize_currency="EUR"),
        make_item("hidden", source="mlh", prize_total=99999, prize_currency="EUR"),
        make_item("high", prize_total=9000, prize_currency="EUR"),
    ]
    events = export(items, rates)["events"]
    assert [(e["position"], e["name"]) for e in events] == [(1, "Evento high"), (2, "Evento low")]


def test_closed_and_past_are_not_listed(rates) -> None:
    items = [
        make_item("past", name="Passado", ends_at="2026-12-01T00:00:00Z"),
        make_item("closed", name="Fechado", registration_deadline="2026-12-01T00:00:00Z"),
    ]
    assert export(items, rates)["events"] == []


def test_credits_for_sources_that_ask(rates) -> None:
    data = export([make_item("h", source="hackathonmaxxing", name="Lisbon Hack")], rates)
    by_id = {s["id"]: s for s in data["sources"]}
    assert by_id["hackathonmaxxing"]["credit_url"] == "https://www.hackathonmaxxing.com/"
    assert by_id["hackathonmaxxing"]["events"] == 1
    assert by_id["hackclub"]["credit"] == "Hack Club Hackathons"
    assert by_id["devevents"]["credit"] == "via dev.events"


def test_text_is_data_not_html(rates) -> None:
    # O Vue escapa o texto; aqui só se garante que vai tal e qual, como JSON válido.
    data = export([make_item("x", name="<script>alert(1)</script>")], rates)
    assert json.loads(site.dumps(data))["events"][0]["name"] == "<script>alert(1)</script>"


def test_export_is_deterministic(rates) -> None:
    items = [make_item("a", prize_total=500, prize_currency="USD"), make_item("b")]
    assert site.dumps(export(items, rates)) == site.dumps(export(items, rates))


def test_cli_site_writes_both_files(seeded, tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    db_path = seeded([make_item("a", name="Hack A"), make_item("m", source="mlh", name="MLH B")])
    conn = sqlite3.connect(db_path)
    conn.execute(
        """INSERT INTO runs (run_id, source, started_at, finished_at, status, items_seen,
           items_new, items_changed, items_unchanged, errors, http_requests, http_retries)
           VALUES ('r1','luma','2099-01-01T00:00:00Z','2099-01-01T00:00:05Z','ok',
           1,1,0,0,0,1,0)"""
    )
    conn.commit()
    conn.close()
    out = tmp_path / "public"
    assert main(["site", "--db", str(db_path), "--out", str(out)]) == 0
    ranking = json.loads((out / "data" / "ranking.json").read_text(encoding="utf-8"))
    health = json.loads((out / "data" / "health.json").read_text(encoding="utf-8"))
    assert [e["name"] for e in ranking["events"]] == ["Hack A"]
    assert ranking["model"].endswith("/generico")
    assert [s["source"] for s in health["sources"]] == ["luma"]
    assert not (out / "index.html").exists()
    assert "1 abertos de fontes sem autorização" in capsys.readouterr().out
