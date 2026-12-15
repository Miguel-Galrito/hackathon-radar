"""Servidor MCP local (D73): só leitura, o mesmo ranking do `radar-py rank`, e as ferramentas."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from radar import cli, db, mcp_server, rank
from radar.mcp_server import Radar, event_id
from tests.conftest import NOW, make_item


def ts(delta: timedelta = timedelta()) -> str:
    return (NOW + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


ITEMS = [
    # aberto, com prémio e inscritos: o 1.º
    make_item(
        "a",
        name="Alpha AI Hackathon",
        organizers=("Meta",),
        prize_total=10000,
        prize_currency="USD",
        prize_cash_count=3,
        participants=200,
    ),
    # a fechar (inscrições até 12 dez): o 2.º
    make_item(
        "b",
        source="unstop",
        name="Beta Data Challenge",
        prize_total=50000,
        prize_currency="INR",
        prize_cash_count=2,
        participants=80,
        registration_deadline="2026-12-12T18:00:00Z",
    ),
    # presencial em Lisboa, sem prémio: no ranking com score 0
    make_item(
        "e",
        source="luma",
        name="Lisbon AI Night",
        format="in_person",
        location="Lisboa",
        starts_at="2027-01-20T18:00:00Z",
        ends_at="2027-01-20T23:00:00Z",
    ),
    # presencial longe: não elegível
    make_item(
        "c",
        name="Pune Hack",
        format="in_person",
        location="Pune, India",
        country_code="IN",
        starts_at="2027-01-10T04:00:00Z",
        ends_at="2027-01-11T04:00:00Z",
    ),
    # já passou
    make_item("d", name="Old Hack", ends_at="2026-12-01T10:00:00Z"),
    # nome parecido noutra fonte e noutras datas: ambíguo por nome, não por id
    make_item(
        "a2",
        source="hackster",
        name="Alpha AI Hackathon II",
        starts_at="2027-02-01T00:00:00Z",
        ends_at="2027-03-01T23:00:00Z",
    ),
]


@pytest.fixture
def path(seeded) -> Path:
    # O run ok começou antes do last_seen_at dos itens (10:00): senão ficavam "closed".
    p = seeded(ITEMS)
    raw = sqlite3.connect(p)
    raw.execute(
        "INSERT INTO runs (run_id, source, started_at, finished_at, status, items_seen) "
        "VALUES ('r1', 'devfolio', ?, ?, 'ok', 5)",
        (ts(-timedelta(hours=3)), ts(-timedelta(hours=2, minutes=59))),
    )
    raw.execute(
        "INSERT INTO decisions (source, source_id, decision, notes, origin, read_at) "
        "VALUES ('devfolio', 'a', 'Talvez', 'ver equipa', 'sheet', ?)",
        (ts(),),
    )
    raw.execute(
        "INSERT INTO raw_snapshots VALUES ('devfolio', 'a', 'h-a', 'u', ?, 't', 'r1')",
        (json.dumps({"description": "<p>Regras &amp; prémios:   equipas até 4.</p>"}),),
    )
    raw.commit()
    raw.close()
    return p


@pytest.fixture
def radar(path, personal, rates) -> Radar:
    return Radar(path, personal, rates=rates, concurrency=None, clock=lambda: NOW)


def digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ids(out: dict) -> list[str]:
    return [e["id"] for e in out["events"]]


# ── só leitura ──────────────────────────────────────────────────────────────


def test_connect_readonly_refuses_everything_but_reads(path) -> None:
    conn = db.connect_readonly(path)
    assert conn.execute("SELECT count(*) FROM hackathons").fetchone()[0] == len(ITEMS)
    for stmt in (
        "INSERT INTO predictions (source, source_id, model, status, details, details_hash, "
        "computed_at, changed_at) VALUES ('devfolio', 'a', 'm', 'open', '{}', 'h', 't', 't')",
        "DELETE FROM hackathons",
        "UPDATE decisions SET decision = 'x'",
        "CREATE TABLE x (a)",
        "PRAGMA query_only = OFF",
        "ATTACH DATABASE ':memory:' AS other",
    ):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(stmt)


def test_connect_readonly_missing_file(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        db.connect_readonly(tmp_path / "nada.db")


def test_every_tool_leaves_the_file_untouched(path, radar) -> None:
    before = digest(path)
    radar.top()
    radar.top(status="all")
    radar.event("devfolio:a", with_text=True)
    radar.explain("Alpha AI Hackathon")
    radar.search("ai")
    radar.deadlines(30)
    radar.compare(["devfolio:a", "unstop:b"])
    radar.stats()
    radar.health()
    radar.sql("SELECT * FROM hackathons")
    assert digest(path) == before


# ── o mesmo ranking do `radar-py rank` ──────────────────────────────────────


def test_top_is_the_same_ranking_as_rank_command(path, personal) -> None:
    # Câmbio e modelo de concorrência do repo, como no `radar-py rank`.
    radar = Radar(path, personal, clock=lambda: NOW)
    got = ids(radar.top(n=50))
    cli._rank(db.connect(path), personal, NOW)  # escreve predictions, como o comando
    model = radar.snapshot().ctx.model
    rows = sqlite3.connect(path).execute(
        "SELECT source || ':' || source_id FROM predictions "
        "WHERE model = ? AND rank IS NOT NULL ORDER BY rank",
        (model,),
    )
    assert got == [r[0] for r in rows]
    assert model.startswith("rank-v3/")


def test_top_orders_like_rank_items(path, radar, personal, rates) -> None:
    conn = db.connect_readonly(path)
    ctx = cli.ranking_context(conn, personal, NOW, rates=rates, concurrency=None)
    ranked = rank.rank_items(db.load_items(conn), ctx)
    expected = [f"{r.item.source}:{r.item.source_id}" for r in sorted(
        (r for r in ranked if r.rank), key=lambda r: r.rank)]  # fmt: skip
    assert ids(radar.top()) == expected == ["devfolio:a", "unstop:b", "luma:e", "hackster:a2"]


# ── envelope e frescura ─────────────────────────────────────────────────────


def test_envelope_fresh(radar) -> None:
    out = radar.top()
    assert out["computed_at"] == ts()
    assert out["model"] == "rank-v2/pessoal"  # concurrency=None nos testes
    assert out["last_ingest"] == ts(-timedelta(hours=3))
    assert "warning" not in out


def test_envelope_warns_when_ingest_is_old(path, personal, rates) -> None:
    later = NOW + timedelta(hours=30)
    radar = Radar(path, personal, rates=rates, concurrency=None, clock=lambda: later)
    for out in (radar.top(), radar.health(), radar.sql("SELECT 1")):
        assert "33 h" in out["warning"]


def test_envelope_warns_without_runs(seeded, personal, rates) -> None:
    p = seeded([make_item("x")])
    radar = Radar(p, personal, rates=rates, concurrency=None, clock=lambda: NOW)
    assert "nenhum run ok" in radar.top()["warning"]


def test_snapshot_is_cached_until_the_file_changes(path, radar) -> None:
    s1 = radar.snapshot()
    assert radar.snapshot() is s1
    raw = sqlite3.connect(path)
    raw.execute("UPDATE hackathons SET name = 'Alpha renamed' WHERE source_id = 'a'")
    raw.commit()
    raw.close()
    st = path.stat()  # o relógio do disco pode não ter avançado: força a mudança
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    s2 = radar.snapshot()
    assert s2 is not s1
    assert s2.by_id["devfolio:a"].item.name == "Alpha renamed"


# ── ferramentas ─────────────────────────────────────────────────────────────


def test_top_filters(radar) -> None:
    assert ids(radar.top(status="closing")) == ["unstop:b"]
    assert ids(radar.top(format="in_person")) == ["luma:e"]
    assert ids(radar.top(max_days=7)) == ["unstop:b"]
    assert ids(radar.top(source="devfolio")) == ["devfolio:a"]
    assert ids(radar.top(min_prize_eur=1000)) == ["devfolio:a"]
    assert ids(radar.top(status="ineligible")) == ["devfolio:c"]
    assert ids(radar.top(n=1)) == ["devfolio:a"]
    assert radar.top(n=1)["total"] == 4
    with pytest.raises(ValueError, match="estado"):
        radar.top(status="aberto")
    with pytest.raises(ValueError, match="formato"):
        radar.top(format="online")


def test_brief_has_facts_and_drops_empty_keys(radar) -> None:
    a = radar.top()["events"][0]
    assert a["prize"] == {"amount": 10000, "currency": "USD", "eur": 9219.99}
    assert a["decision"] == "Talvez" and a["url"].startswith("https://")
    e = next(x for x in radar.top()["events"] if x["id"] == "luma:e")
    assert "prize" not in e and e["score"] == 0


def test_resolve(radar) -> None:
    assert radar.resolve("devfolio:a").item.source_id == "a"
    assert radar.resolve("alpha ai hackathon").item.source_id == "a"  # nome exato vence
    assert radar.resolve("Beta").item.source_id == "b"
    with pytest.raises(LookupError, match="2 eventos"):
        radar.resolve("Alpha AI")
    with pytest.raises(LookupError, match="nenhum"):
        radar.resolve("zzz")


def test_event_details(radar) -> None:
    ev = radar.event("devfolio:a", with_text=True)["event"]
    assert ev["organizers"] == ["Meta"]
    assert ev["why"]["cv_weight"] == 5 and ev["why"]["cv_factor"] == 2.0
    assert ev["decisions"] == [
        {"decision": "Talvez", "notes": "ver equipa", "origin": "sheet", "read_at": ts()}
    ]
    assert ev["text"] == "Regras & prémios: equipas até 4."
    assert "text" not in radar.event("devfolio:a")["event"]


def test_explain_open_event(radar) -> None:
    out = radar.explain("devfolio:a")
    r = radar.resolve("devfolio:a")
    assert out["rank"] == 1 and out["score"] == r.score
    assert out["formula"].endswith(f"= {r.score:.6f}")
    assert "9 220 € ÷ 200 inscritos" in out["formula"]
    assert [s["factor"] for s in out["steps"]] == [
        "prize_eur", "competitors", "hours", "cv_factor", "deadline_factor",
    ]  # fmt: skip
    assert [n["id"] for n in out["neighbours"]] == ["unstop:b"]


def test_explain_event_out_of_ranking(radar) -> None:
    out = radar.explain("Pune Hack")
    assert out["explanation"].startswith("Fora do ranking: estado ineligible")
    assert "formula" not in out


def test_search_deadlines_compare_stats(radar) -> None:
    assert ids(radar.search("meta")) == ["devfolio:a"]  # organizador
    assert ids(radar.search("lisboa")) == ["luma:e"]  # local
    assert ids(radar.deadlines(7)) == ["unstop:b"]
    out = radar.compare(["devfolio:a", "Beta"])
    assert [e["id"] for e in out["events"]] == ["devfolio:a", "unstop:b"]
    assert "why" in out["events"][0]
    with pytest.raises(ValueError):
        radar.compare([])
    with pytest.raises(ValueError, match="no máximo"):
        radar.compare(["devfolio:a"] * 7)
    st = radar.stats()
    assert st["items"] == len(ITEMS)
    assert st["by_status"]["open"] == 3 and st["by_status"]["closing"] == 1
    assert st["ineligible_by_kind"] == {"distance": 1}
    assert st["with_decision"] == 1


def test_health(radar) -> None:
    out = radar.health()
    [s] = out["sources"]
    assert s["source"] == "devfolio" and s["state"] == "ok" and s["items_seen"] == 5


def test_sql(radar) -> None:
    out = radar.sql("-- comentário\nSELECT source_id FROM hackathons ORDER BY source_id", limit=2)
    assert out["columns"] == ["source_id"]
    assert out["rows"] == [["a"], ["a2"]] and out["truncated"] is True
    long = radar.sql("SELECT body FROM raw_snapshots")["rows"][0][0]
    assert "Regras" in long
    with pytest.raises(ValueError, match="SELECT ou WITH"):
        radar.sql("DELETE FROM hackathons")
    with pytest.raises(ValueError, match="só para leitura"):
        radar.sql("WITH x AS (SELECT 1) DELETE FROM hackathons")
    with pytest.raises(sqlite3.ProgrammingError):
        radar.sql("SELECT 1; DELETE FROM hackathons")


def test_sql_cuts_long_cells() -> None:
    assert mcp_server._cell(b"abc") == "<blob de 3 bytes>"
    cut = mcp_server._cell("x" * 2500)
    assert cut.startswith("x" * 2000) and cut.endswith("[+500 caracteres]")


def test_profile_summary(radar) -> None:
    p = radar.profile_summary()
    assert p["places"] == ["Lisboa", "Carcavelos"]
    assert p["unavailable"] == [{"day": "2026-12-14", "motivo": "exame"}]
    assert next(iter(p["cv_weights"])) == "Meta"


# ── o comando e o servidor ──────────────────────────────────────────────────


def test_cli_mcp_without_sdk(path, monkeypatch, capsys) -> None:
    def missing(_radar):
        raise ModuleNotFoundError("No module named 'mcp'", name="mcp")

    monkeypatch.setattr(mcp_server, "build_server", missing)
    assert (
        cli.main(["mcp", "--db", str(path), "--perfil", str(cli.REPO / "perfil.example.yaml")]) == 2
    )
    assert "uv sync --group mcp" in capsys.readouterr().err


def test_cli_mcp_missing_db(tmp_path, capsys) -> None:
    assert cli.main(["mcp", "--db", str(tmp_path / "nada.db")]) == 2
    assert "não existe" in capsys.readouterr().err


def test_server_tools_and_resources(radar) -> None:
    pytest.importorskip("mcp")
    server = mcp_server.build_server(radar)
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {
        "top", "event", "explain", "search", "deadlines", "compare", "stats", "health", "sql",
    }  # fmt: skip
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    res = asyncio.run(server.call_tool("top", {"n": 2}))
    assert not res.is_error
    assert [e["id"] for e in json.loads(res.content[0].text)["events"]] == [
        "devfolio:a", "unstop:b",
    ]  # fmt: skip
    from mcp.server.mcpserver.exceptions import ToolError

    with pytest.raises(ToolError, match="SELECT ou WITH"):  # a mensagem chega ao modelo
        asyncio.run(server.call_tool("sql", {"query": "DROP TABLE hackathons"}))
    with pytest.raises(ToolError, match="2 eventos"):
        asyncio.run(server.call_tool("explain", {"query": "Alpha AI"}))
    uris = {str(r.uri) for r in asyncio.run(server.list_resources())}
    assert uris == {"radar://blueprint", "radar://formula", "radar://perfil"}
    [formula] = asyncio.run(server.read_resource("radar://formula"))
    assert "submissões previstas" in formula.content


def test_resolve_prefers_the_kept_item_over_its_duplicate(seeded, personal, rates) -> None:
    same = dict(name="Gamma Hack", starts_at="2027-01-05T09:00:00Z", ends_at="2027-01-06T18:00:00Z")
    p = seeded([make_item("g", **same), make_item("g2", source="unstop", **same)])
    radar = Radar(p, personal, rates=rates, concurrency=None, clock=lambda: NOW)
    statuses = {e["id"]: e["status"] for e in radar.top(status="all")["events"]}
    assert sorted(statuses.values()) == ["duplicate", "open"]
    kept = next(i for i, s in statuses.items() if s == "open")
    assert event_id(radar.resolve("gamma hack")) == kept
