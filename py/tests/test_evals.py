"""Fase 3: gold set, métricas do bake-off, regra de adoção, revisão e ranking com LLM."""

import json

import pytest

from radar import rank
from radar.enrich.schema import Extraction
from radar.enrich.source_text import SourceText
from radar.evals import bakeoff, gold, review
from tests.conftest import NOW, make_item


def ex(**kw) -> Extraction:
    return Extraction.model_validate(kw)


HACK = {"value": True, "kind": "hackathon", "quote": "x"}
NOT_HACK = {"value": False, "kind": "meetup", "quote": "x"}


# ── Métricas ────────────────────────────────────────────────────────────────


def test_wilson_known_values() -> None:
    lo, hi = bakeoff.wilson(90, 100)
    assert lo == pytest.approx(0.8256, abs=1e-3) and hi == pytest.approx(0.9448, abs=1e-3)
    assert bakeoff.wilson(0, 0) == (0.0, 0.0)


def test_field_rules() -> None:
    g = ex(hours={"value": 24, "quote": "x"}, team={"min": 2, "max": 4, "quote": "x"},
           platform={"required": "Atlassian Forge", "quote": "x"})  # fmt: skip
    assert bakeoff.field_correct("hours", ex(hours={"value": 30, "quote": "x"}), g)
    assert not bakeoff.field_correct("hours", ex(hours={"value": 40, "quote": "x"}), g)
    assert not bakeoff.field_correct("team", ex(team={"max": 4, "quote": "x"}), g)
    assert bakeoff.field_correct("platform", ex(platform={"required": "forge", "quote": "x"}), g)
    assert not bakeoff.field_correct("platform", ex(), g)


def test_score_and_detection() -> None:
    gold_ = {("s", "1"): ex(is_hackathon=HACK), ("s", "2"): ex(is_hackathon=NOT_HACK)}
    preds = {("s", "1"): ex(is_hackathon=HACK), ("s", "2"): ex(is_hackathon=HACK)}
    rep = bakeoff.score("m", preds, gold_)
    assert rep.fields["is_hackathon"].accuracy == 0.5 and rep.coverage == 1.0
    det = bakeoff.not_hackathon_detection(preds, gold_)
    assert (det.tp, det.fn, det.recall) == (0, 1, 0.0)


def test_paired_bootstrap_sign() -> None:
    gold_ = {("s", str(i)): ex(is_hackathon=HACK) for i in range(40)}
    good = bakeoff.score("a", dict(gold_), gold_)
    bad = bakeoff.score("b", {k: ex(is_hackathon=NOT_HACK) for k in gold_}, gold_)
    diff, lo, hi = bakeoff.paired_bootstrap(good, bad, "is_hackathon")
    assert diff == 1.0 and lo == 1.0 and hi == 1.0


def _report(acc: float, n: int = 150, **kw) -> bakeoff.ModelReport:
    rep = bakeoff.ModelReport(name=kw.pop("name", "gemini"), gold_items=n, answered=n)
    k = round(acc * n)
    rep.fields = {f: bakeoff.FieldScore(correct=k, n=n) for f in bakeoff.FIELDS}
    rep.quotes_total, rep.quotes_found = 100, kw.pop("quotes_found", 99)
    rep.latencies_ms = [1000] * n
    return rep


def test_judge_and_adopt() -> None:
    v_ok = bakeoff.judge(_report(0.95), reviewed=150)
    assert v_ok.passed, v_ok.reasons
    assert not bakeoff.judge(_report(0.95), reviewed=20).passed  # gold sem revisão
    assert not bakeoff.judge(_report(0.85), reviewed=150).passed  # exatidão
    assert not bakeoff.judge(_report(0.95, quotes_found=80), reviewed=150).passed
    verdicts = [
        bakeoff.Verdict("groq", True, []),
        bakeoff.Verdict("gemini", False, ["x"]),
        bakeoff.Verdict("github", True, []),
    ]
    assert bakeoff.adopt(verdicts) == ("github", "groq")
    assert bakeoff.adopt([]) == (None, None)


def test_adoption_rule_is_what_was_preregistered() -> None:
    """Mudar a regra depois de ver resultados é uma decisão nova (D30): o teste obriga a vê-la."""
    r = bakeoff.ADOPTION
    assert (r.min_reviewed_gold, r.min_accuracy, r.min_wilson_low) == (100, 0.90, 0.80)
    assert (r.min_quote_validity, r.max_invalid_rate, r.max_p95_ms) == (0.95, 0.05, 15_000)
    assert r.preference == ("gemini", "github", "groq", "ollama")
    assert bakeoff.CRITICAL_FIELDS == ("is_hackathon", "eligibility")


