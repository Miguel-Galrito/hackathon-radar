"""Página de saúde (D64): alertas por fonte, execuções, LLM e nada das fontes."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

from radar import db
from radar.cli import main
from radar.publish import health, site
from tests.conftest import NOW, insert_items, make_item


def ts(delta: timedelta = timedelta()) -> str:
    return (NOW + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def add_run(
    path: Path,
    source: str,
    *,
    ago: timedelta = timedelta(minutes=30),
    status: str = "ok",
    seen: int = 10,
    new: int = 0,
    changed: int = 0,
    errors: int = 0,
    msg: str | None = None,
    run_id: str | None = None,
) -> None:
    started = NOW - ago
    finished = None if status == "running" else ts(-ago + timedelta(seconds=5))
    conn = sqlite3.connect(path)
    conn.execute(
        """INSERT INTO runs (run_id, source, started_at, finished_at, status, items_seen,
           items_new, items_changed, items_unchanged, errors, http_requests, http_retries,
           latency_p50_ms, latency_p95_ms, duration_ms, error_message)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (run_id or started.strftime("%Y%m%dT%H%M%SZ"), source, ts(-ago), finished, status,
         seen, new, changed, seen - new - changed, errors, 4, 1, 240, 410, 5000, msg),
    )  # fmt: skip
    conn.commit()
    conn.close()


