"""Camada determinística sobre a extração verificada (pp1, pp2): regras e abstenção.

A LLM extrai e cita; esta camada não chama nenhum modelo. Corre depois de
`drop_unverified`, sobre a `Extraction` cujas citações já existem no texto, e só
faz três coisas:
1. **normaliza convenções** do esquema (`partners_only=false` → null) e o tipo do
   evento (um "N-hour hackathon" constrói-se em N horas: é hackathon);
2. **exige a prova certa** para os valores que tiram um item do ranking: um
   `open_to_portugal` só fica se a sua própria citação tiver o tipo de frase que a
   convenção pede; senão, abstém-se (null em vez de um valor sem prova);
3. **limita valores impossíveis** com os dados estruturados do ingest (horas de
   trabalho acima da duração de um evento presencial ou de uma janela de dias);
4. (pp2) **tira dos patrocinadores quem organiza** (pelo ingest ou por "organized by"
   no texto) e normaliza variantes do nome ("MLH (MLH)", "DeepSkyWest, USA").

Cada regra tem um nome, para o bake-off a poder ligar e desligar e medir uma a uma
(`radar-py bakeoff --postprocess`). Escolhidas pelo que se mediu no dev (pp1: D44,
pp2: D45). As versões antigas ficam em `RULESETS`, para os números se reproduzirem.
Mudar uma regra obriga a uma versão nova.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from radar.enrich.schema import Extraction
from radar.enrich.source_text import norm

if TYPE_CHECKING:
    from radar.db import Item

PP_VERSION = "pp9"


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


# pp4: uma exclusão ("All people other than from NIT Trichy can participate") nomeia um
# lugar para o deixar de fora, e isso abre o evento em vez de o restringir.
_EXCLUSION = re.compile(
    r"\b(?:other than|except(?: for)?|excluding|not from|outside of|apart from|barring)\b"
    r"[^,.;:!?\n]*",
    re.I,
)


def _place_outside_exclusion(quote: str) -> bool:
    """Há um lugar na citação depois de tirar as orações de exclusão?"""
    rest = _EXCLUSION.sub(" ", re.sub(r"[*_`#]+", "", quote))
    return bool(_PLACE_WORD.search(_fold(rest)) or _PLACE_NAME.search(rest))


# pp9 (D68): uma regra também pode restringir por instituição ou cidade ("open to all
# Stanford community", "open to everyone at ETH", "for developers based in Bangalore").
_ELIGIBILITY_CUE_V2 = re.compile(
    _ELIGIBILITY_CUE.pattern[:-3]
    + r"|(?:session|event|hackathon|competition|it) is (?:only |exclusively )?for|"
    r"who (?:this|it) is for|\bany\b[^.\n]{0,40}\bstudents?)\b"
)
_ELIGIBILITY_HEADING_V2 = re.compile(
    r"(eligibility|eligible participants|who can (?:participate|apply|join|register)|"
    r"who (?:this|it) is for|participation|quem pode participar|elegibilidade)\W*$"
)
_AT_PLACE = re.compile(r"\b(?:at|based in)\s+(?:the\s+)?[A-Z][\w.&-]+")
_INSTITUTION_HEAD = re.compile(
    r"\b([A-Z][\w.&-]*)\s+(?:University|College|Institute|Community|community|students|"
    r"campus|School)\b"
)
# Palavras com maiúscula que não são o nome de uma instituição ("All students",
# "Undergraduate students", "Engineering College").
_GENERIC_CAPS = {
    "all", "any", "every", "undergraduate", "postgraduate", "graduate", "engineering",
    "college", "university", "high", "school", "computer", "science", "the", "open", "only",
    "current", "currently", "eligible", "international", "national", "indian", "global",
    "medical", "management", "design", "arts", "tech", "technical", "b.tech", "diploma",
    "research", "phd", "ug", "pg", "most", "enrolled", "registered", "recognized",
    "recognised", "accredited", "participating", "our", "your", "their", "other", "female",
    "women", "student", "students", "and", "or", "of", "for", "to",
}  # fmt: skip


def _institution(raw: str) -> bool:
    """A citação nomeia uma instituição ou um sítio com nome próprio ("at ETH",
    "based in Bangalore", "Jimma University students", "Stanford community")?"""
    if _AT_PLACE.search(raw):
        return True
    return any(m.group(1).lower() not in _GENERIC_CAPS for m in _INSTITUTION_HEAD.finditer(raw))


def _false_has_evidence_v2(quote: str, text: str | None = None) -> bool:
    """Como `_false_has_evidence`, mas o lugar também pode ser uma instituição ou uma
    cidade com nome próprio, e há mais formas de dizer quem pode participar."""
    raw = re.sub(r"[*_`#]+", "", quote)
    q = _fold(quote)
    has_place = bool(_PLACE_WORD.search(q) or _PLACE_NAME.search(raw) or _institution(raw))
    has_cue = bool(_ELIGIBILITY_CUE_V2.search(q))
    if not has_cue and text:
        t, nq = norm(text), norm(quote).strip(" .…\"'")
        i = t.find(nq) if nq else -1
        has_cue = i > 0 and bool(_ELIGIBILITY_HEADING_V2.search(t[max(0, i - HEADING_WINDOW) : i]))
    return has_cue and has_place


# pp9 (D68): students_ok=true precisa de uma frase com estudantes, "todos" ou todos os
# níveis. Uma lista de profissões ("developers, designers, founders") não chega (guia v3).
_STUDENT_CUE = re.compile(
    r"(\bstudents?\b|\bstudent-|étudiant|estudiant|estudante|studierend|studente|öğrenci|"
    r"\bundergrad|\bpostgrad|\bgraduates?\b|\bfreshers?\b|\bcolleges?\b|universit|"
    r"\bcampus\b|\bschool\w*|\bacadem|\balumni\b|\bpupils?\b|\blearners?\b|"
    r"inter-?college|\bb\.?tech\b|\bclass \d+|学生|學生|학생|大学|大學|"
    r"\banyone\b|\beveryone\b|\beverybody\b|open to all|open for all|any and all|\bfor all\b|"
    r"\ball (?:are )?welcome|\ball [\w ,/&-]{0,80}\bwelcome\b|all backgrounds|"
    r"any background|whatever your|regardless of|"
    r"(?:skill|experience) levels?|all levels|\bbeginners?\b|\bnewbies?\b|\brookies?\b|"
    r"first[- ]tim\w*|\bfirst hackathon|\byour (?:very )?first\b|\bbudding\b|"
    r"(?:non|not)[- ]technical|\bnovices?\b|"
    r"no (?:prior )?(?:coding |technical |programming |hacking )?"
    r"experience|herkes|\btodos\b|\btodas\b|\btous\b|\btoutes\b|cualquier|qualquer|"
    r"chiunque|\bjede[rn]?\b|所有|都歡迎)",
    re.I,
)


# pp9 (D68): uma frase do texto que diz quem pode participar (e, depois, de qualquer lado).
_WORLD_RULE_LINE = re.compile(
    r"[^.\n]*\b(?:open to|open for|can (?:participate|join|apply|build|compete)|join|"
    r"participat\w*|compete|welcome\w*)\b[^.\n]*",
    re.I,
)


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


# pp4: "competition" cuja citação descreve construção ("The top 10 teams build their
# projects or prototypes") não prova que não seja um hackathon: abstém-se (null).
_BUILD_VERB = re.compile(
    r"\b(build|builds|building|built|develop\w*|prototyp\w*|coding|construir|desenvolv\w+)\b"
)


# ── Formato e Portugal (pp5, D51) ─────────────────────────────────────────────

# Convenção do Miguel: se a final presencial é obrigatória, é in_person; "hybrid" só
# quando se pode participar até ao fim online. Uma frase do texto que põe a final
# (ou a ronda 2) num local físico prova a final presencial.
_PRESENCE = r"(?:offline|on-campus|on campus|on-ground|on-site|in-person|in person)"
_FINAL = r"(?:final|finale|round 2|grand finale|final review)"
_OFFLINE_FINAL = re.compile(
    rf"[^.\n]*(?:{_PRESENCE}[^.\n]{{0,40}}{_FINAL}|{_FINAL}[^.\n]{{0,40}}{_PRESENCE}|"
    rf"(?:shortlisted|finalist|top \d+)[^.\n]{{0,60}}(?:invited to|come to|travel to))[^.\n]*",
    re.I,
)
# Mas não quando o texto diz que a final (ou parte dos participantes) é online.
_ONLINE_FINAL = re.compile(
    r"hybrid finale|final[^.\n]{0,40}\bhybrid\b|online mode for|in online mode|"
    r"online for non|participate (?:online|remotely) in the final",
    re.I,
)


# pp6: a 1.ª ronda é online ("Round 1: online screening", "Online Prelims", "virtual round").
_ONLINE_FIRST = re.compile(
    r"[^.\n]*(?:(?:round\s*1|round one|first round|preliminary|prelims?|screening|qualifier|"
    r"qualifying round|stage\s*1|phase\s*1|idea submission|ppt submission)[^.\n]{0,60}"
    r"\b(?:online|virtual)\b|\b(?:online|virtual)\b[^.\n]{0,30}(?:round|prelim\w*|screening|"
    r"qualifier|phase|stage))[^.\n]*",
    re.I,
)


# pp7: mais formas de dizer que a 1.ª ronda se faz à distância ("Mode: Online", uma ronda
# de submissão de PPT ou de ideia: o Miguel decidiu que "submissão à distância = remote").
_ONLINE_FIRST_V2 = re.compile(
    _ONLINE_FIRST.pattern[: -len("[^.\\n]*")]
    + r"|[^.\n]*\b(?:mode\s*:\s*online|online mode|submission round|project submission|"
    r"ppt submission|idea submission|submit (?:your|their) (?:project )?idea)[^.\n]*",
    re.I,
)
# students_ok pressuposto ou "aberto a todos" (guia v3).
_STUDENTS_IMPLIED = re.compile(
    r"[^.\n]*\b(?:beginners?|first[- ]time|all skill levels|all levels|any skill level|anyone|"
    r"everyone|open to all|seasoned developers?|students?|college id)\b[^.\n]*",
    re.I,
)
_NOT_A_HACKATHON = re.compile(r"not (?:just )?(?:another |a )hackathon|isn.t a hackathon", re.I)
# pp9 (D68): as palavras do guia v3 (regra 1), e não só "hack".
_HACK_WORDS = r"(?:hack|buildathon|datathon|makeathon|game ?jam)"


# ── Trilhas (pp9, D68) ────────────────────────────────────────────────────────

# O público e quem ajuda (voluntários, mentores, júri) não competem: não são trilhas. Temas
# com as mesmas regras também não.
_AUDIENCE = re.compile(
    r"\b(audience|spectators?|attendees?|viewers?|guests?|volunteers?|mentors?|judges?|"
    r"speakers?|sponsors?|staff|p[uú]blico|plateia|assist\w+|volunt[aá]ri\w+|j[uú]ri)\b",
    re.I,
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


# ── trains_models (pp3) ───────────────────────────────────────────────────────

# false precisa de uma citação que diga o que se constrói ou faz; uma lista de temas
# ("focuses on AI, ML…") ou de ferramentas permitidas não diz que não se treina.
_DELIVERABLE = re.compile(
    r"\b(build|develop|create|design|make|deploy|implement|code|solve|hack|navigate|"
    r"prototype|submit|construir|desenvolver|criar|programar)\w*\b"
)


# ── Patrocinadores (pp2) ──────────────────────────────────────────────────────

# Quem organiza não é patrocinador (D42), a não ser que o texto também o diga.
_ORGANIZER_CUE = re.compile(
    r"\b(organi[sz]ed by|organi[sz]ing team|hosted by|presented by|brought to you by|"
    r"initiative (?:of|by)|conducted by|run by|hackathon by|organi[sz]ers?|"
    r"organizad\w* por|promovid\w* por)\b"
)
_SPONSOR_CUE = re.compile(
    r"(sponsor\w*|partner\w*|powered by|supported by|in collaboration with|"
    r"in association with|collaborat\w+|backed by|co-?host\w*|patrocin\w+|parceir\w+|"
    r"apoio)"
)
_NAME_STOP = {"of", "the", "and", "for", "at", "in", "dr", "department"}
_COUNTRY_SUFFIX = re.compile(
    r",\s*(usa|us|uk|india|canada|germany|france|portugal|spain|singapore|uae)\s*$", re.I
)
_ACRONYM_SUFFIX = re.compile(r"\s*\([A-Z0-9][^()]{0,20}\)\s*$")
ORGANIZER_WINDOW = 70  # caracteres antes do nome onde se procura "organized by"


def _name_tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", norm(s)) if len(t) > 1 and t not in _NAME_STOP}


def _is_ingest_organizer(name: str, organizers: tuple[str, ...]) -> bool:
    """O nome é um dos organizadores do ingest? Igual, ou ≥ 2 palavras em comum que
    cobrem ≥ 60% do mais curto (o nome todo ou a parte antes da 1.ª vírgula).
    "IIIT Bhubaneswar" bate com "International Institute of Information Technology
    (IIIT), Bhubaneswar"; "Google" sozinho não bate com "Google Developer Groups"."""
    n = _name_tokens(name)
    for org in organizers:
        if norm(org) == norm(name):
            return True
        for part in (org, org.split(",")[0]):
            h = _name_tokens(part)
            common = n & h
            if len(common) >= 2 and len(common) / min(len(n), len(h)) >= 0.6:
                return True
    return False


