"""Sync da Google Sheet: o código escreve A–T e lê de volta U e V.

- **A–T** são do código: reescrevem-se em cada sync.
- **U ("Decisão do Miguel") e V ("Notas do Miguel")** são só do Miguel. O código
  nunca escreve nessas células (só o cabeçalho e a validação da coluna U); lê-as
  e guarda as mudanças na tabela `decisions`.
- A chave de cada linha é o link (coluna S). As linhas que já existem atualizam-se
  no sítio; as novas entram no fim; no fim, um `sortRange` pela coluna A arruma
  tudo, e as colunas U e V viajam com a linha.
- **Nunca se apagam linhas.** Um item que deixa de aparecer fica com Rank "—" e
  Estado "Já não listado (dd mmm)".
- Durante as 2 semanas em paralelo com a tarefa semanal (Fase 2), o código
  escreve no separador "Radar" e a tarefa no "Hackathons".
- **Trilhas (T11, D68):** um evento com ≥ 2 trilhas na extração adotada (ex.: Builder
  e Hacker no Nova AI Night) passa a uma linha por trilha. A 1.ª trilha fica com o link
  do evento (a linha que já existia atualiza-se no sítio, com U e V); as outras ganham
  `#trilha-<nome>` no link, que é a sua chave. O Rank é do evento: as trilhas partilham-no.

A lógica (o que escrever e onde) está em `plan_sync`, que é pura e testável. O
acesso à Google Sheet está em `GSheet`, com uma conta de serviço cujo JSON vem
de uma variável de ambiente (GitHub Secrets), nunca de um ficheiro do repo.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlsplit

from radar.rank import DECLINE_WORDS, Ranked
from radar.text import MONTHS_PT, fmt_day, fmt_span, fold, local_day, parse_when, url_key

if TYPE_CHECKING:
    from radar.enrich.schema import Extraction, Track

DEFAULT_TAB = "Radar"

SheetRow = tuple[list[object], bool]  # (colunas A–T, pode entrar como linha nova)

HEADERS = [
    "Rank ROI",
    "Hackathon",
    "Organizador",
    "Formato",
    "Local",
    "Prémios (total)",
    "Moeda",
    "Nº prémios em dinheiro",
    "Inscritos",
    "Prémio por inscrito",
    "Inscrições até",
    "Submissão / evento",
    "Horas de trabalho (estimativa)",
    "Tamanho da equipa",
    "Peso no CV (1-5)",
    "Temas",
    "Como funciona",
    "Notas",
    "Link",
    "Estado",  # recebe a data: "Estado (8 dez)"
    "Decisão do Miguel",
    "Notas do Miguel",
]
N_CODE_COLS = 20  # A–T
N_COLS = 22  # A–V
COL_LINK = 18  # S
COL_STATUS = 19  # T
COL_DECISION = 20  # U
COL_NOTES = 21  # V

DECISION_CHOICES = ["Vou", "Talvez", "Inscrito", "Submetido", "Não vou"]
NEW_DAYS = 7  # "NOVO (8 dez)." nas notas durante uma semana
COL_NOTES_CODE = 17  # R
_NEW_TAG = re.compile(r"^NOVO \((\d{1,2}) (\w{3})\)\. ?")

_FORMAT_PT = {"remote": "Remoto", "in_person": "Presencial", "hybrid": "Híbrido"}
_SOURCE_PT = {
    "devfolio": "Devfolio",
    "unstop": "Unstop",
    "mlh": "MLH",
    "hackclub": "Hack Club",
    "luma": "Luma",
    "hackathonmaxxing": "hackathonmaxxing",
    "tecnico": "Técnico",
    "zindi": "Zindi",
    "hackster": "Hackster",
    "topcoder": "Topcoder",
}
_HOW = {
    "ml_competition": "Competição de ML com leaderboard.",
    "hackster": "Concurso de projeto (hardware) com júri.",
}

# Uma célula que comece por um destes caracteres seria lida como fórmula.
_FORMULA_START = ("=", "+", "-", "@")


def safe_text(s: str | None) -> str:
    """Texto vindo das fontes, sem risco de virar fórmula (formula injection)."""
    if not s:
        return ""
    s = str(s).replace("\n", " ").strip()
    return "'" + s if s.startswith(_FORMULA_START) else s


def col_letter(i: int) -> str:
    return chr(ord("A") + i)


TRACK_FRAGMENT = "trilha-"


def row_key(link: str) -> str:
    """A chave de uma linha: o `url_key` do link e, nas trilhas 2, 3…, o fragmento
    `#trilha-…` (o `url_key` tira os fragmentos, e as trilhas precisam de chaves suas)."""
    k = url_key(link)
    frag = urlsplit(str(link).strip()).fragment
    return f"{k}#{frag}" if frag.startswith(TRACK_FRAGMENT) else k


def _team_text(tmin: int | None, tmax: int | None) -> str:
    if tmin and tmax:
        return f"{tmin}–{tmax}" if tmin != tmax else str(tmax)
    if tmax:
        return f"até {tmax}"
    return "Não verificado"


def _local(r: Ranked, fmt: str | None) -> str:
    it = r.item
    if fmt == "remote":
        return "Online"
    return (
        safe_text(it.location)
        or (safe_text(r.llm_format[1]) if r.llm_format and r.llm_format[1] else "")
        or ("Portugal" if it.country_code == "PT" else "")
    )


def _money(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def status_text(r: Ranked) -> str:
    """O texto da coluna T, com o vocabulário da pesquisa manual."""
    s = r.status
    if s == "open":
        return "Aberto"
    if s == "closing":
        if r.days_left == 0:
            return "Fecha hoje"
        return "Fecha amanhã" if r.days_left == 1 else f"Fecha em {r.days_left} dias"
    if s == "closed":
        return "Fechado"
    if s == "past":
        return "Já passou"
    if s == "ineligible" and r.reason_kind == "extra":
        return f"Extra: {r.reason}"
    if s == "ineligible":
        return f"Não elegível ({r.reason})"
    if s == "unavailable":
        return f"Não vais ({r.reason})"
    if s == "declined":
        return "Não vais (decisão)"
    if s == "duplicate":
        return f"Duplicado ({r.reason})"
    return s


def build_row(r: Ranked, today: date) -> list[object]:
    """As colunas A–T de um item."""
    it = r.item
    start = parse_when(it.starts_at)
    end = parse_when(it.ends_at, end=True)
    reg = parse_when(it.registration_deadline, end=True)
    sub = parse_when(it.submission_deadline, end=True)

    fmt = it.format or (r.llm_format[0] if r.llm_format else None)
    local = _local(r, fmt)

    prize = it.prize_total if it.prize_total and it.prize_total > 0 else ""
    participants = it.participants if it.participants and it.participants > 0 else ""
    per_head = '=IFERROR(INDEX(F:F,ROW())/INDEX(I:I,ROW()),"—")' if prize and participants else "—"

    reg_txt = "'" + fmt_day(local_day(reg)) if reg else "'—"
    if it.format in ("in_person", "hybrid") and start:
        when = fmt_span(local_day(start), local_day(end) if end else None)
    elif sub or end:
        a = fmt_day(local_day(start)) if start else None
        b = fmt_day(local_day(sub or end))  # type: ignore[arg-type]
        when = f"Submeter entre {a} e {b}" if a else f"Submeter até {b}"
    elif start:
        when = fmt_day(local_day(start))
    else:
        when = "—"

    hours = f"~{r.hours:g} h ({r.hours_basis})" if r.hours else ""
    tmin, tmax = it.team_min, it.team_max
    if tmin is None and tmax is None and r.llm_team:
        tmin, tmax = r.llm_team
    team = _team_text(tmin, tmax)

    notes: list[str] = list(r.notes)
    if r.participants_imputed and r.status in ("open", "closing"):
        notes.append(f"Inscritos desconhecidos: usei {r.participants_eff} (mediana).")
    if it.prize_total and it.prize_currency and it.prize_currency != "EUR" and r.prize_eur:
        notes.append(f"≈ {r.prize_eur:,.0f} €.".replace(",", " "))
    notes.append(f"Fonte: {_SOURCE_PT.get(it.source, it.source)}.")

    cash = [p for p in r.llm_prizes if p[3] and p[2]]
    if cash:
        top = ", ".join(f"{safe_text(p[0])} {_money(p[1])} {p[2]}" for p in cash[:3])
        more = f" (+{len(cash) - 3})" if len(cash) > 3 else ""
        notes.insert(0, f"Prémios: {top}{more}.")
    if r.llm_sponsors:
        notes.insert(0, f"Patrocínio: {safe_text(', '.join(r.llm_sponsors[:5]))}.")
    how = safe_text(r.llm_summary) or _HOW.get(it.kind) or _HOW.get(it.source) or ""
    if r.llm_platform:
        notes.insert(0, f"Plataforma obrigatória: {r.llm_platform}.")
    return [
        r.rank if r.rank is not None else "—",
        safe_text(it.name),
        safe_text(", ".join(it.organizers)),
        _FORMAT_PT.get(fmt or "", "—"),
        local,
        prize,
        (it.prize_currency or "") if prize else "",
        it.prize_cash_count or (len(cash) if cash else ""),
        participants,
        per_head,
        reg_txt,
        "'" + when,
        hours,
        team,
        r.cv,
        safe_text(", ".join(it.themes[:5])),
        how,
        " ".join(notes),
        it.url,
        status_text(r),
    ]


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40]


def track_rows(r: Ranked, tracks: Sequence[Track], today: date) -> list[list[object]]:
    """As linhas A–T de um item: uma só, ou uma por trilha quando há ≥ 2 (T11, D68).

    Cada trilha herda a linha do evento e muda só o que é seu: o nome (B), o formato e o
    local (D, E) se a trilha tiver formato próprio, as horas (M), a equipa (N), o que se
    faz (Q), uma nota a dizer que é a trilha i de n (R) e o link (S). A 1.ª trilha fica
    com o link do evento; as outras com `#trilha-<nome>`."""
    base = build_row(r, today)
    if len(tracks) < 2:
        return [base]
    names = safe_text(", ".join(t.name for t in tracks))
    url = r.item.url.split("#", 1)[0]
    used: set[str] = set()
    rows = []
    for i, t in enumerate(tracks):
        v = list(base)
        v[1] = safe_text(f"{r.item.name} — {t.name}")
        if t.format:
            v[3], v[4] = _FORMAT_PT[t.format], _local(r, t.format)
        if t.hours:
            v[12] = f"~{t.hours:g} h (trilha)"
        if t.team_min or t.team_max:
            v[13] = _team_text(t.team_min, t.team_max)
        if t.what:
            v[16] = safe_text(t.what)
        v[17] = f"Trilha {i + 1} de {len(tracks)} ({names}); o Rank é do evento. {base[17]}"
        if i == 0:
            v[COL_LINK] = r.item.url
        else:
            slug = _slug(t.name) or str(i + 1)
            if slug in used:
                slug = f"{slug}-{i + 1}"
            used.add(slug)
            v[COL_LINK] = f"{url}#{TRACK_FRAGMENT}{slug}"
        rows.append(v)
    return rows


# ── Plano do sync (puro) ─────────────────────────────────────────────────────


@dataclass
class SyncPlan:
    updates: list[tuple[str, list[list[object]]]] = field(default_factory=list)
    updated: int = 0
    appended: int = 0
    orphaned: int = 0
    total_rows: int = 1  # com o cabeçalho
    ranked_rows: int = 0  # linhas com Rank numérico (ficam no topo depois do sort)


def plan_sync(existing: Sequence[Sequence[str]], rows: Sequence[SheetRow], today: date) -> SyncPlan:
    """Decide que células escrever. Nunca escreve nas colunas U e V (exceto o cabeçalho).

    Uma linha que já está na Sheet atualiza-se sempre. Uma linha nova só entra
    se `appendable` (ver `sheet_rows`).
    """
    plan = SyncPlan()
    header = list(HEADERS)
    header[COL_STATUS] = f"Estado ({fmt_day(today, year=False)})"
    plan.updates.append(("A1:V1", [header]))

    index: dict[str, int] = {}
    for i, row in enumerate(existing[1:], start=2):
        link = row[COL_LINK] if len(row) > COL_LINK else ""
        if link and row_key(link) not in index:
            index[row_key(link)] = i

    next_row = max(len(existing), 1) + 1
    seen: set[str] = set()
    for row, appendable in rows:
        k = row_key(str(row[COL_LINK]))
        if k in seen:
            continue
        seen.add(k)
        if k in index:
            r = index[k]
            plan.updated += 1
        elif not appendable:
            continue
        else:
            r = next_row
            next_row += 1
            plan.appended += 1
        values = list(row)
        values[COL_NOTES_CODE] = _new_tag(existing, r, today) + str(values[COL_NOTES_CODE])
        plan.updates.append((f"A{r}:T{r}", [values]))
        if isinstance(row[0], int):
            plan.ranked_rows += 1

    gone = f"Já não listado ({fmt_day(today, year=False)})"
    for k, r in index.items():
        if k in seen:
            continue
        old = existing[r - 1]
        old_status = old[COL_STATUS] if len(old) > COL_STATUS else ""
        if old_status.startswith("Já não listado") and (old[0] if old else "") == "—":
            plan.orphaned += 1
            continue
        plan.updates.append((f"A{r}", [["—"]]))
        plan.updates.append((f"T{r}", [[gone]]))
        plan.orphaned += 1

    plan.total_rows = next_row - 1
    return plan


def _new_tag(existing: Sequence[Sequence[str]], r: int, today: date) -> str:
    """'NOVO (8 dez). ' numa linha que entra hoje; mantém-se durante NEW_DAYS dias.

    A data vive na própria Sheet, e não no first_seen_at da base: no GitHub
    Actions a base é nova em cada run, e aí tudo pareceria novo.
    """
    if r > len(existing):
        return f"NOVO ({fmt_day(today, year=False)}). "
    old = existing[r - 1]
    m = _NEW_TAG.match(old[COL_NOTES_CODE] if len(old) > COL_NOTES_CODE else "")
    if not m:
        return ""
    when = _parse_day_month(int(m.group(1)), m.group(2), today)
    if when is not None and 0 <= (today - when).days < NEW_DAYS:
        return m.group(0).rstrip() + " "
    return ""


def _parse_day_month(day: int, month: str, today: date) -> date | None:
    """'8 dez' → a data mais recente com esse dia e mês que não passe de hoje."""
    try:
        m = MONTHS_PT.index(month) + 1
        d = date(today.year, m, day)
    except ValueError:
        return None
    return d if d <= today else d.replace(year=today.year - 1)


def read_decisions(existing: Sequence[Sequence[str]]) -> dict[str, tuple[str, str]]:
    """{url_key do link: (decisão U, notas V)} das linhas com U ou V preenchidas.

    A decisão é do evento: as linhas das suas trilhas (`#trilha-…`) contam para o mesmo
    `url_key`. Com várias linhas decididas, fica a 1.ª decisão que não seja uma recusa
    (uma recusa tira o evento todo do ranking, por isso só vale se todas as trilhas
    decididas a derem), e as notas juntam-se com " | "."""
    by: dict[str, list[tuple[str, str]]] = {}
    for row in existing[1:]:
        link = row[COL_LINK] if len(row) > COL_LINK else ""
        u = row[COL_DECISION].strip() if len(row) > COL_DECISION else ""
        v = row[COL_NOTES].strip() if len(row) > COL_NOTES else ""
        if link and (u or v):
            by.setdefault(url_key(link), []).append((u, v))
    out = {}
    for k, pairs in by.items():
        if len(pairs) == 1:
            out[k] = pairs[0]
            continue
        us = [u for u, _ in pairs if u]
        keep = [u for u in us if fold(u) not in DECLINE_WORDS]
        notes = " | ".join(dict.fromkeys(v for _, v in pairs if v))
        out[k] = ((keep or us or [""])[0], notes)
    return out


def store_decisions(
    conn: sqlite3.Connection,
    decisions: dict[str, tuple[str, str]],
    url_to_key: dict[str, tuple[str, str]],
    now: datetime,
) -> int:
    """Acrescenta a `decisions` as que mudaram desde a última leitura. Devolve quantas."""
    ts = now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    last = {
        (r["source"], r["source_id"]): (r["decision"] or "", r["notes"] or "")
        for r in conn.execute(
            """SELECT d.source, d.source_id, d.decision, d.notes FROM decisions d
               JOIN (SELECT source, source_id, max(id) AS id FROM decisions
                     GROUP BY source, source_id) m ON m.id = d.id"""
        )
    }
    n = 0
    with conn:
        # Uma decisão apagada na Sheet também é uma mudança.
        current = {url_to_key[k]: v for k, v in decisions.items() if k in url_to_key}
        for key, prev in last.items():
            if key not in current and prev != ("", ""):
                current[key] = ("", "")
        for key, (u, v) in current.items():
            if last.get(key, ("", "")) == (u, v):
                continue
            conn.execute(
                "INSERT INTO decisions (source, source_id, decision, notes, origin, read_at) "
                "VALUES (?, ?, ?, ?, 'sheet', ?)",
                (key[0], key[1], u or None, v or None, ts),
            )
            n += 1
    return n


def format_requests(sheet_id: int, plan: SyncPlan) -> list[dict]:
    """Formatação da pesquisa manual: cabeçalho, linhas fixas, sort, cinzento, filtro."""
    n = plan.total_rows
    k = plan.ranked_rows
    full = {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": n, "startColumnIndex": 0,
            "endColumnIndex": N_COLS}  # fmt: skip
    body = {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": n, "startColumnIndex": 0,
            "endColumnIndex": N_COLS}  # fmt: skip
    reqs: list[dict] = [
        {
            "updateSheetProperties": {
                "properties": {
                    "sheetId": sheet_id,
                    "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 2},
                },
                "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
            }
        },
        {
            "repeatCell": {
                "range": {**full, "endRowIndex": 1},
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 0.12, "green": 0.23, "blue": 0.4},
                        "textFormat": {
                            "bold": True,
                            "foregroundColor": {"red": 1, "green": 1, "blue": 1},
                        },
                        "wrapStrategy": "WRAP",
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat,wrapStrategy)",
            }
        },
    ]
    if n > 1:
        reqs.append(
            {
                "sortRange": {
                    "range": body,
                    "sortSpecs": [{"dimensionIndex": 0, "sortOrder": "ASCENDING"}],
                }
            }
        )
        for start, end, grey in ((1, 1 + k, 0.0), (1 + k, n, 0.55)):
            if end > start:
                reqs.append(
                    {
                        "repeatCell": {
                            "range": {**body, "startRowIndex": start, "endRowIndex": end},
                            "cell": {
                                "userEnteredFormat": {
                                    "textFormat": {
                                        "foregroundColor": {
                                            "red": grey,
                                            "green": grey,
                                            "blue": grey,
                                        }  # fmt: skip
                                    }
                                }
                            },
                            "fields": "userEnteredFormat.textFormat.foregroundColor",
                        }
                    }
                )
        # As colunas do Miguel ficam com fundo amarelo claro e uma lista na U.
        reqs.append(
            {
                "repeatCell": {
                    "range": {**body, "startColumnIndex": COL_DECISION},
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 1, "green": 0.98, "blue": 0.85}
                        }
                    },
                    "fields": "userEnteredFormat.backgroundColor",
                }
            }
        )
        reqs.append(
            {
                "setDataValidation": {
                    "range": {
                        **body,
                        "startColumnIndex": COL_DECISION,
                        "endColumnIndex": COL_DECISION + 1,
                    },
                    "rule": {
                        "condition": {
                            "type": "ONE_OF_LIST",
                            "values": [{"userEnteredValue": v} for v in DECISION_CHOICES],
                        },
                        "strict": False,
                        "showCustomUi": True,
                    },
                }
            }
        )
    reqs.append({"clearBasicFilter": {"sheetId": sheet_id}})
    reqs.append({"setBasicFilter": {"filter": {"range": full}}})
    return reqs


# ── Acesso à Google Sheet ────────────────────────────────────────────────────


class SheetBackend(Protocol):
    sheet_id: int

    def read(self) -> list[list[str]]: ...
    def ensure_size(self, rows: int, cols: int) -> None: ...
    def write(self, updates: list[tuple[str, list[list[object]]]]) -> None: ...
    def format(self, requests: list[dict]) -> None: ...


class CredentialsMissing(RuntimeError):
    pass


def credentials_from_env() -> dict:
    """O JSON da conta de serviço: GOOGLE_SERVICE_ACCOUNT_JSON (conteúdo, nos GitHub
    Secrets) ou GOOGLE_APPLICATION_CREDENTIALS (caminho para um ficheiro fora do repo)."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if raw:
        return json.loads(raw)
    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if path:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    raise CredentialsMissing(
        "falta GOOGLE_SERVICE_ACCOUNT_JSON (ou GOOGLE_APPLICATION_CREDENTIALS); "
        "usa --dry-run para ver o resultado sem escrever"
    )