# ── Gold set ────────────────────────────────────────────────────────────────


def _st(source: str, i: int) -> SourceText:
    return SourceText(source, str(i), f"h{i}", f"n{i}", "texto")


def test_sample_is_stratified_and_reproducible() -> None:
    items = [_st("big", i) for i in range(200)] + [_st("small", i) for i in range(10)]
    a = gold.sample(items, n=60)
    assert len(a) == 60 and sum(x.source == "small" for x in a) == 10
    assert a == gold.sample(items, n=60)


def test_merge_prefill_never_overwrites_reviewed(tmp_path) -> None:
    pre = tmp_path / "prefill"
    pre.mkdir()
    labels = {"is_hackathon": HACK}
    (pre / "batch_1.jsonl").write_text(
        "\n".join(
            json.dumps({"id": f"unstop:{i}", "content_hash": "h", "labels": labels})
            for i in (1820501, 1820502)
        ),
        encoding="utf-8",
    )
    (pre / "duvidas.md").write_text(
        "- unstop:1820502 (X), dúvida sobre a equipa\n", encoding="utf-8"
    )
    done = gold.GoldItem(
        "unstop", "1820501", "h", {"team": {"max": 9, "quote": "q"}}, reviewed=True
    )
    items = gold.merge_prefill(pre, [done], "claude")
    by = {g.source_id: g for g in items}
    assert by["1820501"].reviewed and by["1820501"].labels["team"]["max"] == 9
    assert by["1820502"].problems == ["unstop:1820502 (X), dúvida sobre a equipa"]
    path = tmp_path / "gold.jsonl"
    gold.save(path, items)
    assert [g.key for g in gold.load(path)] == [("unstop", "1820501"), ("unstop", "1820502")]


def test_review_store_validates_before_saving(tmp_path) -> None:
    path = tmp_path / "gold.jsonl"
    gold.save(path, [gold.GoldItem("s", "1", "h", {})])
    texts = {"s:1": SourceText("s", "1", "h", "Nome", "Teams of 2-4 members.")}
    store = review.Store(path, texts)
    bad = store.save("s:1", {"team": {"max": 4, "quote": "Teams of five"}}, "")
    assert bad and "citação" in bad[0]
    assert store.save("s:1", {"team": {"min": 2, "max": 4, "quote": "teams of 2-4"}}, "ok") == []
    [g] = gold.load(path)
    assert g.reviewed and g.labels["team"]["max"] == 4 and g.notes == "ok"
    assert store.listing()[0]["reviewed"] is True


def test_review_save_keeps_fields_the_form_does_not_show(tmp_path) -> None:
    path = tmp_path / "gold.jsonl"
    prizes = {"items": [{"place": "1st", "amount": 500, "currency": "EUR", "cash": True,
                         "quote": "1st place: 500 EUR"}]}  # fmt: skip
    sponsors = {"names": ["Acme"], "quote": "Sponsored by Acme"}
    gold.save(path, [gold.GoldItem("s", "1", "h", {"prizes": prizes, "sponsors": sponsors})])
    text = "Teams of 2-4 members. 1st place: 500 EUR. Sponsored by Acme."
    store = review.Store(path, {"s:1": SourceText("s", "1", "h", "Nome", text)})
    assert store.save("s:1", {"team": {"min": 2, "max": 4, "quote": "teams of 2-4"}}, "") == []
    [g] = gold.load(path)
    assert g.labels["prizes"]["items"][0]["amount"] == 500
    assert g.labels["sponsors"]["names"] == ["Acme"]


# ── Ranking com a extração do modelo adotado ────────────────────────────────


def ctx(personal, rates, exs) -> rank.Context:
    return rank.Context(profile=personal, rates=rates, now=NOW, extractions=exs)


def test_extraction_removes_non_hackathons_and_restricted(personal, rates) -> None:
    items = [make_item("meet"), make_item("delhi"), make_item("ok")]
    exs = {
        ("devfolio", "meet"): ex(is_hackathon=NOT_HACK),
        ("devfolio", "delhi"): ex(
            eligibility={"open_to_portugal": False, "restricted_to": "Delhi", "quote": "x"}
        ),
        ("devfolio", "ok"): ex(
            hours={"value": 12, "quote": "x"},
            trains_models={"value": True, "quote": "x"},
            how_it_works={"summary": "Entrega um modelo.", "quote": "x"},
        ),
    }
    rs = {r.item.source_id: r for r in rank.rank_items(items, ctx(personal, rates, exs))}
    assert (rs["meet"].status, rs["meet"].reason_kind) == ("ineligible", "llm")
    assert "meetup" in rs["meet"].reason
    assert rs["delhi"].reason == "restrito: Delhi"
    assert rs["ok"].status == "open" and rs["ok"].hours == 12.0
    assert rs["ok"].hours_basis == "LLM, com citação"
    assert any("treina" in n for n in rs["ok"].notes)
    assert rs["ok"].llm_summary == "Entrega um modelo."


