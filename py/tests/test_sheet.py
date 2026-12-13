from datetime import date

from radar import db, rank
from radar.publish import sheet
from tests.conftest import NOW, make_item

TODAY = date(2026, 12, 8)


def row(link: str, rank_value: object = 1, status: str = "Aberto") -> list[object]:
    r: list[object] = [""] * sheet.N_CODE_COLS
    r[0], r[1], r[sheet.COL_LINK], r[sheet.COL_STATUS] = rank_value, "X", link, status
    return r


def existing_sheet(*rows: list[str]) -> list[list[str]]:
    return [list(sheet.HEADERS), *rows]


def full(link: str, u: str = "", v: str = "", a: str = "1", t: str = "Aberto") -> list[str]:
    r = [""] * sheet.N_COLS
    r[0], r[sheet.COL_LINK], r[sheet.COL_STATUS] = a, link, t
    r[sheet.COL_DECISION], r[sheet.COL_NOTES] = u, v
    return r


def ranges(plan: sheet.SyncPlan) -> list[str]:
    return [rng for rng, _ in plan.updates]


def test_plan_updates_in_place_and_appends() -> None:
    ex = existing_sheet(full("https://a.org/x", u="Vou", v="nota"))
    plan = sheet.plan_sync(ex, [(row("https://a.org/x/"), True), (row("https://b.org"), True)],
                           TODAY)  # fmt: skip
    assert ranges(plan) == ["A1:V1", "A2:T2", "A3:T3"]
    assert (plan.updated, plan.appended, plan.total_rows, plan.ranked_rows) == (1, 1, 3, 2)


def test_plan_never_writes_u_or_v_below_header() -> None:
    ex = existing_sheet(full("https://a.org", u="Não vou"), full("https://gone.org", v="x"))
    plan = sheet.plan_sync(ex, [(row("https://a.org"), True)], TODAY)
    for rng, values in plan.updates[1:]:
        assert rng[0] in "AT" and not rng.startswith(("U", "V"))
        assert all(len(v) <= sheet.N_CODE_COLS for v in values)


def test_plan_marks_missing_rows_without_deleting() -> None:
    ex = existing_sheet(full("https://gone.org"))
    plan = sheet.plan_sync(ex, [], TODAY)
    assert ("A2", [["—"]]) in plan.updates
    assert ("T2", [["Já não listado (8 dez)"]]) in plan.updates
    assert plan.orphaned == 1 and plan.total_rows == 2


def test_plan_orphan_is_written_once() -> None:
    ex = existing_sheet(full("https://gone.org", a="—", t="Já não listado (1 dez)"))
    plan = sheet.plan_sync(ex, [], TODAY)
    assert ranges(plan) == ["A1:V1"]


def test_plan_skips_new_rows_that_are_not_appendable() -> None:
    ex = existing_sheet(full("https://far-but-known.org"))
    rows = [
        (row("https://far-but-known.org", "—"), False),
        (row("https://far-new.org", "—"), False),
    ]
    plan = sheet.plan_sync(ex, rows, TODAY)
    assert ranges(plan) == ["A1:V1", "A2:T2"]  # a conhecida atualiza; a nova não entra


def test_header_has_date() -> None:
    plan = sheet.plan_sync([], [], TODAY)
    header = plan.updates[0][1][0]
    assert header[sheet.COL_STATUS] == "Estado (8 dez)"
    assert header[sheet.COL_DECISION] == "Decisão do Miguel"


def test_read_decisions() -> None:
    ex = existing_sheet(full("https://a.org", u="Vou"), full("https://b.org"), ["só A"])
    assert sheet.read_decisions(ex) == {"a.org": ("Vou", "")}


def test_store_decisions_only_on_change(seeded) -> None:
    it = make_item("a", url="https://a.org")
    conn = db.connect(seeded([it]))
    url_to_key = {"a.org": it.key}
    assert sheet.store_decisions(conn, {"a.org": ("Vou", "")}, url_to_key, NOW) == 1
    assert sheet.store_decisions(conn, {"a.org": ("Vou", "")}, url_to_key, NOW) == 0
    assert sheet.store_decisions(conn, {"a.org": ("Vou", "levar a equipa")}, url_to_key, NOW) == 1
    # apagar a decisão na Sheet também fica registado
    assert sheet.store_decisions(conn, {}, url_to_key, NOW) == 1
    assert rank.latest_decisions(conn) == {}


def test_safe_text_blocks_formulas() -> None:
    assert sheet.safe_text('=HYPERLINK("x")') == '\'=HYPERLINK("x")'
    assert sheet.safe_text("+351 Hack") == "'+351 Hack"
    assert sheet.safe_text("Hack\nLisboa") == "Hack Lisboa"


