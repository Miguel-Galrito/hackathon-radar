"""Camada determinística sobre a extração verificada (pp1): regras, convenções e abstenção.

A LLM extrai e cita; esta camada não chama nenhum modelo. Corre depois de
`drop_unverified`, sobre a `Extraction` cujas citações já existem no texto, e só
faz três coisas:
1. **normaliza convenções** do esquema (`partners_only=false` → null) e o tipo do
   evento (um "N-hour hackathon" constrói-se em N horas: é hackathon);
2. **exige a prova certa** para os valores que tiram um item do ranking: um
   `open_to_portugal` só fica se a sua própria citação tiver o tipo de frase que a
   convenção pede; senão, abstém-se (null em vez de um valor sem prova);
3. **limita valores impossíveis** com os dados estruturados do ingest (horas de
   trabalho acima da duração de um evento presencial ou de uma janela de dias).

Cada regra tem um nome, para o bake-off a poder ligar e desligar e medir uma a uma
(`radar-py bakeoff --postprocess`). Escolhidas pelo que se mediu no dev (D44).
Mudar uma regra obriga a mudar `PP_VERSION`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from radar.enrich.schema import Extraction
from radar.enrich.source_text import norm

if TYPE_CHECKING:
    from radar.db import Item

PP_VERSION = "pp1"


@dataclass(frozen=True)
class Change:
    rule: str
    field: str
    before: object
    after: object


def _fold(s: str | None) -> str:
    """Minúsculas e espaços simples, sem Markdown (como o verificador de citações)."""
    s = re.sub(r"[*_`#]+", "", s or "")
    s = s.replace("’", "'").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


# ── Elegibilidade: a prova tem de ser uma frase de elegibilidade ───────────────

# Uma frase que diz QUEM pode participar (e não só quem costuma vir).
_ELIGIBILITY_CUE = re.compile(
    r"\b(open to|open for|open across|open only|opened to|eligib\w*|welcome[sd]?|"
    r"can (?:participate|apply|register|join)|may (?:participate|apply|register)|"
    r"register only|exclusively|only for|only open|restricted|limited to|must be|"
    r"allowed|enrolled|citizens?|residents?|nationals|"
    r"aberto a|abertas? a|podem participar|destinad\w+|eleg[ií]ve\w*|exclusiv\w+|"
    r"apenas|s[oó] para)\b"
)
# Um lugar: um país, um estado, "national", ou "across/in/from <Nome Próprio>".
_PLACE_WORD = re.compile(
    r"\b(india|indian|bharat|country|nation\w*|state|province|citizens?|residents?|"
    r"pa[ií]s|nacional)\b"
)
_PLACE_NAME = re.compile(r"\b(?:across|in|from|within|of)\s+(?:the\s+)?[A-Z][\w.-]+")
# Abertura geográfica explícita (é isto que a convenção pede para true).
_OPEN_WORLD = re.compile(
    r"(glob\w*|worldwide|world-wide|international\w*|internacional\w*|"
    r"(?:around|across|all over|from) the world|any country|all countries|"
    r"every country|anywhere|outside (?:of )?\w+|regardless of (?:location|country|"
    r"nationality)|todo o mundo|qualquer pa[ií]s)"
)
_PORTUGAL = re.compile(r"\b(portugal|portugu\w+)\b")


# Um cabeçalho de elegibilidade logo antes da citação ("Who can participate?").
_ELIGIBILITY_HEADING = re.compile(
    r"(eligibility|eligible participants|who can (?:participate|apply|join|register)|"
    r"participation|quem pode participar|elegibilidade)\W*$"
)
HEADING_WINDOW = 60  # caracteres antes da citação onde se procura o cabeçalho


def _heading_before(quote: str, text: str | None) -> bool:
    if not text:
        return False
    t, q = norm(text), norm(quote).strip(" .…\"'")
    i = t.find(q) if q else -1
    return i > 0 and bool(_ELIGIBILITY_HEADING.search(t[max(0, i - HEADING_WINDOW) : i]))


def _false_has_evidence(quote: str, text: str | None = None) -> bool:
    """false (restrito, exclui Portugal) exige uma frase de elegibilidade com um lugar.
    A frase de elegibilidade pode estar na citação ou no cabeçalho logo antes dela."""
    q = _fold(quote)
    has_place = bool(_PLACE_WORD.search(q) or _PLACE_NAME.search(re.sub(r"[*_`#]+", "", quote)))
    has_cue = bool(_ELIGIBILITY_CUE.search(q)) or _heading_before(quote, text)
    return has_cue and has_place


def _true_has_evidence(quote: str) -> bool:
    """true exige abertura geográfica explícita, ou uma frase de elegibilidade que
    nomeia Portugal. Uma morada ou uma cidade não é elegibilidade."""
    q = _fold(quote)
    if _OPEN_WORLD.search(q):
        return True
    return bool(_ELIGIBILITY_CUE.search(q) and _PORTUGAL.search(q))


# ── Equipa ────────────────────────────────────────────────────────────────────

_TEAM_MIN_ONE = re.compile(r"\b(1|one(?! of)|solo|individual\w*|alone|sozinh\w+)\b")
_UP_TO = re.compile(r"\b(up to|upto|max(?:imum)?|at most|no more than|até)\b")


# ── is_hackathon ──────────────────────────────────────────────────────────────

_NON_HACK_KINDS = {"meetup", "workshop", "course", "conference"}
_TIMEBOXED_HACK = re.compile(
    r"\b\d{1,3}[- ]?(?:hours?|hrs?|h)\b[^.]{0,60}?\b(hackathon|buildathon|makeathon|datathon)"
)
_COMPETITION_WORDS = re.compile(
    r"\b(ideathon|ppt|pitch(?:ing)?|quiz|mcq|case stud\w*|ctf|capture the flag|"
    r"coding contest|competitive programming)\b"
)


# ── Horas ─────────────────────────────────────────────────────────────────────

HOURS_CALENDAR_LIMIT = 72  # acima disto, o número é uma janela de calendário
HOURS_EFFORT_CAP = 48  # o mesmo teto da regra das Fases 1–2 para eventos presenciais
SPAN_RATIO = 2.0  # horas ≥ 2 × a duração do evento presencial → conta dias, não trabalho


def _span_hours(item: Item | None) -> float | None:
    if item is None or item.format != "in_person":
        return None
    from radar.text import parse_when

    a, b = parse_when(item.starts_at), parse_when(item.ends_at, end=True)
    if not a or not b:
        return None
    h = (b - a).total_seconds() / 3600
    return h if h > 0 else None


# ── As regras ─────────────────────────────────────────────────────────────────

RULES = (
    "partners_false_to_null",
    "timeboxed_hackathon",
    "open_pt_false_needs_place",
    "open_pt_true_needs_world",
    "team_up_to_has_no_min",
    "hours_within_event_span",
    "hours_calendar_cap",
)


def apply(
    ex: Extraction,
    item: Item | None = None,
    text: str | None = None,
    rules: tuple[str, ...] = RULES,
) -> tuple[Extraction, list[Change]]:
    """Devolve a extração corrigida e a lista do que mudou (regra, campo, antes, depois).

    `item` é a linha de `hackathons` (datas e formato do ingest); `text` é o texto que a
    LLM leu (para ver o cabeçalho antes de uma citação). Ambos são opcionais: sem eles,
    as regras que precisam deles não mudam nada."""
    data = ex.model_dump()
    changes: list[Change] = []

    def set_(rule: str, path: str, value: object) -> None:
        top, sub = path.split(".")
        before = data[top].get(sub)
        if before != value:
            data[top][sub] = value
            changes.append(Change(rule, path, before, value))

    on = set(rules)
    el, ih, team, hours = data["eligibility"], data["is_hackathon"], data["team"], data["hours"]

    if "partners_false_to_null" in on and el.get("partners_only") is False:
        set_("partners_false_to_null", "eligibility.partners_only", None)

    if (
        "timeboxed_hackathon" in on
        and ih.get("value") is False
        and ih.get("kind") not in _NON_HACK_KINDS
        and ih.get("quote")
    ):
        q = _fold(ih["quote"])
        if _TIMEBOXED_HACK.search(q) and not _COMPETITION_WORDS.search(q):
            set_("timeboxed_hackathon", "is_hackathon.value", True)
            set_("timeboxed_hackathon", "is_hackathon.kind", "hackathon")

    opt = el.get("open_to_portugal")
    quote = el.get("quote") or ""
    if "open_pt_false_needs_place" in on and opt is False and not _false_has_evidence(quote, text):
        set_("open_pt_false_needs_place", "eligibility.open_to_portugal", None)
    if "open_pt_true_needs_world" in on and opt is True and not _true_has_evidence(quote):
        set_("open_pt_true_needs_world", "eligibility.open_to_portugal", None)

    if "team_up_to_has_no_min" in on and team.get("min") == 1 and team.get("quote"):
        q = _fold(team["quote"])
        if _UP_TO.search(q) and not _TEAM_MIN_ONE.search(q):
            set_("team_up_to_has_no_min", "team.min", None)

    v = hours.get("value")
    if "hours_within_event_span" in on and v is not None:
        span = _span_hours(item)
        # "a 36-hour hackathon" é uma duração dita pelo texto: manda mais do que as datas.
        explicit = re.search(rf"\b{v}[- ]?(?:hours?|hrs?|h)\b", _fold(hours.get("quote")))
        if span is not None and v >= SPAN_RATIO * span and not explicit:
            v = max(1, round(span))
            set_("hours_within_event_span", "hours.value", v)
    if "hours_calendar_cap" in on and v is not None and v > HOURS_CALENDAR_LIMIT:
        set_("hours_calendar_cap", "hours.value", HOURS_EFFORT_CAP)

    return Extraction.model_validate(data), changes


def apply_all(
    preds: dict[tuple[str, str], Extraction],
    items: dict[tuple[str, str], Item],
    texts: dict[tuple[str, str], str] | None = None,
    rules: tuple[str, ...] = RULES,
) -> tuple[dict[tuple[str, str], Extraction], list[tuple[tuple[str, str], Change]]]:
    """`apply` a cada extração; devolve as novas e o registo (chave, mudança)."""
    out, log = {}, []
    for key, ex in preds.items():
        new, ch = apply(ex, items.get(key), (texts or {}).get(key), rules)
        out[key] = new
        log += [(key, c) for c in ch]
    return out, log