class GSheet:
    """A Sheet real, com o gspread e uma conta de serviço."""

    def __init__(self, credentials: dict, spreadsheet_id: str, tab: str = DEFAULT_TAB):
        import gspread

        gc = gspread.service_account_from_dict(credentials)
        self._sh = gc.open_by_key(spreadsheet_id)
        try:
            self._ws = self._sh.worksheet(tab)
        except gspread.WorksheetNotFound:
            self._ws = self._sh.add_worksheet(tab, rows=300, cols=N_COLS)
        self.sheet_id = self._ws.id

    def read(self) -> list[list[str]]:
        return self._ws.get_values("A:V")

    def ensure_size(self, rows: int, cols: int) -> None:
        if self._ws.row_count < rows:
            self._ws.add_rows(rows - self._ws.row_count + 50)
        if self._ws.col_count < cols:
            self._ws.add_cols(cols - self._ws.col_count)

    def write(self, updates: list[tuple[str, list[list[object]]]]) -> None:
        from gspread.utils import ValueInputOption

        self._ws.batch_update(
            [{"range": rng, "values": vals} for rng, vals in updates],
            value_input_option=ValueInputOption.user_entered,
        )

    def format(self, requests: list[dict]) -> None:
        self._sh.batch_update({"requests": requests})


# Estados que merecem uma linha nova. Os "não elegível" só entram quando o
# motivo vem das exclusões do perfil (ex.: TecStorm); os que ficam longe, são
# do secundário ou são rondas regionais não entram (seriam ~150 linhas de ruído).
_APPEND_STATUSES = ("open", "closing", "closed", "unavailable", "declined")