def _organizer_in_text(name: str, text: str) -> bool:
    """O texto apresenta o nome como quem organiza ("organized by X", "hosted by X and
    Y"), na mesma frase, e nunca como patrocinador ou parceiro ao lado do nome."""
    t, n = norm(text), norm(name)
    if not n:
        return False
    organizer = sponsor = False
    i = t.find(n)
    while i >= 0:
        before = re.split(r"[.!?;>\n]", t[max(0, i - ORGANIZER_WINDOW) : i])[-1]
        cues = list(_ORGANIZER_CUE.finditer(before))
        if cues and not _SPONSOR_CUE.search(before[cues[-1].end() :]):
            organizer = True
        # O "patrocinador" tem de estar na mesma frase que o nome, logo antes ou depois.
        near_before = re.split(r"[.!?;>\n]", t[max(0, i - 40) : i])[-1]
        after = re.split(r"[.!?;\n]", t[i + len(n) : i + len(n) + 25])[0]
        if _SPONSOR_CUE.search(near_before) or _SPONSOR_CUE.search(after):
            sponsor = True
        i = t.find(n, i + 1)
    return organizer and not sponsor


def _name_variant(name: str) -> str:
    """Tira um acrónimo entre parênteses no fim e um país depois de uma vírgula."""
    return _COUNTRY_SUFFIX.sub("", _ACRONYM_SUFFIX.sub("", name)).strip() or name


