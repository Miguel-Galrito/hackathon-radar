"""Testes novos marcados pelos juízes (D58, D70): divisões do gold, bake-off, finalize,
revisão, juízes e construção do teste, sem nunca misturar um teste por medir com a
afinação. Tudo com caminhos temporários: o gold real nunca é tocado."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from radar import cli, cli_llm
from radar.enrich import adoption, llm
from radar.enrich.schema import Extraction
from radar.evals import gold, judges
from tests.conftest import apply_migrations, insert_items, make_item

MODEL = llm.PROVIDERS["gemini"].with_env_overrides().model

# Afinação original (a*), teste 2 gasto (b*) e teste 3 por medir (c*).
SPLITS = {
    "a1": "",
    "a2": "",
    "a3": "",
    "a4": "",
    "b1": "test2",
    "b2": "test2",
    "c1": "test3",
    "c2": "test3",
}
LABELERS = {
    "": "juizes-d54:opus+sonnet",
    "test2": "juizes-d58:opus+sonnet+miguel",
    "test3": "juizes-d70:opus+sonnet",
}


def _text(sid: str) -> str:
    return (
        f"Evento {sid} is a hackathon for students. Open to everyone worldwide. "
        "Format: Online. " + "Build something useful with your team in one weekend. " * 5
    )


def _labels(sid: str) -> dict:
    return Extraction.model_validate(
        {
            "is_hackathon": {"value": True, "kind": "hackathon", "quote": "is a hackathon"},
            "eligibility": {
                "students_ok": True,
                "open_to_portugal": True,
                "quote": "Open to everyone worldwide",
            },
            "format": {"value": "remote", "quote": "Format: Online"},
            "team": {"min": 1, "max": 4, "quote": "with your team"},
        }
    ).model_dump()


def _db(path: Path, ids, with_x5=()) -> Path:
    """Uma base com o esquema real, o texto bruto de `ids` e a extração x5 de `with_x5`."""
    apply_migrations(path)
    insert_items(path, [make_item(i) for i in ids])
    conn = sqlite3.connect(path)
    for i in ids:
        conn.execute(
            "INSERT INTO raw_snapshots VALUES ('devfolio', ?, ?, 'u', ?, 't', 'r')",
            (i, f"h-{i}", json.dumps({"desc": _text(i)})),
        )
    for i in with_x5:
        conn.execute(
            """INSERT INTO extractions (source, source_id, content_hash, provider, model,
               prompt_version, status, output, quotes_total, quotes_found, latency_ms,
               created_at) VALUES ('devfolio', ?, ?, 'gemini', ?, 'x5', 'ok', ?, 4, 4, 900, 't')""",
            (i, f"h-{i}", MODEL, json.dumps(_labels(i))),
        )
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    """O gold, o mapa e os relatórios numa pasta temporária."""
    gdir = tmp_path / "dados" / "gold"
    gdir.mkdir(parents=True)
    monkeypatch.setattr(cli_llm, "GOLD_DIR", gdir)
    monkeypatch.setattr(cli_llm, "GOLD_PATH", gdir / "gold.jsonl")
    monkeypatch.setattr(cli_llm, "OPUS_MAPPING", gdir / "opus_mapping.json")
    monkeypatch.setattr(cli_llm, "REPORT_PATH", tmp_path / "out" / "bakeoff.md")
    monkeypatch.setattr(cli_llm, "DISAGREEMENTS_PATH", gdir / "desacordos_d54.json")
    monkeypatch.setattr(cli_llm, "DECISIONS_PATH", gdir / "decisoes_miguel_d54.json")
    monkeypatch.setattr(adoption, "ADOPTED_PATH", tmp_path / "adopted.json")
    # Estes testes descrevem a mecânica com o test3 ainda por medir (como até 17 dez).
    monkeypatch.setattr(gold, "SPENT_TESTS", ("test2",))
    items = [
        gold.GoldItem(
            "devfolio", sid, f"h-{sid}", _labels(sid), split=sp, adjudicated_by=LABELERS[sp]
        )
        for sid, sp in SPLITS.items()
    ]
    gold.save(gdir / "gold.jsonl", items)
    return tmp_path


# ── Divisões do gold ─────────────────────────────────────────────────────────


def test_all_is_tuning_and_never_an_unmeasured_test():
    items = [gold.GoldItem("devfolio", s, "h", {}, split=sp) for s, sp in SPLITS.items()]

    def ids(split):
        return sorted(g.source_id for g in items if gold.in_split(g, split))

    assert ids("all")[:6] == ["a1", "a2", "a3", "a4", "b1", "b2"]  # o test2 está gasto (D68)
    assert {"c1", "c2"} <= set(ids("all"))  # e o test3 também, desde 17/12/2026 (D70)
    assert ids("dev") == ids("test") == ["a1", "a2", "a3", "a4"]  # a divisão antiga
    assert ids("test2") == ["b1", "b2"]
    assert ids("test3") == ["c1", "c2"]
    with pytest.raises(ValueError):
        gold.in_split(items[0], "test9")


def test_registry_keeps_the_d58_names_and_adds_the_d70_ones():
    t2, t3 = gold.TESTS["test2"], gold.TESTS["test3"]
    assert (t2.id_prefix, t2.labeler, t2.list_name) == ("n", "juizes-d58:opus+sonnet", "teste2.txt")
    assert (t2.disagreements_name, t2.decisions_name, t2.backup_name) == (
        "desacordos_d58.json",
        "decisoes_miguel_d58.json",
        "gold.antes-teste2.jsonl",
    )
    assert cli_llm.DISAGREEMENTS_D58.name == "desacordos_d58.json"
    assert cli_llm.TEST2_PATH.name == "teste2.txt"
    assert (t3.id_prefix, t3.labeler, t3.list_name) == ("t", "juizes-d70:opus+sonnet", "teste3.txt")
    assert (t3.disagreements_name, t3.decisions_name, t3.backup_name) == (
        "desacordos_d70.json",
        "decisoes_miguel_d70.json",
        "gold.antes-teste3.jsonl",
    )
    assert set(gold.SPENT_TESTS) <= set(gold.TESTS)
    assert (
        cli_llm.NEXT_TEST is None
    )  # o test4 (D80) foi medido a 23/12/2026; um test5 entra em TESTS
    assert judges.by_id_prefix("n") is t2 and judges.by_id_prefix("t") is t3
    assert judges.by_id_prefix("k") is None


def test_d70_labels_count_as_validated():
    who = {"concordam", "miguel", "opus"}
    lab = judges.labeler(judges.LABELER_D70, who)
    assert lab == "juizes-d70:opus+sonnet+miguel+opus-desempata"
    assert lab.startswith(judges.VALIDATED_PREFIXES)
    assert judges.LABELER_D58 == "juizes-d58:opus+sonnet"  # igual ao da D58


# ── bake-off e finalize ──────────────────────────────────────────────────────


def _cli(*argv) -> int:
    """`radar-py` com estes argumentos (caminhos incluídos)."""
    return cli.main([str(a) for a in argv])


def _bakeoff(dbp: Path, *extra: str) -> int:
    return _cli("bakeoff", "--db", dbp, "--providers", "gemini", "--prompt-version", "x5",
                "--offline", *extra)  # fmt: skip


def test_bakeoff_all_counts_tuning_and_spent_tests_but_not_test3(env, capsys):
    dbp = _db(env / "r.db", list(SPLITS), with_x5=list(SPLITS))
    assert _bakeoff(dbp, "--split", "all") == 0
    out = capsys.readouterr().out
    assert "afinação (--split all): 6 itens" in out
    assert "Gold: 6 itens" in out
    # Os campos que os juízes não marcam medem-se só nos 4 itens sem divisão.
    assert "| team | " in out and "(n=4)" in out and "(n=6)" in out


def test_bakeoff_old_division_ignores_the_new_tests(env, capsys):
    dbp = _db(env / "r.db", list(SPLITS), with_x5=list(SPLITS))
    _bakeoff(dbp, "--split", "dev")
    assert "divisão dev: 4 itens do gold" in capsys.readouterr().out


def test_bakeoff_test3_measures_only_its_items_and_judged_fields(env, capsys):
    dbp = _db(env / "r.db", list(SPLITS), with_x5=list(SPLITS))
    _bakeoff(dbp, "--split", "test3", "--count-validated")
    out = capsys.readouterr().out
    assert "teste 3 (D70): 2 itens; medem-se só os campos que os juízes marcaram" in out
    assert "Para a regra D30 contam 2 itens" in out  # os juizes-d70 contam (--count-validated)
    assert "Gold: 2 itens do teste 3 (D70), marcados por dois juízes LLM" in out
    assert "| eligibility ⭐ |" in out and "| team |" not in out


def test_bakeoff_spent_test_never_writes_the_adoption(env, capsys):
    dbp = _db(env / "r.db", list(SPLITS), with_x5=list(SPLITS))
    _bakeoff(dbp, "--split", "test2", "--write", "--count-validated")
    out = capsys.readouterr().out
    assert "(gasto: só reproduz a medição)" in out
    assert "--write ignorado" in out
    assert not adoption.ADOPTED_PATH.exists()


def test_bakeoff_reads_answers_from_several_bases(env, capsys):
    # Como na D68: os textos dos dois conjuntos nas duas bases, as respostas x5 de cada
    # conjunto só numa delas.
    a = _db(env / "a.db", list(SPLITS), with_x5=["a1", "a2", "a3", "a4"])
    b = _db(env / "b.db", ["a1", "b1", "b2", "c1"], with_x5=["b1", "b2", "c1"])
    _bakeoff(a, "--split", "all")
    assert "| cobertura | 100% | 67% |" in capsys.readouterr().out  # 4 de 6 só com a 1.ª
    _bakeoff(a, "--also-db", str(b), "--split", "all")
    out = capsys.readouterr().out
    assert "respostas por base: a.db 4 · b.db 2" in out  # o c1 (teste 3) não entra
    assert "| cobertura | 100% | 100% |" in out
    # Sem --offline chamaria o modelo numa só base: recusa.
    assert (
        _cli(
            "bakeoff", "--db", a, "--also-db", b, "--providers", "gemini", "--prompt-version", "x5"
        )
        == 2
    )


@pytest.mark.parametrize(("split", "t3"), [("test", True), ("test2", False), ("test3", False)])
def test_finalize_skips_t3_on_new_tests(env, monkeypatch, split, t3):
    seen = {}
    monkeypatch.setattr(cli_llm, "cmd_judge_agreement", lambda a: seen.setdefault("t3", True))
    monkeypatch.setattr(cli_llm, "cmd_bakeoff", lambda ns: seen.setdefault("ns", ns))
    monkeypatch.setattr(cli, "main", lambda argv: 0)
    ns = cli_llm.argparse.Namespace(
        db=env / "x.db",
        split=split,
        write=False,
        prompt_version="x5",
        pp_version="pp9",
        count_adjudicated=False,
        count_validated=True,
    )
    cli_llm.cmd_finalize(ns)
    assert seen.get("t3", False) is t3
    assert seen["ns"].split == split and seen["ns"].count_validated
    assert seen["ns"].postprocess and seen["ns"].offline and seen["ns"].also_db == []


# ── revisão ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("split", "want"),
    [
        ("all", {"a1", "a2", "a3", "a4", "b1", "b2"}),
        ("dev", {"a1", "a2", "a3", "a4"}),
        ("test2", {"b1", "b2"}),
        ("test3", {"c1", "c2"}),
    ],
)
def test_review_shows_only_the_requested_split(env, monkeypatch, split, want):
    from radar.evals import review

    dbp = _db(env / "r.db", list(SPLITS))
    got = {}
    monkeypatch.setattr(review, "serve", lambda store, port: got.setdefault("s", store))
    _cli("review", "--db", dbp, "--split", split)
    assert got["s"].only == {f"devfolio:{i}" for i in want}


# ── juízes ───────────────────────────────────────────────────────────────────


def _judge(sid: str, students=True, fmt="remote") -> dict:
    return {
        "is_hackathon": {"value": True, "kind": "hackathon", "quote": "is a hackathon"},
        "eligibility": {
            "students_ok": students,
            "open_to_portugal": True,
            "quote": "Open to everyone worldwide",
        },
        "format": {"value": fmt, "location": None, "quote": "Format: Online" if fmt else None},
    }


def _lots(folder: Path, prefix: str, rows: dict[str, tuple[dict, dict]], mapping: Path) -> None:
    """Lotes de um juiz com ids opacos: rows[id_opaco] = (opus, sonnet); o mapa vai para
    `mapping` (juntando-se ao que já lá estiver)."""
    folder.mkdir(parents=True, exist_ok=True)
    m = json.loads(mapping.read_text(encoding="utf-8")) if mapping.exists() else {}
    with (
        open(folder / f"{prefix}1.out.jsonl", "w", encoding="utf-8") as fo,
        open(folder / f"{prefix}1.son.jsonl", "w", encoding="utf-8") as fs,
    ):
        for oid, (o, s) in rows.items():
            fo.write(json.dumps({"id": oid, **o}) + "\n")
            fs.write(json.dumps({"id": oid, **s}) + "\n")
    mapping.write_text(
        json.dumps(m | {oid: oid_map for oid, oid_map in _MAP.items() if oid in rows}),
        encoding="utf-8",
    )


_MAP = {"t001": "devfolio:d1", "t002": "devfolio:d2", "t003": "devfolio:a1", "n001": "devfolio:e1"}


def test_judges_agreement_new_test_writes_its_own_file(env, capsys):
    dbp = _db(env / "r.db", ["d1", "d2", "a1", "e1"])
    gdir = cli_llm.GOLD_DIR
    rows = {
        "t001": (_judge("d1"), _judge("d1", students=None)),
        "t002": (_judge("d2"), _judge("d2")),
    }
    _lots(env / "juizes" / "teste3", "t", rows, cli_llm.OPUS_MAPPING)
    assert (
        _cli(
            "judges-agreement",
            "--db",
            dbp,
            "--dir",
            env / "juizes" / "teste3",
            "--new-test",
            "test3",
        )
        == 0
    )
    out = json.loads((gdir / "desacordos_d70.json").read_text(encoding="utf-8"))
    assert [(o["id"], o["field"]) for o in out] == [("devfolio:d1", "eligibility.students_ok")]
    assert not (gdir / "desacordos_d58.json").exists()
    assert "eligibility.min_age" in capsys.readouterr().out  # a tabela dos testes novos


def test_judges_agreement_prefix_n_is_still_d58_and_unknown_prefix_fails(env):
    dbp = _db(env / "r.db", ["e1"])
    rows = {"n001": (_judge("e1", fmt=None), _judge("e1"))}
    _lots(env / "juizes" / "teste2", "n", rows, cli_llm.OPUS_MAPPING)
    assert (
        _cli("judges-agreement", "--db", dbp, "--dir", env / "juizes" / "teste2", "--prefix", "n")
        == 0
    )
    out = json.loads((cli_llm.GOLD_DIR / "desacordos_d58.json").read_text(encoding="utf-8"))
    assert [o["field"] for o in out] == ["format.value"]
    assert (
        _cli("judges-agreement", "--db", dbp, "--dir", env / "juizes" / "teste2", "--prefix", "z")
        == 2
    )


def test_judges_agreement_without_prefix_is_still_d54(env):
    # Sem prefixo: os lotes k/v (D54/D55) e o ficheiro desacordos_d54.json, como antes.
    dbp = _db(env / "r.db", ["a1"])
    folder = env / "juizes" / "guia-v3"
    folder.mkdir(parents=True)
    cli_llm.OPUS_MAPPING.write_text(json.dumps({"v001": "devfolio:a1"}), encoding="utf-8")
    (folder / "v1.out.jsonl").write_text(
        json.dumps({"id": "v001", **_judge("a1")}) + "\n", encoding="utf-8"
    )
    (folder / "v1.son.jsonl").write_text(
        json.dumps({"id": "v001", **_judge("a1", fmt="in_person")}) + "\n", encoding="utf-8"
    )
    assert _cli("judges-agreement", "--db", dbp, "--dir", folder) == 0
    out = json.loads((cli_llm.GOLD_DIR / "desacordos_d54.json").read_text(encoding="utf-8"))
    assert [(o["id"], o["field"]) for o in out] == [("devfolio:a1", "format.value")]


def test_judges_merge_new_test3_adds_items_with_d70_labels(env):
    dbp = _db(env / "r.db", ["d1", "d2", "a1"])
    gdir = cli_llm.GOLD_DIR
    rows = {
        "t001": (_judge("d1"), _judge("d1", students=None)),
        "t002": (_judge("d2"), _judge("d2")),
        "t003": (_judge("a1", fmt=None), _judge("a1", fmt=None)),
    }
    _lots(env / "juizes" / "teste3", "t", rows, cli_llm.OPUS_MAPPING)
    (gdir / "decisoes_miguel_d70.json").write_text(
        json.dumps({"devfolio:d1": {"eligibility.students_ok": True}}), encoding="utf-8"
    )
    before = {g.key: g for g in gold.load(cli_llm.GOLD_PATH)}
    assert (
        _cli("judges-merge", "--db", dbp, "--dir", env / "juizes" / "teste3", "--new-test", "test3")
        == 0
    )
    after = {g.key: g for g in gold.load(cli_llm.GOLD_PATH)}
    d1, d2 = after[("devfolio", "d1")], after[("devfolio", "d2")]
    assert (d1.split, d1.adjudicated_by) == ("test3", "juizes-d70:opus+sonnet+miguel")
    assert (d2.split, d2.adjudicated_by) == ("test3", "juizes-d70:opus+sonnet")
    assert d1.labels["eligibility"]["students_ok"] is True
    # O a1 já está no gold (afinação): não entra outra vez nem muda.
    assert after[("devfolio", "a1")] == before[("devfolio", "a1")]
    assert len(after) == len(before) + 2
    assert (gdir / "gold.antes-teste3.jsonl").exists()
    assert not (gdir / "gold.antes-teste2.jsonl").exists()


def test_judges_merge_bare_new_test_is_still_test2(env):
    # O comando da D58 (`--prefix n --new-test`, sem valor) continua a dar o teste 2.
    dbp = _db(env / "r.db", ["e1"])
    _lots(
        env / "juizes" / "teste2", "n", {"n001": (_judge("e1"), _judge("e1"))}, cli_llm.OPUS_MAPPING
    )
    assert (
        _cli(
            "judges-merge",
            "--db",
            dbp,
            "--dir",
            env / "juizes" / "teste2",
            "--prefix",
            "n",
            "--new-test",
        )
        == 0
    )
    e1 = {g.key: g for g in gold.load(cli_llm.GOLD_PATH)}[("devfolio", "e1")]
    assert (e1.split, e1.adjudicated_by) == ("test2", "juizes-d58:opus+sonnet")
    assert (cli_llm.GOLD_DIR / "gold.antes-teste2.jsonl").exists()


# ── construção do teste ──────────────────────────────────────────────────────


def test_new_test_build_excludes_every_gold_split_and_uses_t_ids(env):
    dbp = _db(env / "r.db", [*SPLITS, "x1", "x2", "x3"])
    cli_llm.OPUS_MAPPING.write_text(json.dumps({"n001": "devfolio:b1"}), encoding="utf-8")
    lots = env / "juizes" / "teste3"
    assert (
        _cli(
            "new-test",
            "--db",
            dbp,
            "--split",
            "test3",
            "--build",
            lots,
            "--force",
            "--per-batch",
            "2",
        )
        == 0
    )
    listing = cli_llm.GOLD_DIR / "teste3.txt"
    assert listing.read_text(encoding="utf-8").split() == [
        "devfolio:x1",
        "devfolio:x2",
        "devfolio:x3",
    ]
    assert sorted(p.name for p in lots.iterdir()) == ["t1.jsonl", "t2.jsonl"]
    rows = [json.loads(ln) for ln in (lots / "t1.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["id"] for r in rows] == ["t001", "t002"]
    assert rows[0]["platform_format"] == "devfolio: online" and "text" in rows[0]
    mapping = json.loads(cli_llm.OPUS_MAPPING.read_text(encoding="utf-8"))
    assert mapping == {
        "n001": "devfolio:b1",
        "t001": "devfolio:x1",
        "t002": "devfolio:x2",
        "t003": "devfolio:x3",
    }
    # Construído uma vez, não se refaz (a lista é o teste).
    assert _cli("new-test", "--db", dbp, "--split", "test3", "--build", lots, "--force") == 1


def test_new_test_refuses_spent_tests_and_used_prefixes(env):
    dbp = _db(env / "r.db", ["x1"])
    cli_llm.OPUS_MAPPING.write_text(json.dumps({"n001": "devfolio:b1"}), encoding="utf-8")
    lots = env / "lotes"
    assert _cli("new-test", "--db", dbp, "--split", "test2", "--build", lots, "--force") == 1
    assert (
        _cli(
            "new-test",
            "--db",
            dbp,
            "--split",
            "test3",
            "--id-prefix",
            "n",
            "--build",
            lots,
            "--force",
        )
        == 1
    )
    assert not (cli_llm.GOLD_DIR / "teste3.txt").exists() and not lots.exists()


def test_test3_is_spent_after_its_measurement() -> None:
    # O test3 foi medido uma vez a 17/12/2026 (D70): passa a contar como afinação.
    assert gold.SPENT_TESTS == ("test2", "test3", "test4")