def test_build_row(personal, rates) -> None:
    it = make_item("a", name="=Hack", organizers=("Meta",), prize_total=1000,
                   prize_currency="USD", participants=50, team_min=1, team_max=4,
                   registration_deadline="2026-12-20T23:00:00Z")  # fmt: skip
    [r] = rank.rank_items([it], rank.Context(profile=personal, rates=rates, now=NOW))
    values = sheet.build_row(r, TODAY)
    assert len(values) == sheet.N_CODE_COLS
    assert values[0] == 1 and values[1] == "'=Hack"
    assert values[3] == "Remoto" and values[4] == "Online"
    assert values[9].startswith("=IFERROR(INDEX(F:F,ROW())")
    assert values[10] == "'20 dez 2026"
    assert values[13] == "1–4" and values[14] == 5
    assert "NOVO" not in values[17] and "≈ 922 €" in values[17]  # o NOVO vem do plan_sync
    assert values[19] == "Aberto"


def test_status_texts(personal, rates) -> None:
    soon = make_item("s", ends_at="2026-12-09T22:00:00Z")
    [r] = rank.rank_items([soon], rank.Context(profile=personal, rates=rates, now=NOW))
    assert sheet.status_text(r) == "Fecha amanhã"


def test_format_requests_grey_rows_and_filter() -> None:
    plan = sheet.SyncPlan(total_rows=5, ranked_rows=2)
    reqs = sheet.format_requests(7, plan)
    kinds = [next(iter(r)) for r in reqs]
    assert kinds[-2:] == ["clearBasicFilter", "setBasicFilter"]
    assert "sortRange" in kinds and "setDataValidation" in kinds
    greys = [
        r["repeatCell"]["range"]
        for r in reqs
        if "repeatCell" in r
        and r["repeatCell"]["cell"]["userEnteredFormat"]
        .get("textFormat", {})
        .get("foregroundColor", {})
        .get("red")
        == 0.55
    ]
    assert greys == [
        {"sheetId": 7, "startRowIndex": 3, "endRowIndex": 5, "startColumnIndex": 0,
         "endColumnIndex": 22}
    ]  # fmt: skip


class FakeSheet:
    sheet_id = 0

    def __init__(self, values):
        self.values = values
        self.writes = []
        self.requests = []

    def read(self):
        return self.values

    def ensure_size(self, rows, cols):
        pass

    def write(self, updates):
        self.writes.extend(updates)

    def format(self, requests):
        self.requests.extend(requests)


def test_sync_with_fake_backend(personal, rates) -> None:
    items = [make_item("a", prize_total=1000, prize_currency="USD", participants=50),
             make_item("far", format="in_person", location="Pune", country_code="IN")]  # fmt: skip
    ranked = rank.rank_items(items, rank.Context(profile=personal, rates=rates, now=NOW))
    fake = FakeSheet(existing_sheet(full("https://example.org/a", u="Talvez")))
    plan = sheet.sync(fake, sheet.sheet_rows(ranked, TODAY), TODAY)
    assert (plan.updated, plan.appended) == (1, 0)  # "far" não é elegível e não entra
    assert [rng for rng, _ in fake.writes] == ["A1:V1", "A2:T2"]
    assert fake.requests


def notes_of(plan: sheet.SyncPlan, rng: str) -> str:
    return next(v[0][sheet.COL_NOTES_CODE] for r, v in plan.updates if r == rng)


def test_new_tag_on_append_and_kept_for_a_week() -> None:
    r = row("https://n.org")
    r[sheet.COL_NOTES_CODE] = "Fonte: Luma."
    plan = sheet.plan_sync(existing_sheet(), [(r, True)], TODAY)
    assert notes_of(plan, "A2:T2") == "NOVO (8 dez). Fonte: Luma."

    old = full("https://n.org")
    old[sheet.COL_NOTES_CODE] = "NOVO (2 dez). Fonte: Luma."
    plan = sheet.plan_sync(existing_sheet(old), [(r, True)], TODAY)
    assert notes_of(plan, "A2:T2") == "NOVO (2 dez). Fonte: Luma."

    old[sheet.COL_NOTES_CODE] = "NOVO (1 dez). Fonte: Luma."  # 7 dias: já não é novo
    plan = sheet.plan_sync(existing_sheet(old), [(r, True)], TODAY)
    assert notes_of(plan, "A2:T2") == "Fonte: Luma."


def test_new_tag_across_new_year() -> None:
    r = row("https://n.org")
    r[sheet.COL_NOTES_CODE] = "x"
    old = full("https://n.org")
    old[sheet.COL_NOTES_CODE] = "NOVO (30 dez). x"
    plan = sheet.plan_sync(existing_sheet(old), [(r, True)], date(2027, 1, 3))
    assert notes_of(plan, "A2:T2") == "NOVO (30 dez). x"


# ── Trilhas (T11, D68): uma linha por trilha ──────────────────────────────────


