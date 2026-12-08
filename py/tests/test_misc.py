from datetime import date

import pytest

from radar import fx, profile, text
from radar.evals import parity
from radar.rank import Ranked
from tests.conftest import make_item

ECB = """<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"
 xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
<Cube><Cube time="2026-12-08"><Cube currency="USD" rate="1.0846"/>
<Cube currency="INR" rate="100.369"/></Cube></Cube></gesmes:Envelope>"""


def test_parse_ecb_and_convert() -> None:
    r = fx.parse_ecb(ECB)
    assert r.day == "2026-12-08"
    assert r.to_eur(1084.6, "USD") == pytest.approx(1000)
    assert r.to_eur(50, "EUR") == 50
    assert r.to_eur(1, "XYZ") is None and r.to_eur(1, None) is None


def test_committed_rates_file_loads() -> None:
    r = fx.load()
    assert r.day and r.per_eur["USD"] > 0 and "INR" in r.per_eur


@pytest.mark.parametrize(
    ("a", "b", "want"),
    [
        (date(2027, 4, 16), date(2027, 4, 18), "16–18 abr 2027"),
        (date(2026, 12, 30), date(2027, 1, 2), "30 dez 2026 – 2 jan 2027"),
        (date(2027, 1, 30), date(2027, 2, 1), "30 jan – 1 fev 2027"),
        (date(2026, 12, 14), None, "14 dez 2026"),
    ],
)
def test_fmt_span(a, b, want) -> None:
    assert text.fmt_span(a, b) == want


def test_parse_when_date_only_is_lisbon_day() -> None:
    end = text.parse_when("2027-04-18", end=True)
    assert end is not None and end.tzinfo is not None
    assert (end.hour, end.minute) == (23, 59)
    assert text.parse_when(None) is None


def test_keys() -> None:
    assert text.url_key("HTTPS://www.Luma.com/abc/?x=1") == "luma.com/abc"
    assert text.name_key("TecStorm’27") == "tecstorm 27"
    assert text.fold("Paço de Arcos") == "paco de arcos"


def test_profile_example_loads() -> None:
    from radar.cli import REPO

    p = profile.load(REPO / "perfil.example.yaml", "generico")
    assert p.places == ("Lisboa",) and p.cv_weights == {} and p.ml_partner is None


def test_profile_parsing(tmp_path) -> None:
    f = tmp_path / "p.yaml"
    f.write_text(
        """
formatos_aceites: [remoto, presencial]
locais_presenciais: [Lisboa]
indisponivel: [{data: 2026-12-14, motivo: exame}]
equipa: [{nome: Rita, perfil: bom a treinar modelos}]
ranking:
  peso_cv_organizadores:
    5: [Google]
    1: [eventos pequenos ou organizadores desconhecidos]
""",
        encoding="utf-8",
    )
    p = profile.load(f, "pessoal")
    assert p.formats == frozenset({"remote", "in_person"})
    assert p.unavailable[0].day == date(2026, 12, 14)
    assert p.cv_weights == {"Google": 5}
    assert p.ml_partner == "Rita"


def test_parity() -> None:
    manual = [
        ["Rank", "Hackathon"] + [""] * 17 + ["Estado"],
        ["1", "TecStorm'27"] + [""] * 16 + ["https://tecstorm.pt/", "x"],
        ["2", "Codegeist 2026"] + [""] * 16 + ["https://codegeist2026.devpost.com/", "x"],
        ["3", "Twilio Voice AI Hackathon"] + [""] * 16 + ["https://twilio.devpost.com/", "x"],
    ]
    ranked = [
        Ranked(item=make_item("t", source="tecnico", name="Maratona Tecnológica TecStorm’27"),
               status="ineligible"),
        Ranked(item=make_item("h", source="unstop", name="Hackathon"), status="open"),
    ]  # fmt: skip
    p = parity.compare(manual, ranked)
    assert p.manual_total == 3
    assert p.matched == [("TecStorm'27", "tecnico")]
    assert p.missing_by_host() == {"devpost.com": 2}
    assert p.radar_only_open == 1


def test_load_dotenv(tmp_path, monkeypatch) -> None:
    from radar.cli import load_dotenv

    f = tmp_path / ".env"
    f.write_text(
        "# x\nRADAR_SHEET_ID=abc\nRADAR_DB=\nRADAR_PERFIL=nao-sobrepoe\n", encoding="utf-8"
    )
    monkeypatch.delenv("RADAR_SHEET_ID", raising=False)
    monkeypatch.delenv("RADAR_DB", raising=False)
    monkeypatch.setenv("RADAR_PERFIL", "do-ambiente")
    load_dotenv(f)
    import os

    assert os.environ["RADAR_SHEET_ID"] == "abc"
    assert "RADAR_DB" not in os.environ
    assert os.environ["RADAR_PERFIL"] == "do-ambiente"
