"""Fixtures: uma base com o esquema real (as migrações do Go) e itens de teste."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from radar import fx
from radar.db import Item
from radar.profile import Exclusion, Profile, Unavailable

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def apply_migrations(path: Path) -> None:
    """Aplica os .sql de migrations/ como o Go faz (sem o guarda do Python)."""
    conn = sqlite3.connect(path)
    for f in sorted(MIGRATIONS.glob("*.sql")):
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.close()


_DEFAULTS = dict(
    kind="hackathon",
    organizers=(),
    format="remote",
    location=None,
    country_code=None,
    starts_at="2026-12-01T00:00:00Z",
    ends_at="2027-01-31T23:00:00Z",
    registration_deadline=None,
    submission_deadline=None,
    prize_total=None,
    prize_currency=None,
    prize_cash_count=None,
    participants=None,
    team_min=None,
    team_max=None,
    eligibility=None,
    themes=(),
    source_status=None,
    first_seen_at="2026-12-08T10:00:00Z",
    last_seen_at="2026-12-08T10:00:00Z",
)


def make_item(source_id: str, **kw) -> Item:
    d = dict(_DEFAULTS)
    d.update(kw)
    d.setdefault("source", "devfolio")
    d.setdefault("name", f"Evento {source_id}")
    d.setdefault("url", f"https://example.org/{source_id}")
    return Item(source_id=source_id, **d)


def insert_items(path: Path, items: list[Item]) -> None:
    conn = sqlite3.connect(path)
    for it in items:
        conn.execute(
            """INSERT INTO hackathons (source, source_id, kind, name, url, organizers, format,
               location, country_code, starts_at, ends_at, registration_deadline,
               submission_deadline, prize_total, prize_currency, prize_cash_count, participants,
               team_min, team_max, eligibility, themes, source_status, content_hash, norm_hash,
               first_seen_at, last_seen_at, changed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                it.source, it.source_id, it.kind, it.name, it.url, json.dumps(it.organizers),
                it.format, it.location, it.country_code, it.starts_at, it.ends_at,
                it.registration_deadline, it.submission_deadline, it.prize_total,
                it.prize_currency, it.prize_cash_count, it.participants, it.team_min,
                it.team_max, it.eligibility, json.dumps(it.themes), it.source_status,
                "h-" + it.source_id, "n-" + it.source_id, it.first_seen_at, it.last_seen_at,
                it.first_seen_at,
            ),
        )  # fmt: skip
    conn.commit()
    conn.close()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    p = tmp_path / "radar.db"
    apply_migrations(p)
    return p


@pytest.fixture
def seeded(db_path: Path) -> Callable[[list[Item]], Path]:
    def seed(items: list[Item]) -> Path:
        insert_items(db_path, items)
        return db_path

    return seed


@pytest.fixture
def rates() -> fx.Rates:
    return fx.Rates(day="2026-12-08", per_eur={"USD": 1.0846, "INR": 100.369})


@pytest.fixture
def personal() -> Profile:
    return Profile(
        name="pessoal",
        student_level="licenciatura",
        places=("Lisboa", "Carcavelos"),
        exclusions=(
            Exclusion(motivo="membro da organização", organizador="Clube Exemplo", evento="HackX"),
            Exclusion(motivo="só parceiros AWS", regra_elegibilidade="AWS Partner Network"),
        ),
        unavailable=(Unavailable(day=datetime(2026, 12, 14).date(), motivo="exame"),),
        cv_weights={"Meta": 5, "Nova SBE": 3},
        ml_partner="Rita",
    )
