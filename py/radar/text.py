"""Normalização de texto e datas partilhada pelo ranking, pela Sheet e pela página."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

LISBON = ZoneInfo("Europe/Lisbon")

MONTHS_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def fold(s: str | None) -> str:
    """Minúsculas, sem acentos e com espaços simples: 'Paço de Arcos' → 'paco de arcos'."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def name_key(s: str) -> str:
    """Nome para comparar: sem acentos, pontuação nem espaços repetidos."""
    return re.sub(r"[^a-z0-9]+", " ", fold(s)).strip()


def url_key(u: str) -> str:
    """URL para comparar: sem esquema, www., query, fragmento e barra final."""
    if not u:
        return ""
    p = urlsplit(u.strip())
    host = p.netloc.lower().removeprefix("www.")
    return f"{host}{p.path.rstrip('/')}".lower()


def parse_when(s: str | None, *, end: bool = False) -> datetime | None:
    """Lê 'AAAA-MM-DD' ou RFC 3339 e devolve um datetime com fuso.

    Um dia sem hora é um dia de Lisboa: o início do dia, ou o fim (23:59:59)
    quando `end` é verdadeiro (prazos e fins de evento).
    """
    if not s:
        return None
    s = s.strip()
    if len(s) == 10:
        d = date.fromisoformat(s)
        t = time(23, 59, 59) if end else time(0, 0)
        return datetime.combine(d, t, tzinfo=LISBON)
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def local_day(dt: datetime) -> date:
    return dt.astimezone(LISBON).date()


def fmt_day(d: date, *, year: bool = True) -> str:
    """8 dez 2026 (ou 8 dez, sem o ano)."""
    s = f"{d.day} {MONTHS_PT[d.month - 1]}"
    return f"{s} {d.year}" if year else s


def fmt_span(a: date, b: date | None) -> str:
    """16–18 abr 2027, 30 dez 2026 – 2 jan 2027, ou um só dia."""
    if b is None or b == a:
        return fmt_day(a)
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}–{fmt_day(b)}"
    if a.year == b.year:
        return f"{fmt_day(a, year=False)} – {fmt_day(b)}"
    return f"{fmt_day(a)} – {fmt_day(b)}"


def days_between(a: date, b: date) -> int:
    return (b - a).days


def daterange(a: date, b: date) -> list[date]:
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]
