"""Fase 3: esquema, citações, cliente LLM (com um servidor falso), runner e cache."""

import json
from dataclasses import replace

import httpx
import pytest
from pydantic import ValidationError

from radar import db
from radar.enrich import llm, run, source_text
from radar.enrich.schema import Extraction, drop_unverified, verify_quotes
from tests.conftest import NOW, make_item

TEXT = (
    "Build an AI agent in 24 hours. Teams of 2-4 members. "
    "Open to students worldwide. Travel reimbursement available."
)
GOOD = {
    "is_hackathon": {"value": True, "kind": "hackathon", "quote": "Build an AI agent in 24 hours"},
    "eligibility": {
        "students_ok": True,
        "open_to_portugal": True,
        "quote": "Open to students worldwide",
    },
    "team": {"min": 2, "max": 4, "quote": "Teams of 2-4 members"},
    "trains_models": {"value": False, "quote": "Build an AI agent"},
    "travel": {"value": True, "quote": "Travel reimbursement available"},
    "hours": {"value": 24, "quote": "in 24 hours"},
}


def st(source_id: str = "a", text: str = TEXT, h: str = "h-a") -> source_text.SourceText:
    return source_text.SourceText("devfolio", source_id, h, "Evento", text)


# ── Texto e citações ────────────────────────────────────────────────────────


def test_clean_html_is_deterministic() -> None:
    raw = "<h2>Rules</h2><p>Teams&nbsp;of <b>2-4</b>.</p><ul><li>Open</li></ul>"
    assert source_text.clean(raw) == "Rules\n\nTeams of 2-4 .\n\nOpen"
    assert source_text.clean(raw) == source_text.clean(raw)


def test_quote_found_normalises_whitespace_case_and_quotes() -> None:
    text = "It’s  open to\nEVERYONE — worldwide."
    assert source_text.quote_found("it's open to everyone - worldwide", text)
    assert not source_text.quote_found("open to students", text)
    assert not source_text.quote_found("ab", text)


def test_schema_requires_quote_for_values() -> None:
    with pytest.raises(ValidationError, match="citação"):
        Extraction.model_validate({"team": {"max": 4}})
    with pytest.raises(ValidationError):
        Extraction.model_validate({"team": {"min": 5, "max": 2, "quote": "x"}})
    with pytest.raises(ValidationError):
        Extraction.model_validate({"unknown_field": {}})
    assert Extraction.model_validate({}).team.max is None


def test_drop_unverified_removes_fields_with_fake_quotes() -> None:
    data = dict(GOOD) | {"platform": {"required": "Forge", "quote": "Built on Atlassian Forge"}}
    ex = Extraction.model_validate(data)
    total, found, bad = verify_quotes(ex, TEXT)
    assert (total, found, bad) == (7, 6, ["platform"])
    clean = drop_unverified(ex, TEXT)
    assert clean.platform.required is None and clean.team.max == 4


def test_load_texts_from_raw(seeded) -> None:
    import sqlite3

    path = seeded([make_item("a")])
    raw = sqlite3.connect(path)
    raw.execute(
        "INSERT INTO raw_snapshots VALUES ('devfolio', 'a', 'h-a', 'u', ?, 't', 'r')",
        (json.dumps({"desc": "<p>" + "x " * 150 + "</p>", "name": "ignorado"}),),
    )
    raw.commit()
    raw.close()
    [t] = source_text.load(db.connect(path))
    assert t.key == ("devfolio", "a") and t.text.startswith("x x")


# ── Cliente LLM com um servidor falso ───────────────────────────────────────


def completion(content: str) -> dict:
    return {
        "id": "c",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }


def fake_llm(responses: list, monkeypatch, name: str = "fake") -> tuple[llm.LLM, list]:
    """LLM ligado a um servidor falso que devolve `responses` por ordem."""
    monkeypatch.setenv("FAKE_KEY", "x")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        r = responses[min(len(calls), len(responses)) - 1]
        if isinstance(r, httpx.Response):
            return r
        return httpx.Response(200, json=completion(r))

    prov = llm.Provider(name, "http://fake.test/v1", "m-1", "FAKE_KEY")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return llm.LLM(prov, http_client=client, sleep=lambda s: None), calls