# ── As regras ─────────────────────────────────────────────────────────────────

RULESETS: dict[str, tuple[str, ...]] = {
    "pp1": (
        "partners_false_to_null",
        "timeboxed_hackathon",
        "open_pt_false_needs_place",
        "open_pt_true_needs_world",
        "team_up_to_has_no_min",
        "hours_within_event_span",
        "hours_calendar_cap",
    ),
}
RULESETS["pp2"] = RULESETS["pp1"] + (
    "sponsors_drop_ingest_organizer",
    "sponsors_drop_text_organizer",
    "sponsors_name_variant",
)
# pp3 (D47): medida só no dev (+2 itens, abaixo do limiar de 3 para gastar o teste).
# Não é a versão por omissão: escolhe-se com --pp-version pp3.
RULESETS["pp3"] = RULESETS["pp2"] + ("trains_false_needs_deliverable",)
# pp4 (D49): candidatas de uma auditoria do ranking; medidas só no dev. Não é a omissão.
RULESETS["pp4"] = RULESETS["pp3"] + (
    "open_pt_false_not_exclusion",
    "competition_that_builds_abstains",
)
# pp5 (D51): as convenções que o Miguel decidiu a 10 dez, depois de rever o gold.
# Parte da pp2 (a última medida no teste); a pp3 e a pp4 não entram.
RULESETS["pp5"] = RULESETS["pp2"] + (
    "format_offline_final_in_person",
    "open_pt_online_unrestricted",
)
# pp6 (D55): guia v3. format = como se entra (a 1.ª ronda), e open_to_portugal só pelas
# regras; sai a dedução "online → aberto a Portugal" da pp5. Parte da pp2.
RULESETS["pp6"] = RULESETS["pp2"] + (
    "format_entry_round_remote",
    "format_from_platform",
)
# pp7 (D55): pp6 + as convenções do guia v3 que o Gemini não segue sozinho.
RULESETS["pp7"] = tuple(r for r in RULESETS["pp6"] if r != "format_entry_round_remote") + (
    "format_entry_round_remote_v2",
    "students_ok_implied",
    "hack_in_name",
)
# pp8 (D57): para o prompt x4. Sai students_ok_implied (o x4 já o faz, e a regra estraga 3
# itens); entra hack_in_name_fills_null (o x4 cita o nome, a citação cai e o campo fica null).
RULESETS["pp8"] = RULESETS["pp2"] + (
    "format_from_platform",
    "format_entry_round_remote_v2",
    "hack_in_name",
    "hack_in_name_fills_null",
)
# pp9 (D68): para o prompt x5, afinada nos 346 itens de afinação (os 150 e os 196 do
# teste 2, que está gasto). A prova do false pode ser uma instituição ou uma cidade; o
# students_ok=true precisa de estudantes, "todos" ou todos os níveis na sua citação; o
# nome com buildathon/datathon/makeathon/game jam conta como "hack"; um true que cita a
# frase errada vai buscar a prova a uma frase do texto aberta ao mundo; e as trilhas só
# ficam se forem ≥ 2 com regras diferentes.
_PP9_SWAP = {
    "open_pt_false_needs_place": "open_pt_false_needs_place_v2",
    "hack_in_name": "hack_in_name_v2",
    "hack_in_name_fills_null": "hack_in_name_fills_null_v2",
}
RULESETS["pp9"] = tuple(_PP9_SWAP.get(r, r) for r in RULESETS["pp8"]) + (
    "open_pt_true_finds_world_quote",
    "students_true_needs_cue",
    "tracks_need_distinct_rules",
)
RULES = RULESETS[PP_VERSION]


