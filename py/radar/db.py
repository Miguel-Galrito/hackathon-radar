"""Acesso à base SQLite escrita pelo Go.

A fronteira entre o Go e o Python é o esquema. O Go escreve `raw_snapshots`,
`hackathons` e `runs`; o Python só escreve `extractions`, `predictions` e
`decisions`. Esta regra não depende de disciplina: a ligação aberta por
`connect` tem um *authorizer* do SQLite que recusa qualquer escrita fora das
tabelas do Python, e qualquer DDL (o esquema é do Go).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

PY_TABLES = frozenset({"extractions", "predictions", "decisions"})

_WRITE_ACTIONS = {
    sqlite3.SQLITE_INSERT,
    sqlite3.SQLITE_UPDATE,
    sqlite3.SQLITE_DELETE,
}
_DDL_ACTIONS = {
    sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_INDEX,
    sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER,
    sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_INDEX,
    sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER,
    sqlite3.SQLITE_ALTER_TABLE,
}


def _authorizer(action: int, arg1: str | None, *_: object) -> int:
    if action in _DDL_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action in _WRITE_ACTIONS and arg1 not in PY_TABLES:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


class SchemaError(RuntimeError):
    """A base não tem as migrações de que o Python precisa."""


def connect(path: str | Path) -> sqlite3.Connection:
    """Abre a base com chaves estrangeiras e o guarda de escrita.

    Falha se a base não existir ou se faltar a migração 0003: o Python nunca
    cria o esquema (corre `radar migrate` no Go).
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"base {p} não existe; corre primeiro o ingest em Go")
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = {"hackathons", "predictions", "decisions"} - tables
    if missing:
        conn.close()
        raise SchemaError(
            f"faltam as tabelas {sorted(missing)}; corre `go run ./go/cmd/radar migrate --db {p}`"
        )
    conn.set_authorizer(_authorizer)
    return conn


# Só leitura (o servidor MCP, D73): uma allowlist, não uma lista de proibições. Fica de
# fora tudo o que não é ler: escritas, DDL, PRAGMA, ATTACH, transações.
_READ_ACTIONS = frozenset(
    {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
)


def _readonly_authorizer(action: int, *_: object) -> int:
    return sqlite3.SQLITE_OK if action in _READ_ACTIONS else sqlite3.SQLITE_DENY


def connect_readonly(path: str | Path) -> sqlite3.Connection:
    """Abre a base só para leitura, com duas barreiras independentes.

    1. O SQLite abre o ficheiro em `mode=ro`: nenhuma escrita chega ao disco.
    2. Um *authorizer* só deixa passar SELECT e leituras; o resto falha logo na
       preparação da instrução (também PRAGMA e ATTACH).
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"base {p} não existe; corre primeiro o ingest em Go")
    conn = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA query_only = ON")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = {"hackathons", "predictions", "decisions"} - tables
    if missing:
        conn.close()
        raise SchemaError(
            f"faltam as tabelas {sorted(missing)}; corre `go run ./go/cmd/radar migrate --db {p}`"
        )
    conn.set_authorizer(_readonly_authorizer)
    return conn


@dataclass(frozen=True)
class Item:
    """Uma linha de `hackathons` (o significado de cada campo está no BLUEPRINT)."""

    source: str
    source_id: str
    kind: str
    name: str
    url: str
    organizers: tuple[str, ...]
    format: str | None
    location: str | None
    country_code: str | None
    starts_at: str | None
    ends_at: str | None
    registration_deadline: str | None
    submission_deadline: str | None
    prize_total: int | None
    prize_currency: str | None
    prize_cash_count: int | None
    participants: int | None
    team_min: int | None
    team_max: int | None
    eligibility: str | None
    themes: tuple[str, ...]
    source_status: str | None
    first_seen_at: str
    last_seen_at: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.source, self.source_id)


_ITEM_COLUMNS = (
    "source, source_id, kind, name, url, organizers, format, location, country_code, "
    "starts_at, ends_at, registration_deadline, submission_deadline, prize_total, "
    "prize_currency, prize_cash_count, participants, team_min, team_max, eligibility, "
    "themes, source_status, first_seen_at, last_seen_at"
)


_TEXT_FIELDS = ("details", "description", "summary")


def load_texts(conn: sqlite3.Connection) -> dict[tuple[str, str], str]:
    """O texto livre do registo bruto atual de cada item (descrição, detalhes).

    Serve só para regras de elegibilidade; nunca é copiado para a Sheet nem
    para a página pública (regra 7 das fontes).
    """
    rows = conn.execute(
        """SELECT h.source, h.source_id, r.body FROM hackathons h
           JOIN raw_snapshots r ON r.source = h.source AND r.source_id = h.source_id
                               AND r.content_hash = h.content_hash"""
    )
    out = {}
    for r in rows:
        body = json.loads(r["body"])
        if isinstance(body, dict):
            parts = [str(body.get(k) or "") for k in _TEXT_FIELDS]
            out[(r["source"], r["source_id"])] = " ".join(p for p in parts if p)
    return out


def latest_ok_runs(conn: sqlite3.Connection) -> dict[str, str]:
    """{fonte: started_at do último run ok}. Um item com last_seen_at anterior
    já não apareceu nesse run (ex.: o Devfolio só lista inscrições abertas)."""
    rows = conn.execute("SELECT source, max(started_at) FROM runs WHERE status = 'ok' GROUP BY 1")
    return {r[0]: r[1] for r in rows}


def load_items(conn: sqlite3.Connection, *, include_watch: bool = False) -> list[Item]:
    """Lê os hackathons, ordenados por (source, source_id) para resultados estáveis."""
    where = "" if include_watch else "WHERE kind != 'watch'"
    rows = conn.execute(
        f"SELECT {_ITEM_COLUMNS} FROM hackathons {where} ORDER BY source, source_id"
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["organizers"] = tuple(json.loads(d["organizers"] or "[]"))
        d["themes"] = tuple(json.loads(d["themes"] or "[]"))
        out.append(Item(**d))
    return out