def test_extraction_format_is_how_you_enter(personal, rates) -> None:
    # Ingest diz presencial na Índia; o texto diz "Online Prelims + Offline Finale" (guia v3):
    # entra no ranking como remote, com a nota da final.
    far = make_item("far", format="in_person", location="Chennai, India", country_code="IN")
    exs = {
        ("devfolio", "far"): ex(
            format={"value": "remote", "location": "VIT Chennai", "quote": "Online Prelims"}
        )
    }
    [r] = rank.rank_items([far], ctx(personal, rates, exs))
    assert r.status == "open"
    assert "Final presencial em VIT Chennai." in r.notes
    # Sem extração, o mesmo item sai por distância.
    [r] = rank.rank_items([far], ctx(personal, rates, {}))
    assert (r.status, r.reason_kind) == ("ineligible", "distance")


def test_without_extractions_ranking_is_unchanged(personal, rates) -> None:
    [r] = rank.rank_items([make_item("a")], ctx(personal, rates, {}))
    assert r.status == "open" and r.hours_basis == "regra para remotos"


def test_review_http_decodes_ids(tmp_path) -> None:
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    path = tmp_path / "gold.jsonl"
    gold.save(path, [gold.GoldItem("unstop", "123:abc", "h", {})])
    texts = {"unstop:123:abc": SourceText("unstop", "123:abc", "h", "Nome", "texto")}
    srv = ThreadingHTTPServer(("127.0.0.1", 0), review.make_handler(review.Store(path, texts)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/api/items/unstop%3A123%3Aabc"
        assert json.loads(urllib.request.urlopen(url).read())["id"] == "unstop:123:abc"
    finally:
        srv.shutdown()


def test_disagreements_lists_only_differing_fields() -> None:
    gold_ = ex(is_hackathon=HACK, team={"max": 4, "quote": "x"})
    pred = ex(is_hackathon=NOT_HACK, team={"max": 4, "quote": "y"})
    diffs = bakeoff.disagreements(pred, gold_)
    assert [d[0] for d in diffs] == ["is_hackathon"]
    assert diffs[0][1] == {"value": False, "kind": "meetup"}


def test_review_lists_flagged_items_first(tmp_path) -> None:
    path = tmp_path / "gold.jsonl"
    gold.save(
        path,
        [
            gold.GoldItem("s", "a", "h", {}),
            gold.GoldItem("s", "b", "h", {}, problems=["x", "y"]),
            gold.GoldItem("s", "c", "h", {}, reviewed=True, problems=["z"]),
        ],
    )
    store = review.Store(path, {})
    assert [i["id"] for i in store.listing()] == ["s:b", "s:a", "s:c"]


def test_split_is_fixed_and_disjoint() -> None:
    items = [_st("big", i) for i in range(120)] + [_st("small", i) for i in range(5)]
    dev, test = gold.split(items, dev_size=30)
    assert len(dev) == 30 and len(test) == 95 and not dev & test
    assert gold.split(items, dev_size=30) == (dev, test)


def test_apply_judgments_is_blind_and_never_touches_human_reviews() -> None:
    from radar.evals.judge_check import check_decision

    pre = {"team": {"max": 4, "quote": "x"}, "hours": {"value": 24, "quote": "x"}}
    items = [
        gold.GoldItem("s", "a", "h", dict(pre)),
        gold.GoldItem("s", "b", "h", dict(pre), reviewed=True),
    ]
    cases = {
        "s:a": {
            "fields": {
                "team": {"A": {"max": 5, "quote": "q5"}, "B": {"max": 4, "quote": "x"}},
                "hours": {"A": {"value": 8, "quote": "h8"}, "B": {"value": 24, "quote": "x"}},
            }
        },
        "s:b": {"fields": {"team": {"A": {"max": 9, "quote": "q"}, "B": {"max": 4, "quote": "x"}}}},
    }
    mapping = {"s:a": {"A": "gemini", "B": "pre"}, "s:b": {"A": "gemini", "B": "pre"}}
    decisions = {
        "s:a": {
            "fields": {
                "team": {"choice": "A", "reason": "o texto diz 5"},
                "hours": {"choice": "nenhum", "value": {"value": 36}, "quote": "36 hours",
                          "reason": "36 h"},
            }
        },
        "s:b": {"fields": {"team": {"choice": "A", "reason": "x"}}},
    }  # fmt: skip
    changed, wins = gold.apply_judgments(items, cases, decisions, mapping, "llm-judge:t")
    a, b = items
    assert changed == 1 and wins == {"gemini": 1, "pre": 0, "ambos": 0, "nenhum": 1}
    assert a.labels["team"]["max"] == 5 and a.labels["hours"]["value"] == 36
    assert a.adjudicated_by == "llm-judge:t" and not a.reviewed
    assert b.labels["team"]["max"] == 4 and b.adjudicated_by == ""
    ok = {"choice": "nenhum", "value": {"value": 36}, "quote": "36 hours", "reason": "r"}
    assert check_decision("hours", ok, "A 36 hours event") == []
    assert check_decision("hours", {"choice": "talvez", "reason": "r"}, "t")


def test_review_server_refuses_a_busy_port(tmp_path) -> None:
    path = tmp_path / "gold.jsonl"
    gold.save(path, [])
    first = review.ExclusiveServer(("127.0.0.1", 0), review.make_handler(review.Store(path, {})))
    try:
        port = first.server_address[1]
        with pytest.raises(OSError):
            review.ExclusiveServer(("127.0.0.1", port), review.make_handler(review.Store(path, {})))
    finally:
        first.server_close()


def test_x3_field_metrics() -> None:
    def prizes(*amounts, cur="USD"):
        return {"items": [{"place": str(i), "amount": a, "currency": cur, "quote": "qqq"}
                          for i, a in enumerate(amounts)]}  # fmt: skip

    g = ex(prizes=prizes(1000, 500), sponsors={"names": ["Google", "AWS"], "quote": "q"},
           format={"value": "remote", "quote": "q"})  # fmt: skip
    assert bakeoff.field_correct("prizes", ex(prizes=prizes(500, 1000)), g)
    assert not bakeoff.field_correct("prizes", ex(prizes=prizes(1500)), g)
    assert bakeoff.field_correct("prizes.total", ex(prizes=prizes(1500)), g)
    assert not bakeoff.field_correct("prizes.total", ex(prizes=prizes(1500, cur="EUR")), g)
    assert bakeoff.field_correct("sponsors", ex(sponsors={"names": ["aws", "google"],
                                                          "quote": "q"}), g)  # fmt: skip
    assert not bakeoff.field_correct("sponsors", ex(sponsors={"names": ["Google"],
                                                              "quote": "q"}), g)  # fmt: skip
    assert bakeoff.field_correct("format", ex(format={"value": "remote", "quote": "x"}), g)
    assert bakeoff.field_correct("prizes", ex(), ex())  # os dois sem prémios: certo


def test_sheet_row_uses_extracted_prizes_sponsors_and_format(personal, rates) -> None:
    from radar.publish import sheet

    it = make_item("p", format=None, location=None)
    e = ex(
        prizes={"items": [
            {"place": "1st", "amount": 1000, "currency": "USD", "quote": "qqq"},
            {"place": "2nd", "amount": 500, "currency": "USD", "quote": "qqq"},
            {"place": "swag", "amount": 0, "cash": False, "quote": "qqq"},
        ]},
        sponsors={"names": ["Google Cloud"], "quote": "qqq"},
        format={"value": "in_person", "location": "Lisboa, Portugal", "quote": "qqq"},
    )  # fmt: skip
    [r] = rank.rank_items([it], ctx(personal, rates, {it.key: e}))
    row = sheet.build_row(r, NOW.date())
    assert row[3] == "Presencial" and row[4] == "Lisboa, Portugal"
    assert row[7] == 2  # nº de prémios em dinheiro, vindo da extração
    assert "Prémios: 1st 1 000 USD, 2nd 500 USD." in row[17]
    assert "Patrocínio: Google Cloud." in row[17]


def test_merge_fields_adds_only_the_new_fields(tmp_path) -> None:
    pre = tmp_path / "x3"
    pre.mkdir()
    new = {
        "sponsors": {"names": ["AWS"], "quote": "AWS sponsors"},
        "team": {"max": 99, "quote": "x"},
    }
    (pre / "batch_1.jsonl").write_text(
        json.dumps({"id": "s:a", "content_hash": "h", "labels": new}), encoding="utf-8"
    )
    items = [gold.GoldItem("s", "a", "h", {"team": {"max": 4, "quote": "qqq"}})]
    assert gold.merge_fields(pre, items, ("sponsors",)) == 1
    assert items[0].labels["sponsors"]["names"] == ["AWS"]
    assert items[0].labels["team"]["max"] == 4  # o campo antigo não mexe


def test_review_queue_marks_sampled_judgments_and_lists_them_first(tmp_path) -> None:
    items = [
        gold.GoldItem("s", str(i), "h", {}, adjudicated_by="llm-judge:t",
                      adjudications={"team": {"choice": "A", "winner": "pre", "reason": "r"}})
        for i in range(5)
    ] + [gold.GoldItem("s", "z", "h", {}, problems=["a", "b", "c"])]  # fmt: skip
    picked = gold.review_queue(items, n=2)
    assert len(picked) == 2 and picked == gold.review_queue(items, n=2)  # semente fixa
    starred = [g for g in items if any(p.startswith("★") for p in g.problems)]
    assert len(starred) == 2 and all(len([p for p in g.problems if p.startswith("★")]) == 1
                                     for g in starred)  # fmt: skip
    path = tmp_path / "gold.jsonl"
    gold.save(path, items)
    listing = review.Store(path, {}).listing()
    assert all(i["star"] for i in listing[:2]) and listing[2]["id"] == "s:z"


def test_judge_agreement_counts_only_starred_reviewed_fields() -> None:
    from radar.cli_llm import judge_agreement
    from radar.evals.gold import STAR

    before = [
        gold.GoldItem("s", "a", "h", {"team": {"max": 4, "quote": "qqq"}},
                      problems=[f"{STAR}confirma o campo team (o juiz escolheu: pre)"]),
        gold.GoldItem("s", "b", "h", {"hours": {"value": 24, "quote": "qqq"}},
                      problems=[f"{STAR}confirma o campo hours (o juiz escolheu: gemini)"]),
        gold.GoldItem("s", "c", "h", {}, problems=[f"{STAR}confirma o campo team (x)"]),
    ]  # fmt: skip
    after = [
        gold.GoldItem("s", "a", "h", {"team": {"max": 4, "quote": "qqq"}}, reviewed=True),
        gold.GoldItem("s", "b", "h", {"hours": {"value": 60, "quote": "qqq"}}, reviewed=True),
        gold.GoldItem("s", "c", "h", {}),  # ainda não revisto: não conta
    ]
    agree, total, diffs = judge_agreement(before, after)
    assert (agree, total, diffs) == (1, 2, ["s:b hours (juiz: gemini)"])


def test_adoption_env_override(tmp_path, monkeypatch) -> None:
    from radar.enrich import adoption

    f = tmp_path / "a.json"
    f.write_text('{"adopted": "gemini", "prompt_version": "x3", "postprocess": "pp2"}')
    monkeypatch.setenv("RADAR_ADOPTED", str(f))
    a = adoption.load()
    assert (a.adopted, a.prompt_version, a.postprocess) == ("gemini", "x3", "pp2")
    monkeypatch.delenv("RADAR_ADOPTED")
    v = adoption.load()  # o adopted.json versionado: decisão do Miguel (D82)
    assert (v.adopted, v.failover, v.prompt_version, v.postprocess) == ("gemini", None, "x5", "pp9")


def test_competition_goes_to_sheet_as_extra() -> None:
    from radar.enrich.schema import Extraction
    from radar.publish import sheet
    from radar.rank import Ranked, _ineligible_by_extraction

    ctf = Extraction.model_validate(
        {"is_hackathon": {"value": False, "kind": "competition", "quote": "a CTF"}}
    )
    meet = Extraction.model_validate(
        {"is_hackathon": {"value": False, "kind": "meetup", "quote": "a meetup"}}
    )
    assert _ineligible_by_extraction(ctf) == ("extra", "competição, não é hackathon")
    assert _ineligible_by_extraction(meet)[0] == "llm"
    from tests.conftest import make_item

    r = Ranked(item=make_item("1"), status="ineligible", reason_kind="extra",
               reason="competição, não é hackathon", days_left=5)  # fmt: skip
    assert sheet.appendable(r) and sheet.status_text(r) == "Extra: competição, não é hackathon"
    r.days_left = -1
    assert not sheet.appendable(r)


def test_review_fast_mode_filters_items_and_fields(tmp_path) -> None:
    path = tmp_path / "gold.jsonl"
    gold.save(path, [gold.GoldItem("s", "1", "h", {}), gold.GoldItem("s", "2", "h", {})])
    texts = {f"s:{i}": SourceText("s", str(i), "h", "Nome", "Teams of 2-4.") for i in (1, 2)}
    store = review.Store(path, texts, only={"s:2"}, fields=("eligibility",))
    assert [i["id"] for i in store.listing()] == ["s:2"]
    from radar.evals.review import make_handler

    assert "const ONLY=null;" in review.PAGE and make_handler(store)