def add_extraction(path: Path, n: int, *, ago: timedelta, latency: int, http_429: int = 0,
                   status: str = "ok", provider: str = "gemini") -> None:  # fmt: skip
    conn = sqlite3.connect(path)
    conn.execute(
        """INSERT INTO extractions (source, source_id, content_hash, provider, model,
           prompt_version, status, latency_ms, attempts, http_429, input_tokens,
           output_tokens, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("devfolio", f"e{n}", f"h{n}", provider, "m-1", "x4", status, latency,
         1 + http_429, http_429, 1000, 100, ts(-ago)),
    )  # fmt: skip
    conn.commit()
    conn.close()


def collect(path: Path) -> health.Health:
    return health.collect(db.connect(path), NOW)


def alerts(h: health.Health) -> dict[str, health.Alert]:
    return {a.source: a for a in h.alerts}


def test_healthy_sources_have_no_alerts(db_path: Path) -> None:
    add_run(db_path, "devfolio", seen=22, new=1, changed=2, run_id="R")
    add_run(db_path, "luma", seen=175, run_id="R")
    h = collect(db_path)
    assert [s.source for s in h.sources] == ["devfolio", "luma"]
    assert h.alerts == []
    dev = h.sources[0]
    assert (dev.state, dev.last.items_seen, dev.last.items_new, dev.last.items_changed) == (
        "ok", 22, 1, 2,
    )  # fmt: skip
    html = health.render(h)
    assert "Sem alertas" in html and "devfolio" in html


def test_failed_guard_zero_and_interrupted_are_alerts(db_path: Path) -> None:
    add_run(db_path, "unstop", status="error", seen=0, msg="HTTP 403 em https://unstop.com/api")
    add_run(db_path, "luma", status="guard_failed", seen=600, msg="600 itens, mais de 3×")
    add_run(db_path, "topcoder", seen=0)
    add_run(db_path, "mlh", status="running", seen=0, ago=timedelta(hours=3))
    add_run(db_path, "kaggle", status="running", seen=0, ago=timedelta(minutes=5))
    a = alerts(collect(db_path))
    assert a["unstop"].level == "alerta" and "falhou: HTTP 403" in a["unstop"].message
    assert "guarda" in a["luma"].message and "600 itens" in a["luma"].message
    assert a["topcoder"].message == "0 itens no último run"
    assert "ficou a meio" in a["mlh"].message
    assert "kaggle" not in a  # a correr há 5 min: ainda não é um problema


def test_silent_source_is_an_alert_relative_to_last_execution(db_path: Path) -> None:
    add_run(db_path, "devfolio", ago=timedelta(days=3))
    add_run(db_path, "kaggle", ago=timedelta(minutes=10))
    add_run(db_path, "luma", ago=timedelta(hours=30))  # dentro das 36 h
    a = alerts(collect(db_path))
    assert set(a) == {"devfolio"}
    assert "sem runs há 3 dias" in a["devfolio"].message


def test_partial_failures_are_a_warning(db_path: Path) -> None:
    add_run(db_path, "watch", errors=1, msg="1 partes falharam: nasa: proibido pelo robots.txt")
    a = alerts(collect(db_path))
    assert a["watch"].level == "aviso"
    assert a["watch"].message.startswith("1 falha parcial: 1 partes falharam")


def test_failure_rate_and_old_sources(db_path: Path) -> None:
    for d in (1, 2, 3):
        add_run(db_path, "luma", ago=timedelta(days=d), status="error" if d == 2 else "ok")
    add_run(db_path, "luma", ago=timedelta(minutes=30))
    add_run(db_path, "devpost", ago=timedelta(days=45))  # fonte retirada: sai da página
    h = collect(db_path)
    assert [s.source for s in h.sources] == ["luma"]
    assert (h.sources[0].failed_window, h.sources[0].runs_window) == (1, 4)
    assert h.total_runs == 5 and h.first_run == NOW - timedelta(days=45)


def test_executions_group_sources_newest_first(db_path: Path) -> None:
    add_run(db_path, "devfolio", ago=timedelta(days=1), seen=20, new=20, run_id="A")
    add_run(db_path, "luma", ago=timedelta(days=1), seen=5, new=5, run_id="A")
    add_run(db_path, "devfolio", ago=timedelta(hours=1), seen=20, run_id="B")
    add_run(db_path, "luma", ago=timedelta(hours=1), status="error", seen=0, run_id="B")
    h = collect(db_path)
    assert [e.run_id for e in h.executions] == ["B", "A"]
    b, a = h.executions
    assert (b.sources, b.failed, b.seen, b.new) == (2, 1, 20, 0)
    assert (a.sources, a.failed, a.seen, a.new) == (2, 0, 25, 25)
    assert h.total_executions == 2


def test_llm_usage_counts_429_and_percentiles_in_window(db_path: Path) -> None:
    insert_items(db_path, [make_item(f"e{i}") for i in range(12)])
    for i, lat in enumerate([100, 200, 300, 400, 5000]):
        add_extraction(db_path, i, ago=timedelta(hours=1), latency=lat, http_429=i % 2)
    add_extraction(db_path, 10, ago=timedelta(hours=2), latency=900, status="invalid")
    add_extraction(db_path, 11, ago=timedelta(days=10), latency=99_999)  # fora dos 7 dias
    (u,) = collect(db_path).llm
    assert (u.calls, u.ok, u.invalid, u.http_429, u.attempts) == (6, 5, 1, 2, 8)
    assert (u.p50_ms, u.p95_ms) == (300, 5000)
    assert (u.input_tokens, u.output_tokens) == (6000, 600)


def test_no_llm_calls_says_so(db_path: Path) -> None:
    add_run(db_path, "devfolio")
    assert "Sem chamadas à LLM nos últimos 7 dias" in health.render(collect(db_path))


def test_percentile_matches_go_nearest_rank() -> None:
    assert health.percentile([], 95) is None
    assert health.percentile([7], 50) == 7
    assert health.percentile(list(range(1, 21)), 95) == 19
    assert health.percentile([1, 2, 3, 4], 50) == 2


def test_messages_are_cleaned_and_escaped(db_path: Path) -> None:
    long_tail = "x" * 500
    add_run(
        db_path,
        "luma",
        status="error",
        msg=f"HTTP 500 em https://api.example.org/v1/list?key=SEGREDO&p=2 <b>{long_tail}",
    )
    h = collect(db_path)
    msg = h.alerts[0].message
    assert "SEGREDO" not in msg and "https://api.example.org/v1/list?…" in msg
    assert len(msg) <= len("falhou: ") + health.MESSAGE_MAX
    html = health.render(h)
    assert "SEGREDO" not in html and "<b>" not in html and "&lt;b&gt;" in html


def test_page_has_no_source_content(db_path: Path) -> None:
    # Só dados do pipeline: nem nomes de eventos, nem URLs, nem descrições.
    insert_items(
        db_path,
        [
            make_item(
                "k1",
                source="kaggle",
                name="Competição Secreta",
                url="https://www.kaggle.com/competitions/secreta",
            )
        ],
    )
    add_run(db_path, "kaggle", seen=1, new=1)
    html = health.render(collect(db_path))
    assert "kaggle" in html
    assert "Competição Secreta" not in html and "competitions/secreta" not in html


def test_alert_lines_for_github_are_escaped(db_path: Path) -> None:
    add_run(db_path, "luma", status="error", msg="linha 1\n::set-output name=x::y 100%")
    h = collect(db_path)
    (plain,) = health.alert_lines(h)
    assert plain.startswith("alerta: luma: falhou: linha 1 ::set-output")
    (gh,) = health.alert_lines(h, github=True)
    assert gh.startswith("::error title=saúde%3A luma::") and "\n" not in gh
    assert gh.endswith("100%25")


def test_empty_base(db_path: Path) -> None:
    h = collect(db_path)
    assert h.sources == [] and h.executions == [] and h.last_execution is None
    assert "Ainda não há runs na base" in health.render(h)


def test_cli_health_writes_page(db_path: Path, tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    add_run(db_path, "topcoder", seen=0)
    out = tmp_path / "site"
    assert main(["health", "--db", str(db_path), "--out", str(out)]) == 0
    assert (out / "saude.html").exists()
    printed = capsys.readouterr().out
    assert "1 alertas" in printed and "alerta: topcoder: 0 itens" in printed


def test_health_json_has_only_pipeline_data(db_path: Path) -> None:
    # D72: o site lê o health.json; tal como a saude.html, só estados, contagens e latências.
    insert_items(db_path, [make_item("x", name="Nome Secreto do Evento")])
    add_run(db_path, "devfolio", status="error", msg="HTTP 403 em https://api.x/y?key=abc")
    add_run(db_path, "kaggle", seen=11)
    data = site.export_health(collect(db_path))
    text = site.dumps(data)
    assert "Nome Secreto" not in text and "key=abc" not in text
    by_source = {s["source"]: s for s in data["sources"]}
    assert by_source["devfolio"]["state"] == "error" and by_source["devfolio"]["publishable"]
    assert by_source["kaggle"]["seen"] == 11 and not by_source["kaggle"]["publishable"]
    assert data["alerts"][0] == {
        "level": "alert",
        "source": "devfolio",
        "message": "falhou: HTTP 403 em https://api.x/y?…",
    }