def test_extract_ok(monkeypatch) -> None:
    model, calls = fake_llm([json.dumps(GOOD)], monkeypatch)
    res = model.extract(st())
    assert res.status == "ok" and res.output.team.max == 4
    assert (res.quotes_total, res.quotes_found, res.attempts) == (6, 6, 1)
    assert res.input_tokens == 100
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert calls[0]["temperature"] == 0


def test_extract_repairs_invalid_json_once(monkeypatch) -> None:
    model, calls = fake_llm(["isto não é JSON", "```json\n" + json.dumps(GOOD) + "\n```"],
                            monkeypatch)  # fmt: skip
    res = model.extract(st())
    assert res.status == "ok" and len(calls) == 2
    assert "não valida" in calls[1]["messages"][-1]["content"]


def test_extract_invalid_after_repair(monkeypatch) -> None:
    model, _ = fake_llm(['{"team": {"max": 4}}'], monkeypatch)
    res = model.extract(st())
    assert res.status == "invalid" and "citação" in res.error


def test_retry_on_429_with_retry_after(monkeypatch) -> None:
    slept = []
    model, calls = fake_llm(
        [httpx.Response(429, headers={"retry-after": "3"}, json={}), json.dumps(GOOD)],
        monkeypatch,
    )
    model.sleep = slept.append
    res = model.extract(st())
    assert res.status == "ok" and res.http_429 == 1 and res.attempts == 2
    assert slept == [3.0]


def test_long_retry_after_means_quota_exhausted(monkeypatch) -> None:
    model, _ = fake_llm([httpx.Response(429, headers={"retry-after": "3600"}, json={})],
                        monkeypatch)  # fmt: skip
    with pytest.raises(llm.QuotaExhausted):
        model.extract(st())


def test_server_errors_give_up_after_two_attempts(monkeypatch) -> None:
    model, calls = fake_llm([httpx.Response(503, json={})], monkeypatch)
    res = model.extract(st())
    assert res.status == "error" and len(calls) == 2


def test_503_waits_longer_and_slows_the_pace(monkeypatch) -> None:
    # Um 503 é sobrecarga: espera-se 15 s (não 2 s) e o ritmo abranda; um sucesso
    # devolve metade do abrandamento (D76).
    slept: list[float] = []
    model, calls = fake_llm([httpx.Response(503, json={}), json.dumps(GOOD)], monkeypatch)
    model.sleep = slept.append
    res = model.extract(st())
    assert res.status == "ok" and len(calls) == 2
    assert llm.BACKOFF_5XX_S[0] in slept
    assert model._slow == 1.0  # 1 → 2 com o 503, → 1 com o sucesso
    model2, _ = fake_llm([httpx.Response(503, json={})], monkeypatch)
    model2.extract(st())
    assert model2._slow == 4.0  # dois 503 seguidos


def test_client_error_is_not_retried(monkeypatch) -> None:
    model, calls = fake_llm([httpx.Response(400, json={"error": "bad"})], monkeypatch)
    assert model.extract(st()).status == "error" and len(calls) == 1