def apply(
    ex: Extraction,
    item: Item | None = None,
    text: str | None = None,
    rules: tuple[str, ...] = RULES,
) -> tuple[Extraction, list[Change]]:
    """Devolve a extração corrigida e a lista do que mudou (regra, campo, antes, depois).

    `item` é a linha de `hackathons` (datas, formato e organizadores do ingest); `text` é
    o texto que a LLM leu (o cabeçalho antes de uma citação, "organized by"). Ambos são
    opcionais: sem eles, as regras que precisam deles não mudam nada."""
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

    if (
        "competition_that_builds_abstains" in on
        and ih.get("value") is False
        and ih.get("kind") == "competition"
        and ih.get("quote")
    ):
        q = _fold(ih["quote"])
        if _BUILD_VERB.search(q) and not _COMPETITION_WORDS.search(q):
            set_("competition_that_builds_abstains", "is_hackathon.value", None)

    opt = el.get("open_to_portugal")
    quote = el.get("quote") or ""
    if (
        "open_pt_true_finds_world_quote" in on
        and opt is True
        and text
        and not _true_has_evidence(quote)
    ):
        # O modelo diz true mas cita outra frase (a do estudante): a prova vai-se buscar a
        # uma frase do texto que diz quem pode participar e é aberta ao mundo.
        m = next(
            (m for m in _WORLD_RULE_LINE.finditer(text) if _true_has_evidence(m.group(0))), None
        )
        if m:
            quote = m.group(0).strip()[:200]
            set_("open_pt_true_finds_world_quote", "eligibility.quote", quote)
    if "open_pt_false_needs_place" in on and opt is False and not _false_has_evidence(quote, text):
        set_("open_pt_false_needs_place", "eligibility.open_to_portugal", None)
    if (
        "open_pt_false_needs_place_v2" in on
        and opt is False
        and not _false_has_evidence_v2(quote, text)
    ):
        set_("open_pt_false_needs_place_v2", "eligibility.open_to_portugal", None)
    if "open_pt_true_needs_world" in on and opt is True and not _true_has_evidence(quote):
        set_("open_pt_true_needs_world", "eligibility.open_to_portugal", None)
    if (
        "open_pt_false_not_exclusion" in on
        and el.get("open_to_portugal") is False
        and _EXCLUSION.search(quote)
        and not _place_outside_exclusion(quote)
    ):
        set_("open_pt_false_not_exclusion", "eligibility.open_to_portugal", None)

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

    tm = data["trains_models"]
    if (
        "trains_false_needs_deliverable" in on
        and tm.get("value") is False
        and not _DELIVERABLE.search(_fold(tm.get("quote")))
    ):
        set_("trains_false_needs_deliverable", "trains_models.value", None)

    fm = data["format"]
    if (
        "format_offline_final_in_person" in on
        and fm.get("value") == "hybrid"
        and text
        and not _ONLINE_FINAL.search(text)
    ):
        m = _OFFLINE_FINAL.search(text)
        if m:
            set_("format_offline_final_in_person", "format.value", "in_person")
            set_("format_offline_final_in_person", "format.quote", m.group(0).strip()[:200])

    el = data["eligibility"]
    if (
        "open_pt_online_unrestricted" in on
        and el.get("open_to_portugal") is None
        # Uma restrição de público ("só estudantes") não exclui Portugal; uma de lugar sim.
        and not _PLACE_WORD.search(_fold(el.get("restricted_to")))
        and not _PLACE_NAME.search(el.get("restricted_to") or "")
        and (
            fm.get("value") in ("remote", "hybrid")
            or (fm.get("value") is None and item is not None and item.format == "remote")
        )
        and (el.get("quote") or fm.get("quote"))
    ):
        # Convenção do Miguel (D51): online e sem restrição escrita → pode participar.
        if not el.get("quote"):
            set_("open_pt_online_unrestricted", "eligibility.quote", fm["quote"])
        set_("open_pt_online_unrestricted", "eligibility.open_to_portugal", True)

    if (
        "format_entry_round_remote" in on
        and fm.get("value") in ("hybrid", "in_person")
        and text
        and not _ONLINE_FINAL.search(text)
        and _OFFLINE_FINAL.search(text)
    ):
        # Guia v3: conta a ronda em que se entra. Online antes de uma final presencial
        # é remote; o local da final fica em `location`.
        m = _ONLINE_FIRST.search(text)
        if m:
            set_("format_entry_round_remote", "format.value", "remote")
            set_("format_entry_round_remote", "format.quote", m.group(0).strip()[:200])

    if (
        "format_from_platform" in on
        and fm.get("value") is None
        and item is not None
        and item.format == "remote"
        and ih.get("quote")
    ):
        # O texto não diz como se entra e a plataforma diz online (guia v3).
        set_("format_from_platform", "format.value", "remote")
        set_("format_from_platform", "format.quote", ih["quote"])

    if (
        "format_entry_round_remote_v2" in on
        and fm.get("value") in ("hybrid", "in_person")
        and text
        and not _ONLINE_FINAL.search(text)
        and _OFFLINE_FINAL.search(text)
    ):
        m = _ONLINE_FIRST_V2.search(text)
        if m:
            set_("format_entry_round_remote_v2", "format.value", "remote")
            set_("format_entry_round_remote_v2", "format.quote", m.group(0).strip()[:200])

    el = data["eligibility"]
    if "students_ok_implied" in on and el.get("students_ok") is None and text:
        m = _STUDENTS_IMPLIED.search(text)
        if m:
            if not el.get("quote"):
                set_("students_ok_implied", "eligibility.quote", m.group(0).strip()[:200])
            set_("students_ok_implied", "eligibility.students_ok", True)

    if (
        "hack_in_name" in on
        and ih.get("value") is False
        and item is not None
        and re.search(r"hack", item.name or "", re.I)
        and not _NOT_A_HACKATHON.search(text or "")
    ):
        set_("hack_in_name", "is_hackathon.value", True)
        set_("hack_in_name", "is_hackathon.kind", "hackathon")

    if (
        "hack_in_name_fills_null" in on
        and ih.get("value") is None
        and item is not None
        and re.search(r"hack", item.name or "", re.I)
        and text
        and not _NOT_A_HACKATHON.search(text)
    ):
        # A citação tem de vir do texto: a 1.ª frase com "hack", senão a 1.ª linha.
        m = re.search(r"[^.\n]*hack[^.\n]*", text, re.I)
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        quote = (m.group(0).strip() if m else first)[:200]
        if quote:
            set_("hack_in_name_fills_null", "is_hackathon.value", True)
            set_("hack_in_name_fills_null", "is_hackathon.kind", "hackathon")
            set_("hack_in_name_fills_null", "is_hackathon.quote", quote)

    hack_name = item is not None and bool(re.search(_HACK_WORDS, item.name or "", re.I))
    if (
        "hack_in_name_v2" in on
        and ih.get("value") is False
        and hack_name
        and not _NOT_A_HACKATHON.search(text or "")
    ):
        set_("hack_in_name_v2", "is_hackathon.value", True)
        set_("hack_in_name_v2", "is_hackathon.kind", "hackathon")

    if (
        "hack_in_name_fills_null_v2" in on
        and ih.get("value") is None
        and hack_name
        and text
        and not _NOT_A_HACKATHON.search(text)
    ):
        m = re.search(rf"[^.\n]*{_HACK_WORDS}[^.\n]*", text, re.I)
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        quote = (m.group(0).strip() if m else first)[:200]
        if quote:
            set_("hack_in_name_fills_null_v2", "is_hackathon.value", True)
            set_("hack_in_name_fills_null_v2", "is_hackathon.kind", "hackathon")
            set_("hack_in_name_fills_null_v2", "is_hackathon.quote", quote)

    el = data["eligibility"]
    if "students_true_needs_cue" in on and el.get("students_ok") is True:
        # A prova é a students_quote (x5); sem ela (x4), a quote partilhada.
        sq = el.get("students_quote") or el.get("quote") or ""
        if not _STUDENT_CUE.search(sq):
            set_("students_true_needs_cue", "eligibility.students_ok", None)

    tracks = data["tracks"]["items"]
    if "tracks_need_distinct_rules" in on and tracks:
        keep = [t for t in tracks if not _AUDIENCE.search(t["name"])]
        distinct = {(t["team_min"], t["team_max"], t["hours"], t["format"]) for t in keep}
        if len(keep) < 2 or len(distinct) < 2:
            keep = []
        set_("tracks_need_distinct_rules", "tracks.items", keep)

    names = list(data["sponsors"].get("names") or [])
    if names:
        if "sponsors_drop_ingest_organizer" in on and item is not None:
            orgs = tuple(item.organizers or ())
            names = [n for n in names if not _is_ingest_organizer(n, orgs)]
            set_("sponsors_drop_ingest_organizer", "sponsors.names", names)
        if "sponsors_drop_text_organizer" in on and text:
            names = [n for n in names if not _organizer_in_text(n, text)]
            set_("sponsors_drop_text_organizer", "sponsors.names", names)
        if "sponsors_name_variant" in on:
            names = list(dict.fromkeys(_name_variant(n) for n in names))
            set_("sponsors_name_variant", "sponsors.names", names)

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