def appendable(r: Ranked) -> bool:
    if r.status in _APPEND_STATUSES:
        return True
    if r.status == "ineligible" and r.reason_kind == "extra":
        # Extras (D51): só enquanto o prazo não passou.
        return r.days_left is None or r.days_left >= 0
    return r.status == "ineligible" and r.reason_kind == "exclusion"


def sheet_rows(
    ranked: list[Ranked],
    today: date,
    extractions: Mapping[tuple[str, str], Extraction] | None = None,
) -> list[SheetRow]:
    """As linhas A–T de cada item (sem duplicados), com a indicação de poderem entrar.
    Com as extrações do modelo adotado, um item com ≥ 2 trilhas dá uma linha por trilha."""
    keep = [r for r in ranked if r.status != "duplicate"]
    keep.sort(key=lambda r: (r.rank is None, r.rank or 0, r.item.name))
    out: list[SheetRow] = []
    for r in keep:
        ex = (extractions or {}).get(r.item.key)
        tracks = ex.tracks.items if ex is not None else []
        can = appendable(r)
        out += [(v, can) for v in track_rows(r, tracks, today)]
    return out


def sync(backend: SheetBackend, rows: list[SheetRow], today: date) -> SyncPlan:
    existing = backend.read()
    plan = plan_sync(existing, rows, today)
    backend.ensure_size(plan.total_rows, N_COLS)
    backend.write(plan.updates)
    backend.format(format_requests(backend.sheet_id, plan))
    return plan
