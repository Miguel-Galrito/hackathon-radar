"""T7 (D63): os rejeitados pelo filtro do Go, a amostra para os juízes e a avaliação."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from radar import cli, db
from radar.evals import rejected as rj
from radar.evals.bakeoff import wilson
from tests.conftest import make_item


def add_rejected(path: Path, rows: list[tuple]) -> None:
    """Insere em `rejected` como o Go faz (sem o guarda do Python).
    Cada linha: (source, source_id, name, format, rule, excerpt)."""
    conn = sqlite3.connect(path)
    for source, sid, name, fmt, rule, excerpt in rows:
        conn.execute(
            """INSERT INTO rejected (source, source_id, name, url, format, rule, excerpt, run_id,
               first_seen_at, last_seen_at, changed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'r1', 't', 't', 't')""",
            (source, sid, name, f"https://x.test/{sid}", fmt, rule, excerpt),
        )
    conn.commit()
    conn.close()


def rej(i: int, source: str = "luma", fmt: str | None = "in_person") -> rj.Rejected:
    return rj.Rejected(
        source, f"e{i:03d}", f"Evento {i}", "u", fmt, "no_hack_term", f"texto {i}", "r1"
    )


def mark(rid: str, value: bool, kind: str, quote: str | None, doubt: str | None = None) -> dict:
    return {
        "id": rid,
        "is_hackathon": {"quote": quote, "value": value, "kind": kind},
        "doubt": doubt,
    }


# ── Tabela e leitura ─────────────────────────────────────────────────────────


def test_python_only_reads_rejected(seeded) -> None:
    path = seeded([make_item("a", source="luma")])
    add_rejected(path, [("luma", "x", "Torneio", "in_person", "no_hack_term", "Um torneio.")])
    conn = db.connect(path)
    assert conn.execute("SELECT count(*) FROM rejected").fetchone()[0] == 1
    for sql in (
        "UPDATE rejected SET name = 'y'",
        "DELETE FROM rejected",
        "INSERT INTO rejected (source, source_id, name, url, rule, run_id, first_seen_at, "
        "last_seen_at, changed_at) VALUES ('s', 'i', 'n', 'u', 'r', 'r', 't', 't', 't')",
    ):
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            conn.execute(sql)


def test_load_skips_items_accepted_in_another_run(seeded) -> None:
    path = seeded([make_item("a", source="luma")])
    add_rejected(
        path,
        [
            ("luma", "a", "Aceite noutro run", None, "no_hack_term", ""),
            ("unstop", "2", "Quiz", "remote", "not_hackathon_type", "Um quiz."),
            ("luma", "b", "Torneio", "in_person", "no_hack_term", "Um torneio."),
        ],
    )
    items = rj.load(db.connect(path))
    assert [it.key for it in items] == ["luma:b", "unstop:2"]
    assert items[1].rule == "not_hackathon_type" and items[1].format == "remote"
    assert rj.population(items) == {"luma": 1, "unstop": 1}


# ── Amostra e lotes ──────────────────────────────────────────────────────────


def test_sample_all_when_small_and_deterministic() -> None:
    items = [rej(i) for i in range(30)]
    a, b = rj.sample(items), rj.sample(list(reversed(items)))
    assert a == b  # a mesma semente dá a mesma ordem, venha a lista como vier
    assert sorted(x.key for x in a) == sorted(x.key for x in items)
    assert [x.key for x in a] != sorted(x.key for x in items)  # baralhada


def test_sample_draws_n_with_the_seed() -> None:
    items = [rej(i) for i in range(500)]
    a = rj.sample(items, n=200)
    assert len(a) == 200 and len({x.key for x in a}) == 200
    assert a == rj.sample(items, n=200)
    assert a != rj.sample(items, n=200, seed=64)


def test_batches_format_and_mapping() -> None:
    items = [rej(i) for i in range(60)] + [rej(99, source="unstop", fmt=None)]
    lots, mapping = rj.batches(items)
    assert [len(lot) for lot in lots] == [25, 25, 11]
    first = lots[0][0]
    assert list(first) == ["id", "name", "platform_format", "text"]
    assert first == {"id": "r001", "name": "Evento 0", "platform_format": "luma: presencial",
                     "text": "texto 0"}  # fmt: skip
    assert lots[2][-1]["platform_format"] == "unstop: não diz"
    assert mapping["r001"] == "luma:e000" and mapping["r061"] == "unstop:e099"


def test_write_batches_refuses_after_marks(tmp_path: Path) -> None:
    lots, mapping = rj.batches([rej(i) for i in range(30)])
    paths = rj.write_batches(tmp_path, lots, mapping)
    assert [p.name for p in paths] == ["r1.jsonl", "r2.jsonl"]
    assert json.loads((tmp_path / "mapa.json").read_text(encoding="utf-8"))["r030"] == "luma:e029"
    assert rj.read_jsonl(tmp_path / "r2.jsonl")[-1]["id"] == "r030"
    (tmp_path / "r1.out.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(FileExistsError):
        rj.write_batches(tmp_path, lots, mapping)


# ── Verificador ──────────────────────────────────────────────────────────────

LOT = [
    {"id": "r001", "name": "Build Day", "platform_format": "luma: presencial",
     "text": "Build Day\nTeams build a prototype in 8 hours and pitch it to judges."},
    {"id": "r002", "name": "AI Meetup", "platform_format": "luma: presencial",
     "text": "Monthly meetup with talks about AI."},
    {"id": "r003", "name": "Evento sem texto", "platform_format": "unstop: online", "text": ""},
]  # fmt: skip


def test_check_accepts_valid_marks() -> None:
    marks = [
        mark("r001", True, "hackathon", "Teams build a prototype in 8 hours and pitch it"),
        mark("r002", False, "meetup", "**Monthly meetup** with talks"),  # o Markdown não conta
        mark("r003", False, "other", None, doubt="Sem texto: decidi pelo nome."),
    ]
    assert rj.check(LOT, marks) == []


@pytest.mark.parametrize(
    ("bad", "msg"),
    [
        (mark("r001", True, "meetup", "Teams build a prototype"), "não bate com kind"),
        (mark("r001", True, "jam", "Teams build a prototype"), "não é um de"),
        (mark("r001", "sim", "hackathon", "Teams build a prototype"), "true ou false"),
        (mark("r001", True, "hackathon", None), "falta a quote"),
        (mark("r001", True, "hackathon", "Teams hack all night"), "não encontrada"),
        (mark("r001", True, "hackathon", "Build Day\nTeams build"), "várias linhas"),
        (
            {
                "id": "r001",
                "is_hackathon": {"value": True, "kind": "hackathon", "quote": "Teams"},
                "doubt": None,
            },
            "is_hackathon com chaves",
        ),  # fmt: skip
        ({"id": "r001", "doubt": None, "is_hackathon": {}}, "chaves"),
    ],
)
def test_check_finds_problems(bad: dict, msg: str) -> None:
    marks = [bad, mark("r002", False, "meetup", "Monthly meetup"),
             mark("r003", False, "other", None, doubt="Sem texto.")]  # fmt: skip
    probs = rj.check(LOT, marks)
    assert len(probs) == 1 and msg in probs[0]


def test_check_order_and_empty_text_needs_doubt() -> None:
    marks = [mark("r002", False, "meetup", "Monthly meetup"),
             mark("r001", True, "hackathon", "Teams build a prototype"),
             mark("r003", False, "other", None)]  # fmt: skip
    probs = rj.check(LOT, marks)
    assert probs[0] == "os ids ou a ordem não batem com o lote"
    assert any("o doubt diz porquê" in p for p in probs)


# ── Avaliação ────────────────────────────────────────────────────────────────


def _judged(n: int) -> tuple[dict, dict, dict, dict]:
    lots = {f"r{i:03d}": {"id": f"r{i:03d}", "name": f"E{i}", "text": "t"} for i in range(1, n + 1)}
    mapping = {i: ("unstop" if int(i[1:]) > 6 else "luma") + f":{i}" for i in lots}
    return lots, mapping, {}, {}


def test_evaluate_hand_computed() -> None:
    # 10 itens: concordam em 8 (2 hackathons, 6 não), discordam em 2 (r009, r010).
    # O Miguel decide r009 = true; r010 fica por decidir.
    lots, mapping, opus, son = _judged(10)
    truth = {"r001": True, "r002": True}
    for i in lots:
        v = truth.get(i, False)
        k = "hackathon" if v else "meetup"
        opus[i] = mark(i, v, k, "q")
        son[i] = mark(i, v, k if i != "r003" else "workshop", "q")
    opus["r009"], son["r009"] = (
        mark("r009", True, "hackathon", "q"),
        mark("r009", False, "other", "q"),
    )
    opus["r010"], son["r010"] = (
        mark("r010", False, "other", "q"),
        mark("r010", True, "hackathon", "q"),
    )
    rules = {mapping[i]: "no_hack_term" for i in lots}
    rep = rj.evaluate(lots, opus, son, mapping, rules, decisions={"r009": True},
                      population={"luma": 120, "unstop": 40})  # fmt: skip

    a = rep.agreement
    assert (a.n, a.agree) == (10, 8)
    # Opus: 3 true, 7 false; Sonnet: 3 true, 7 false. po = .8; pe = .3*.3 + .7*.7 = .58
    assert a.kappa == pytest.approx((0.8 - 0.58) / (1 - 0.58))
    assert rep.kind_agree == 7  # r003 (meetup × workshop) e os 2 desacordos
    o = rep.overall
    assert (o.n, o.hackathons, o.decided, o.undecided) == (10, 3, 9, 1)
    assert o.rate == pytest.approx(3 / 9) and o.wilson == wilson(3, 9)
    assert o.bounds == (pytest.approx(0.3), pytest.approx(0.4))
    luma, unstop = rep.by_group["fonte=luma"], rep.by_group["fonte=unstop"]
    assert (luma.n, luma.hackathons, unstop.n, unstop.hackathons, unstop.undecided) == (
        6,
        2,
        4,
        1,
        1,
    )
    assert rep.by_group["regra=no_hack_term"].n == 10
    assert [h["id"] for h in rep.hackathons] == ["r001", "r002", "r009"]
    assert [d["id"] for d in rep.disagreements] == ["r009", "r010"]
    assert rep.disagreements[0]["decided"] is True and rep.disagreements[1]["decided"] is None

    md = rj.render(rep)
    assert "| 8/10 (80%) |" in md
    assert "| todos | 10 | 3/9 | 33% [" in md and "| 1 | 30%–40% | 160 (≈ 53 [" in md
    assert "| fonte=luma | 6 | 2/6 | 33% [" in md


def test_evaluate_skips_items_without_both_marks() -> None:
    lots, mapping, opus, son = _judged(3)
    for i in ("r001", "r002"):
        opus[i] = son[i] = mark(i, False, "meetup", "q")
    opus["r003"] = mark("r003", True, "hackathon", "q")
    rep = rj.evaluate(lots, opus, son, mapping)
    assert rep.agreement.n == 2 and rep.overall.hackathons == 0 and rep.overall.rate == 0


# ── Comandos ─────────────────────────────────────────────────────────────────


def test_cli_build_check_eval(seeded, tmp_path: Path, capsys) -> None:
    path = seeded([make_item("a", source="luma")])
    add_rejected(path, [
        ("luma", "b", "Build Day", "in_person", "no_hack_term", LOT[0]["text"]),
        ("luma", "c", "AI Meetup", "in_person", "no_hack_term", LOT[1]["text"]),
    ])  # fmt: skip
    out = tmp_path / "lotes"
    assert cli.main(["rejected-build", "--db", str(path), "--dir", str(out)]) == 0
    lot = rj.read_jsonl(out / "r1.jsonl")
    mapping = json.loads((out / "mapa.json").read_text(encoding="utf-8"))
    assert sorted(mapping.values()) == ["luma:b", "luma:c"] and len(lot) == 2

    def answer(r: dict) -> dict:
        if r["name"] == "Build Day":
            return mark(r["id"], True, "hackathon", "Teams build a prototype in 8 hours")
        return mark(r["id"], False, "meetup", "Monthly meetup with talks about AI.")

    for suffix in ("out", "son"):
        lines = "".join(json.dumps(answer(r)) + "\n" for r in lot)
        (out / f"r1.{suffix}.jsonl").write_text(lines, encoding="utf-8")
        assert cli.main(["rejected-check", "r1", suffix, "--dir", str(out)]) == 0
    assert "2 itens; 0 problemas" in capsys.readouterr().out

    report = tmp_path / "rel.md"
    args = ["rejected-eval", "--dir", str(out), "--db", str(path), "--report", str(report)]
    assert cli.main(args) == 0
    md = report.read_text(encoding="utf-8")
    assert "| 2/2 (100%) |" in md and "| todos | 2 | 1/2 | 50% [" in md
    assert "| regra=no_hack_term | 2 | 1/2 |" in md
    assert json.loads((out / "desacordos.json").read_text(encoding="utf-8")) == []
    # Com marcações, a amostra não se refaz.
    assert cli.main(["rejected-build", "--db", str(path), "--dir", str(out)]) == 1
