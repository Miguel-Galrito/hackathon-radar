import re
import sqlite3
from pathlib import Path

import pytest

from radar import db
from tests.conftest import make_item

RADAR = Path(__file__).resolve().parents[1] / "radar"


def test_python_cannot_write_go_tables(seeded) -> None:
    conn = db.connect(seeded([make_item("a")]))
    for sql in (
        "UPDATE hackathons SET name = 'x'",
        "DELETE FROM hackathons",
        "INSERT INTO runs (run_id, source, started_at) VALUES ('r', 's', 't')",
        "DELETE FROM raw_snapshots",
    ):
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            conn.execute(sql)


def test_python_cannot_change_schema(db_path) -> None:
    conn = db.connect(db_path)
    for sql in ("CREATE TABLE x (a)", "DROP TABLE predictions", "ALTER TABLE decisions ADD b"):
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            conn.execute(sql)


def test_python_writes_its_tables(seeded) -> None:
    conn = db.connect(seeded([make_item("a")]))
    with conn:
        conn.execute(
            "INSERT INTO decisions (source, source_id, decision, read_at) "
            "VALUES ('devfolio', 'a', 'Vou', 't')"
        )
    assert conn.execute("SELECT count(*) FROM decisions").fetchone()[0] == 1


def test_foreign_key_to_hackathons(db_path) -> None:
    conn = db.connect(db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO decisions (source, source_id, read_at) VALUES ('x', 'nao-existe', 't')"
        )


def test_connect_requires_python_tables(tmp_path) -> None:
    p = tmp_path / "old.db"
    sqlite3.connect(p).executescript("CREATE TABLE hackathons (id INTEGER);")
    with pytest.raises(db.SchemaError, match="radar migrate"):
        db.connect(p)


def test_connect_missing_file(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        db.connect(tmp_path / "nada.db")


def test_load_items_round_trip(seeded) -> None:
    it = make_item("a", organizers=("Meta",), themes=("IA", "Web"), prize_total=100)
    conn = db.connect(seeded([it, make_item("w", kind="watch")]))
    items = db.load_items(conn)
    assert items == [it]
    assert len(db.load_items(conn, include_watch=True)) == 2


def test_no_source_writes_to_go_tables() -> None:
    """Além do guarda em runtime: nenhum SQL do Python nomeia uma tabela do Go para escrita."""
    pat = re.compile(
        r"(INSERT\s+INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+(hackathons|runs|raw_snapshots)",
        re.I,
    )
    offenders = [p.name for p in RADAR.rglob("*.py") if pat.search(p.read_text(encoding="utf-8"))]
    assert offenders == []
