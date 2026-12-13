"""Conversão de prémios para euros, com taxas de câmbio datadas (DECISOES D18).

As taxas são as de referência do BCE, guardadas em `fx_rates.json` com a data.
O ranking usa sempre o ficheiro, nunca a rede: assim o resultado de um run não
muda porque o câmbio mexeu, e a data da taxa fica registada em cada previsão.
`radar-py fx-update` volta a descarregar o ficheiro.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from urllib import robotparser

import httpx

RATES_PATH = Path(__file__).with_name("fx_rates.json")
ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
USER_AGENT = "hackathon-radar/0.1 (+https://github.com/Miguel-Galrito/hackathon-radar)"
# Stablecoins de dólar que contam como USD 1:1 (D62, decisão do Miguel; a mesma
# lista do Go em go/internal/extract/money.go). Os outros tokens ficam sem câmbio.
USD_STABLECOINS = frozenset({"USDC", "USDT", "USDG", "DAI", "PYUSD", "FDUSD"})


@dataclass(frozen=True)
class Rates:
    day: str  # AAAA-MM-DD da taxa do BCE
    per_eur: dict[str, float]  # 1 EUR = x moeda

    def to_eur(self, amount: float, currency: str | None) -> float | None:
        if currency is None:
            return None
        c = currency.strip().upper()
        if c in USD_STABLECOINS:
            c = "USD"
        if c == "EUR":
            return float(amount)
        rate = self.per_eur.get(c)
        if not rate:
            return None
        return amount / rate


def load(path: Path = RATES_PATH) -> Rates:
    d = json.loads(path.read_text(encoding="utf-8"))
    return Rates(day=d["date"], per_eur={k: float(v) for k, v in d["rates"].items()})


def parse_ecb(xml_text: str) -> Rates:
    root = ET.fromstring(xml_text)
    day = None
    rates: dict[str, float] = {}
    for el in root.iter():
        if el.tag.endswith("Cube"):
            if "time" in el.attrib:
                day = el.attrib["time"]
            if "currency" in el.attrib:
                rates[el.attrib["currency"]] = float(el.attrib["rate"])
    if not day or not rates:
        raise ValueError("resposta do BCE sem data ou sem taxas")
    return Rates(day=day, per_eur=rates)


def update(path: Path = RATES_PATH) -> Rates:
    """Descarrega as taxas do dia (1 pedido, com o robots.txt e o User-Agent do projeto)."""
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30) as client:
        robots = robotparser.RobotFileParser()
        r = client.get("https://www.ecb.europa.eu/robots.txt")
        robots.parse(r.text.splitlines() if r.status_code == 200 else [])
        if not robots.can_fetch(USER_AGENT, ECB_URL):
            raise PermissionError(f"o robots.txt do BCE não permite {ECB_URL}")
        resp = client.get(ECB_URL)
        resp.raise_for_status()
    rates = parse_ecb(resp.text)
    payload = {
        "date": rates.day,
        "source": ECB_URL,
        "base": "EUR",
        "rates": dict(sorted(rates.per_eur.items())),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return rates
