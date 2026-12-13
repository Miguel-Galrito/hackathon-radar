import pytest

from radar import fx


def test_usd_stablecoins_count_as_usd() -> None:
    r = fx.Rates(day="2026-12-08", per_eur={"USD": 1.0846})
    for code in ("USDC", "usdt", " USDG ", "DAI"):
        assert r.to_eur(1084.6, code) == pytest.approx(1000.0)
    assert r.to_eur(1, "ETH") is None
    assert r.to_eur(5, "EUR") == 5.0