def test_missing_key(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(llm.MissingKey):
        llm.LLM(llm.PROVIDERS["groq"]).extract(st())


def test_model_override_from_env(monkeypatch) -> None:
    monkeypatch.setenv("RADAR_LLM_GEMINI_MODEL", "gemini-x")
    assert llm.PROVIDERS["gemini"].with_env_overrides().model == "gemini-x"


# ── Runner: cache por content_hash e failover ───────────────────────────────


def test_second_run_makes_zero_calls(seeded, monkeypatch) -> None:
    conn = db.connect(seeded([make_item("a"), make_item("b")]))
    model, calls = fake_llm([json.dumps(GOOD)], monkeypatch)
    texts = [st("a", h="h-a"), st("b", h="h-b")]
    first = run.run(conn, texts, [model], now=NOW)
    second = run.run(conn, texts, [model], now=NOW)
    assert (first.calls, first.ok) == (2, 2)
    assert (second.calls, second.skipped) == (0, 2)
    assert len(calls) == 2
    # o bruto mudou → uma chamada nova, só para esse item
    third = run.run(conn, [st("a", h="h-a2"), st("b", h="h-b")], [model], now=NOW)
    assert (third.calls, third.skipped) == (1, 1)


def test_errors_are_retried_next_run(seeded, monkeypatch) -> None:
    conn = db.connect(seeded([make_item("a")]))
    bad, _ = fake_llm([httpx.Response(503, json={})], monkeypatch, name="p1")
    stats = run.run(conn, [st("a", h="h-a")], [bad], now=NOW)
    assert (stats.calls, stats.error) == (1, 1)
    good, _ = fake_llm([json.dumps(GOOD)], monkeypatch, name="p1")
    assert run.run(conn, [st("a", h="h-a")], [good], now=NOW).ok == 1


def test_failover_to_next_provider(seeded, monkeypatch) -> None:
    conn = db.connect(seeded([make_item("a"), make_item("b")]))
    dead, _ = fake_llm([httpx.Response(429, headers={"retry-after": "999"}, json={})],
                       monkeypatch, name="p1")  # fmt: skip
    alive, calls = fake_llm([json.dumps(GOOD)], monkeypatch, name="p2")
    stats = run.run(conn, [st("a", h="h-a"), st("b", h="h-b")], [dead, alive], now=NOW)
    assert stats.ok == 2 and stats.by_provider["p2"] == 2 and stats.unavailable
    rows = conn.execute("SELECT DISTINCT provider FROM extractions").fetchall()
    assert [r[0] for r in rows] == ["p2"]


def test_load_current_prefers_adopted_and_current_hash(seeded, monkeypatch) -> None:
    conn = db.connect(seeded([make_item("a")]))  # content_hash atual = "h-a"
    m1, _ = fake_llm([json.dumps(GOOD)], monkeypatch, name="p1")
    run.run(conn, [st("a", h="h-a")], [m1], now=NOW)
    run.run(conn, [st("a", h="h-velho")], [m1], now=NOW)
    got = run.load_current(conn, [("p1", "m-1")])
    assert list(got) == [("devfolio", "a")]
    assert run.load_current(conn, [("outro", "m")]) == {}


def test_percentile_nearest_rank() -> None:
    assert run.percentile(list(range(1, 11)), 0.95) == 10
    assert run.percentile([5], 0.95) == 5
    assert run.percentile([], 0.95) is None


def test_no_keys_means_no_calls_and_no_errors(seeded, monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    conn = db.connect(seeded([make_item("a")]))
    stats = run.run(conn, [st("a", h="h-a")], [llm.LLM(llm.PROVIDERS["groq"])], now=NOW)
    assert (stats.calls, stats.error) == (0, 0) and stats.unavailable


def test_pacing_respects_rpm(monkeypatch) -> None:
    model, calls = fake_llm([json.dumps(GOOD)], monkeypatch)
    model.provider = llm.Provider("fake", "http://fake.test/v1", "m-1", "FAKE_KEY", rpm=30)
    now = [100.0]
    slept = []
    model.clock = lambda: now[0]

    def sleep(s: float) -> None:
        slept.append(s)
        now[0] += s

    model.sleep = sleep
    model.extract(st())
    now[0] += 0.5  # o 2.º pedido chega meio segundo depois
    model.extract(st())
    assert len(calls) == 2 and slept == [pytest.approx(1.5)]  # 60/30 = 2 s entre pedidos


def test_gemini_retry_delay_in_body(monkeypatch) -> None:
    body = {"error": {"details": [{"@type": "x.RetryInfo", "retryDelay": "7s"}]}}
    slept = []
    model, _ = fake_llm([httpx.Response(429, json=body), json.dumps(GOOD)], monkeypatch)
    model.sleep = slept.append
    assert model.extract(st()).status == "ok" and slept == [7.0]
    big = {"error": {"details": [{"retryDelay": "3600s"}]}}
    model, _ = fake_llm([httpx.Response(429, json=big)], monkeypatch)
    with pytest.raises(llm.QuotaExhausted):
        model.extract(st())


def test_rpm_override_from_env(monkeypatch) -> None:
    monkeypatch.setenv("RADAR_LLM_GEMINI_RPM", "4")
    assert llm.PROVIDERS["gemini"].with_env_overrides().rpm == 4


def test_quote_found_ignores_markdown_markers() -> None:
    text = (
        "**MINEFESTO 2027** is a 36-hour, student-led hackathon.\n- **36 Hours of Building** - go"
    )
    assert source_text.quote_found("MINEFESTO 2027 is a 36-hour, student-led hackathon", text)
    assert source_text.quote_found("36 Hours of Building — go", text)
    assert not source_text.quote_found("MINEFESTO 2027 is a 48-hour hackathon", text)


def test_raw_is_stored_and_reverify_rechecks_without_calls(seeded, monkeypatch) -> None:
    conn = db.connect(seeded([make_item("a")]))
    text = "**Teams of 2-4 members.** Build an AI agent in 24 hours."
    answer = {"team": {"min": 2, "max": 4, "quote": "Teams of 2-4 members."}}
    model, calls = fake_llm([json.dumps(answer)], monkeypatch)
    run.run(conn, [st("a", text=text, h="h-a")], [model], now=NOW)
    raw = conn.execute("SELECT raw, output FROM extractions").fetchone()
    assert json.loads(raw["raw"]) == answer
    # Simula uma saída antiga, gravada por um verificador sem a correção do Markdown.
    with conn:
        conn.execute("UPDATE extractions SET output = '{}', quotes_found = 0")
    s = run.reverify(conn, [st("a", text=text, h="h-a")], "fake", "m-1")
    assert (s.rows, s.changed, s.quotes_found) == (1, 1, 1) and len(calls) == 1
    out = json.loads(conn.execute("SELECT output FROM extractions").fetchone()[0])
    assert out["team"]["max"] == 4


def test_json_schema_response_format_only_when_enabled(monkeypatch) -> None:
    model, calls = fake_llm([json.dumps(GOOD)], monkeypatch)
    model.extract(st())
    assert calls[-1]["response_format"] == {"type": "json_object"}
    model.provider = llm.Provider(
        "fake", "http://fake.test/v1", "m-1", "FAKE_KEY", json_schema=True
    )
    model.extract(st())
    rf = calls[-1]["response_format"]
    assert (
        rf["type"] == "json_schema" and "is_hackathon" in rf["json_schema"]["schema"]["properties"]
    )
    assert llm.PROVIDERS["ollama"].json_schema and not llm.PROVIDERS["gemini"].json_schema


# ── x3: prémios por lugar, patrocinadores, formato e local ──────────────────

X3_TEXT = (
    "Prizes: 1st Prize: ₹1,00,000. 2nd Prize: ₹50,000. Goodies for all finalists.\n"
    "Sponsored by Google Cloud and Devfolio. Offline at IIT Delhi, India."
)


def test_prizes_and_sponsors_schema() -> None:
    ex = Extraction.model_validate(
        {
            "prizes": {
                "items": [
                    {"place": "1st", "amount": 100000, "currency": "INR",
                     "quote": "1st Prize: ₹1,00,000"},
                    {"place": "2nd", "amount": 50000, "currency": "INR",
                     "quote": "2nd Prize: ₹50,000"},
                    {"place": "finalists", "amount": 0, "cash": False,
                     "quote": "Goodies for all finalists"},
                ]
            },
            "sponsors": {"names": ["Google Cloud", "Devfolio"],
                         "quote": "Sponsored by Google Cloud and Devfolio"},
            "format": {"value": "in_person", "location": "IIT Delhi, India",
                       "quote": "Offline at IIT Delhi, India"},
        }
    )  # fmt: skip
    assert ex.prizes.cash_total() == {"INR": 150000}
    assert verify_quotes(ex, X3_TEXT) == (5, 5, [])
    with pytest.raises(ValidationError):  # prémio sem citação
        Extraction.model_validate({"prizes": {"items": [{"place": "1st", "amount": 5}]}})
    assert Extraction.model_validate(  # tickers de cripto (USDT) aceites
        {"prizes": {"items": [{"place": "1", "amount": 5, "currency": "USDT", "quote": "abc"}]}}
    ).prizes.cash_total() == {"USDT": 5}
    with pytest.raises(ValidationError):  # símbolo em vez de código
        Extraction.model_validate(
            {"prizes": {"items": [{"place": "1", "amount": 5, "currency": "$", "quote": "abc"}]}}
        )
    with pytest.raises(ValidationError):  # nomes sem citação
        Extraction.model_validate({"sponsors": {"names": ["X"]}})
    assert Extraction.model_validate({"sponsors": {"names": []}}).sponsors.names == []


def test_drop_unverified_prize_items_and_sponsor_names() -> None:
    ex = Extraction.model_validate(
        {
            "prizes": {
                "items": [
                    {"place": "1st", "amount": 100000, "currency": "INR",
                     "quote": "1st Prize: ₹1,00,000"},
                    {"place": "3rd", "amount": 25000, "currency": "INR",
                     "quote": "3rd Prize: ₹25,000"},
                ]
            },
            "sponsors": {"names": ["Google Cloud", "OpenAI"],
                         "quote": "Sponsored by Google Cloud and Devfolio"},
        }
    )  # fmt: skip
    _, _, bad = verify_quotes(ex, X3_TEXT)
    assert bad == ["prizes[1]", "sponsors.names[1]"]
    clean = drop_unverified(ex, X3_TEXT)
    assert [it.place for it in clean.prizes.items] == ["1st"]
    assert clean.sponsors.names == ["Google Cloud"]


def test_short_sponsor_names_are_checked_as_names() -> None:
    text = "Technology Partner- Adaption Labs, .cv, .xyz"
    assert source_text.name_found(".cv", text) and source_text.name_found("Adaption Labs", text)
    assert not source_text.name_found(".io", text)
    ex = Extraction.model_validate(
        {
            "sponsors": {
                "names": [".cv", "Adaption Labs"],
                "quote": "Technology Partner- Adaption Labs",
            }
        }
    )
    assert verify_quotes(ex, text)[2] == []


# ── x5 (T11, D68): trilhas e a citação própria de students_ok ─────────────────

NOVA_TEXT = """Pick your role
🛠 Builder · 12:00–22:00
Join a team of up to 4 and take on a real business challenge.
🔓 Hacker · 19:00–22:00
Come solo or as a team of 2–3, with no building.
Eligibility: Open to students across India.
Anyone can join, all skill levels welcome."""


def _track(name: str, quote: str, **kw) -> dict:
    return {"name": name, "quote": quote, **kw}


def test_tracks_schema_and_order() -> None:
    ex = Extraction.model_validate(
        {"tracks": {"items": [_track("Builder", "Builder · 12:00–22:00", team_max=4, hours=10)]}}
    )
    assert ex.tracks.items[0].team_max == 4 and ex.tracks.quote is None
    with pytest.raises(ValidationError):  # uma trilha sem citação
        Extraction.model_validate({"tracks": {"items": [{"name": "Builder"}]}})
    with pytest.raises(ValidationError):
        Extraction.model_validate(
            {"tracks": {"items": [_track("B", "Builder", team_min=4, team_max=2)]}}
        )
    # Uma resposta x4 (sem trilhas nem students_quote) continua a validar.
    old = Extraction.model_validate({"is_hackathon": {"value": True, "quote": "x"}})
    assert old.tracks.items == []


def test_drop_unverified_tracks_need_quote_and_name_in_text() -> None:
    ex = Extraction.model_validate(
        {
            "tracks": {
                "items": [
                    _track("Builder", "Builder · 12:00–22:00", team_max=4),
                    _track("Hacker", "Hacker · 18:00–22:00"),  # citação inventada
                    _track("Audience", "Hacker · 19:00–22:00"),  # nome que não está no texto
                ]
            }
        }
    )
    total, found, bad = verify_quotes(ex, NOVA_TEXT)
    assert (total, found) == (3, 2) and bad == ["tracks[1]", "tracks[2]"]
    assert [t.name for t in drop_unverified(ex, NOVA_TEXT).tracks.items] == ["Builder"]


def test_students_quote_is_checked_on_its_own() -> None:
    el = {
        "students_ok": True,
        "open_to_portugal": False,
        "restricted_to": "India",
        "quote": "Eligibility: Open to students across India.",
        "students_quote": "Anyone can join, all skill levels welcome.",
    }
    ex = Extraction.model_validate({"eligibility": el})
    assert verify_quotes(ex, NOVA_TEXT) == (2, 2, [])
    # students_quote inventada: só cai o students_ok.
    bad_sq = Extraction.model_validate({"eligibility": {**el, "students_quote": "Only pros."}})
    out = drop_unverified(bad_sq, NOVA_TEXT).eligibility
    assert out.students_ok is None and out.students_quote is None
    assert out.open_to_portugal is False and out.quote == el["quote"]
    # quote inventada: cai o resto, e o students_ok fica com a sua prova.
    bad_q = Extraction.model_validate({"eligibility": {**el, "quote": "Open to all."}})
    out = drop_unverified(bad_q, NOVA_TEXT).eligibility
    assert out.students_ok is True and out.open_to_portugal is None and out.quote is None
    # Sem students_quote (x4), students_ok apoia-se na quote e cai com ela.
    x4 = Extraction.model_validate(
        {"eligibility": {"students_ok": True, "quote": "Open to all.", "open_to_portugal": None}}
    )
    assert drop_unverified(x4, NOVA_TEXT).eligibility.students_ok is None


def test_students_ok_needs_some_quote() -> None:
    with pytest.raises(ValidationError):
        Extraction.model_validate({"eligibility": {"students_ok": True}})
    ok = Extraction.model_validate({"eligibility": {"students_ok": True, "students_quote": "x y"}})
    assert ok.eligibility.quote is None
    with pytest.raises(ValidationError):  # os outros valores continuam a pedir a quote
        Extraction.model_validate(
            {"eligibility": {"open_to_portugal": False, "students_quote": "x y"}}
        )


def test_x5_prompt_has_tracks_and_students_quote() -> None:
    assert "tracks.items" in llm.SYSTEM_PROMPT and "students_quote" in llm.SYSTEM_PROMPT
    assert "tracks" not in llm.SYSTEM_PROMPT_X4


def test_run_stops_at_max_seconds_and_leaves_the_rest(seeded, monkeypatch) -> None:
    """O teto de tempo do cron (D82): o que falta fica para a corrida seguinte."""
    from radar import db
    from radar.enrich import run

    model, calls = fake_llm([json.dumps(GOOD)], monkeypatch)
    ticks = iter([0.0, 0.0, 700.0, 800.0])
    texts = [replace(st(), source_id=f"t{i}") for i in range(3)]
    path = seeded([make_item(t.source_id, source=t.source) for t in texts])
    stats = run.run(db.connect(path), texts, [model], max_seconds=600, clock=lambda: next(ticks))
    assert (stats.calls, len(calls)) == (1, 1)
    assert "tempo esgotado" in stats.unavailable[0]