def _nova(personal, rates):
    from radar.enrich.schema import Extraction

    it = make_item("nova", name="Nova AI Night", format="in_person", location="Carcavelos",
                   country_code="PT", url="https://luma.com/nova", team_min=1, team_max=4,
                   starts_at="2026-12-20T12:00:00Z", ends_at="2026-12-20T22:00:00Z")  # fmt: skip
    ex = Extraction.model_validate(
        {
            "tracks": {
                "items": [
                    {"name": "Builder", "team_max": 4, "hours": 10, "what": "Constrói uma app.",
                     "quote": "Builder · 12:00–22:00"},
                    {"name": "Hacker", "team_min": 1, "team_max": 3, "hours": 3,
                     "what": "Ataca as apps dos outros, sem construir.",
                     "quote": "Hacker · 19:00–22:00"},
                ]
            }
        }
    )  # fmt: skip
    [r] = rank.rank_items([it], rank.Context(profile=personal, rates=rates, now=NOW))
    return r, ex


def test_row_key_keeps_only_track_fragments() -> None:
    assert sheet.row_key("https://luma.com/nova#trilha-hacker") == "luma.com/nova#trilha-hacker"
    assert sheet.row_key("https://www.luma.com/nova/#top") == "luma.com/nova"
    assert sheet.row_key("https://luma.com/nova") == sheet.url_key("https://luma.com/nova")


def test_track_rows_one_row_per_track(personal, rates) -> None:
    r, ex = _nova(personal, rates)
    base = sheet.build_row(r, TODAY)
    rows = sheet.track_rows(r, ex.tracks.items, TODAY)
    assert len(rows) == 2 and all(len(v) == sheet.N_CODE_COLS for v in rows)
    b, h = rows
    assert b[1] == "Nova AI Night — Builder" and h[1] == "Nova AI Night — Hacker"
    assert b[0] == h[0] == base[0]  # o Rank é do evento
    assert (b[12], h[12]) == ("~10 h (trilha)", "~3 h (trilha)")
    assert (b[13], h[13]) == ("até 4", "1–3")
    assert h[16] == "Ataca as apps dos outros, sem construir."
    assert h[17].startswith("Trilha 2 de 2 (Builder, Hacker); o Rank é do evento.")
    assert b[sheet.COL_LINK] == "https://luma.com/nova"
    assert h[sheet.COL_LINK] == "https://luma.com/nova#trilha-hacker"
    # Só as colunas da trilha mudam; o resto é a linha do evento.
    same = [i for i in range(sheet.N_CODE_COLS) if i not in (1, 12, 13, 16, 17, sheet.COL_LINK)]
    assert all(h[i] == base[i] for i in same)


def test_one_track_or_none_keeps_the_event_row(personal, rates) -> None:
    r, ex = _nova(personal, rates)
    base = sheet.build_row(r, TODAY)
    assert sheet.track_rows(r, ex.tracks.items[:1], TODAY) == [base]
    assert sheet.track_rows(r, [], TODAY) == [base]


def test_tracks_update_in_place_and_append(personal, rates) -> None:
    r, ex = _nova(personal, rates)
    rows = sheet.sheet_rows([r], TODAY, {r.item.key: ex})
    assert len(rows) == 2 and all(can for _, can in rows)
    # A linha do evento já existia, com a decisão do Miguel: a 1.ª trilha fica nela.
    plan = sheet.plan_sync(existing_sheet(full("https://luma.com/nova", u="Vou")), rows, TODAY)
    assert ranges(plan) == ["A1:V1", "A2:T2", "A3:T3"]
    assert (plan.updated, plan.appended, plan.ranked_rows) == (1, 1, 2)
    # No sync seguinte, as duas linhas atualizam-se no sítio e nada fica "Já não listado".
    ex2 = existing_sheet(full("https://luma.com/nova", u="Vou"),
                         full("https://luma.com/nova#trilha-hacker"))  # fmt: skip
    plan = sheet.plan_sync(ex2, rows, TODAY)
    assert (plan.updated, plan.appended, plan.orphaned) == (2, 0, 0)
    # Sem as extrações (ou com uma só trilha), volta a ser uma linha, e a da trilha fica órfã.
    plan = sheet.plan_sync(ex2, sheet.sheet_rows([r], TODAY), TODAY)
    assert (plan.updated, plan.orphaned) == (1, 1)


def test_read_decisions_joins_the_tracks_of_an_event() -> None:
    ex = existing_sheet(
        full("https://luma.com/nova", u="Não vou", v="o Builder é longo"),
        full("https://luma.com/nova#trilha-hacker", u="Vou", v="só à noite"),
        full("https://b.org#trilha-x", u="Não vou"),
        full("https://b.org", u="Não vou"),
    )
    got = sheet.read_decisions(ex)
    # Uma trilha que se quer fazer ganha a uma recusa de outra trilha do mesmo evento.
    assert got["luma.com/nova"] == ("Vou", "o Builder é longo | só à noite")
    assert got["b.org"] == ("Não vou", "")
