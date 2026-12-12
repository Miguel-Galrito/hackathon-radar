from radar import rank
from radar.profile import Profile
from radar.publish import site
from tests.conftest import NOW, make_item


def render(items, rates) -> str:
    ranked = rank.rank_items(items, rank.Context(profile=Profile(name="generico"), rates=rates,
                                                 now=NOW))  # fmt: skip
    return site.render(ranked, generated_at=NOW, fx_day=rates.day)


def test_only_publishable_sources(rates) -> None:
    items = [
        make_item("d", source="devfolio", name="Devfolio Jam"),
        make_item("m", source="mlh", name="MLH Event"),
        make_item("z", source="zindi", kind="ml_competition", name="Zindi Challenge"),
        make_item("t", source="topcoder", name="Topcoder Thing"),
        make_item("n", source="fonte-nova", name="Fonte Nova"),
    ]
    html = render(items, rates)
    assert "Devfolio Jam" in html
    for hidden in ("MLH Event", "Zindi Challenge", "Topcoder Thing", "Fonte Nova"):
        assert hidden not in html


def test_attribution_on_rows_that_need_it(rates) -> None:
    html = render([make_item("h", source="hackathonmaxxing", name="Lisbon Hack")], rates)
    assert 'href="https://www.hackathonmaxxing.com/"' in html
    assert "via hackathonmaxxing.com" in html


def test_devevents_is_published_with_credit(rates) -> None:
    # D59: sem termos, o FAQ convida a seguir o RSS; entra com crédito e link.
    html = render([make_item("dv", source="devevents", name="Global AI Hack")], rates)
    assert "Global AI Hack" in html
    assert 'href="https://dev.events/"' in html and "via dev.events" in html


def test_escapes_source_text(rates) -> None:
    html = render([make_item("x", name="<script>alert(1)</script>")], rates)
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_closed_and_past_are_not_listed(rates) -> None:
    items = [
        make_item("past", name="Passado", ends_at="2026-12-01T00:00:00Z"),
        make_item("closed", name="Fechado", registration_deadline="2026-12-01T00:00:00Z"),
    ]
    html = render(items, rates)
    assert "Passado" not in html and "Fechado" not in html


def test_mlh_zindi_topcoder_never_publishable() -> None:
    for source in ("mlh", "zindi", "topcoder", "watch", "devpost", "eventbrite", "meetup",
                   "hackquest", "kaggle"):  # fmt: skip
        assert source not in site.PUBLISHABLE
