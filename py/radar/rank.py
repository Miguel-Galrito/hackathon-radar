"""Ranking por regras (Fase 2): sem LLM e sem ML.

Fórmula (documentada no README):

    EV ingénuo       = prémio em EUR ÷ inscritos            (todos com a mesma chance)
    EV por hora      = EV ingénuo ÷ horas estimadas
    pontuação        = EV por hora × fator CV × fator prazo

- **Prémio por inscrito** é o primeiro critério da pesquisa manual. Com chances
  iguais, é também o valor esperado por pessoa, porque os prémios de equipa se
  dividem pelos membros e os inscritos contam pessoas.
- **Inscritos em falta:** imputa-se a mediana do mesmo (kind, formato) e
  marca-se como imputado. Há um mínimo de 30, porque os inscritos ainda crescem
  até ao prazo e um evento com 10 inscritos hoje não terá 10 no fim.
- **Fontes que contam equipas** (o Kaggle, rank-v2, D61): as equipas de hoje
  projetam-se até ao prazo ao ritmo atual (linear desde a abertura, com pelo
  menos 7 dias decorridos), e multiplicam-se pelo tamanho da nossa equipa (2 com
  um parceiro de ML no perfil, senão 1; nunca acima do `team_max`). Com chances
  iguais por equipa, cada membro recebe prémio ÷ (equipas × membros), o que
  equivale a dividir por pessoas, como nas outras fontes.
- **Horas:** sem LLM não há estimativa a sério (é da Fase 3). Presencial: a
  duração do evento, entre 3 e 48 h. Remoto: 25 h. Competição de ML: 40 h.
- **Fator CV:** 1 + 0,25 × (peso − 1), com o peso (1–5) da tabela de
  organizadores do perfil. Desconhecido = 1.
- **Fator prazo:** 0,5 se faltam menos de 2 dias; 0,7 se o prazo cai num dia
  indisponível do perfil (ex.: um exame) ou até 2 dias depois.
- **Nº de prémios em dinheiro:** não muda o EV com chances iguais; entra como
  desempate e na probabilidade de ganhar algum prémio (`p_any`), que se mostra.
- **rank-v3 (D67), com o modelo de concorrência no `Context`:** divide-se pelas
  **submissões previstas** em vez dos inscritos, porque muitos inscritos nunca
  submetem. Submissões = razão × inscritos (com o mínimo de 30), e a razão vem
  das árvores treinadas com 2 130 eventos terminados (Topcoder e Hackster),
  avaliadas em Python puro (`radar/ml/concurrency_model.json`). Nas competições
  de ML das fontes que contam pessoas usa-se a mediana delas no histórico (0,34),
  porque o efeito do tamanho aprendido nos hackathons não passa para lá (juntar o
  histórico do Zindi às árvores não melhorou a previsão, D71). As
  fontes que contam equipas (Kaggle) não mudam: o `teamCount` já deve contar só
  quem submete [?]. P(ganhar algum prémio) ≈ nº de prémios ÷ submissões
  previstas (`p_win`). Sem o modelo no `Context`, o ranking é o rank-v2.

Os estados (coluna T da Sheet) seguem esta ordem: duplicado, já passou,
decisão "Não vou", não elegível, indisponível (perfil), inscrições fechadas,
fecha em ≤ 7 dias, aberto.

Os pesos são escolhas, não medições. A previsão das submissões (rank-v3) foi
medida contra a baseline (D67): erra, em média, ~55% das submissões reais,
contra ~72% da mediana por fonte.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
import statistics
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta

from radar import fx
from radar.db import Item
from radar.dedup import find_duplicates
from radar.enrich.schema import Extraction
from radar.ml.concurrency import PastEvent, TreeModel
from radar.profile import Profile
from radar.text import LISBON, fmt_day, fold, local_day, parse_when

MODEL_VERSION = "rank-v3"  # v3: submissões previstas (D67)
MODEL_VERSION_NO_CONCURRENCY = "rank-v2"  # v2: equipas do Kaggle (D61); sem o modelo

HOURS_REMOTE = 25.0
HOURS_ML = 40.0
HOURS_IN_PERSON_MIN = 3.0
HOURS_IN_PERSON_MAX = 48.0
PARTICIPANTS_FLOOR = 30
# Fontes cujo `participants` conta equipas, não pessoas (BLUEPRINT).
TEAM_SOURCES = frozenset({"kaggle"})
TEAM_MIN_ELAPSED_DAYS = 7
CV_STEP = 0.25
CLOSING_DAYS = 7
LAST_MINUTE_DAYS = 2
LAST_MINUTE_MULT = 0.5
NEAR_UNAVAILABLE_DAYS = 2
NEAR_UNAVAILABLE_MULT = 0.7

OPEN_STATUSES = ("open", "closing")

# Decisões da coluna U que tiram o item do ranking.
DECLINE_WORDS = ("nao vou", "nao", "no", "descartar", "descartado")

_PLACE_ALIASES = {"lisboa": ("lisbon",)}


@dataclass
class Ranked:
    item: Item
    status: str
    score: float | None = None
    rank: int | None = None
    reason: str | None = None  # motivo do estado (para "Não elegível (…)", "Não vais (…)")
    # Tipo do motivo de "ineligible": exclusion (perfil), level, format, distance, text, llm,
    # extra (competição que não é hackathon: vai para a Sheet como "Extra", D51).
    reason_kind: str | None = None
    notes: list[str] = field(default_factory=list)
    prize_eur: float | None = None
    participants_eff: int | None = None
    participants_imputed: bool = False
    hours: float | None = None
    hours_basis: str | None = None
    cv: int = 1
    deadline: str | None = None  # AAAA-MM-DD (Lisboa) do prazo relevante
    deadline_kind: str | None = None  # registration, submission, start, end
    days_left: int | None = None
    deadline_mult: float = 1.0
    p_any: float | None = None
    # rank-v3 (D67): os concorrentes previstos e P(ganhar algum prémio).
    submissions_eff: float | None = None
    submissions_basis: str | None = None
    p_win: float | None = None
    duplicate_of: str | None = None
    decision: str | None = None
    # Da extração com LLM do modelo adotado (Fase 3); vazios sem modelo adotado.
    llm_summary: str | None = None
    llm_team: tuple[int | None, int | None] | None = None
    llm_platform: str | None = None
    llm_prizes: list[tuple[str, float, str | None, bool]] = field(default_factory=list)
    llm_sponsors: list[str] = field(default_factory=list)
    llm_format: tuple[str | None, str | None] | None = None

    def details(self) -> dict:
        d = asdict(self)
        d.pop("item")
        d.pop("status")
        d.pop("score")
        d.pop("rank")
        return d


@dataclass(frozen=True)
class Context:
    profile: Profile
    rates: fx.Rates
    now: datetime
    decisions: dict[tuple[str, str], str] = field(default_factory=dict)
    texts: dict[tuple[str, str], str] = field(default_factory=dict)
    extractions: dict[tuple[str, str], Extraction] = field(default_factory=dict)
    source_runs: dict[str, str] = field(default_factory=dict)  # db.latest_ok_runs
    concurrency: TreeModel | None = None  # rank-v3 (D67); None = rank-v2

    @property
    def today(self) -> date:
        return self.now.astimezone(LISBON).date()

    @property
    def model(self) -> str:
        version = MODEL_VERSION if self.concurrency is not None else MODEL_VERSION_NO_CONCURRENCY
        return f"{version}/{self.profile.name}"


def rank_items(items: list[Item], ctx: Context) -> list[Ranked]:
    """Calcula o estado, a pontuação e a posição de cada item."""
    dups = find_duplicates(items)
    medians = _participant_medians(items)
    out = [_evaluate(it, ctx, dups, medians) for it in items]

    open_ = [r for r in out if r.status in OPEN_STATUSES]
    open_.sort(
        key=lambda r: (
            -(r.score or 0.0),
            -r.cv,
            -(r.item.prize_cash_count or 0),
            r.deadline or "9999",
            r.item.name,
        )
    )
    for i, r in enumerate(open_, start=1):
        r.rank = i
    return out


def _evaluate(
    it: Item,
    ctx: Context,
    dups: dict[tuple[str, str], tuple[str, str]],
    medians: dict[tuple[str, str | None], int],
) -> Ranked:
    r = Ranked(item=it, status="open")
    p = ctx.profile
    today = ctx.today

    r.cv = _cv_weight(it, p)
    r.decision = ctx.decisions.get(it.key)
    if p.ml_partner and it.kind == "ml_competition":
        r.notes.append(f"Bom para {p.ml_partner} (competição de ML: treinar modelos).")
    ex = ctx.extractions.get(it.key)
    if ex is not None:
        _apply_extraction_notes(r, ex, p)

    start = parse_when(it.starts_at)
    end = parse_when(it.ends_at, end=True) or parse_when(it.submission_deadline, end=True)
    reg = parse_when(it.registration_deadline, end=True)
    sub = parse_when(it.submission_deadline, end=True)
    # Guia v3 (D55): o formato da extração adotada é "como se entra" e manda sobre o do
    # ingest; o local dela é onde se tem de estar (a final, num evento remote).
    llm_fmt = ex.format.value if ex is not None else None
    llm_loc = ex.format.location if ex is not None else None
    fmt = llm_fmt or it.format
    physical = fmt in ("in_person", "hybrid")
    if fmt == "remote" and llm_loc:
        r.notes.append(f"Final presencial em {llm_loc}.")

    # O prazo que interessa: inscrições, senão submissão, senão o início
    # (presencial) ou o fim (remoto).
    if reg is not None and (end is None or reg <= end):
        r.deadline, r.deadline_kind = local_day(reg).isoformat(), "registration"
    elif sub is not None:
        r.deadline, r.deadline_kind = local_day(sub).isoformat(), "submission"
    elif physical and start is not None:
        r.deadline, r.deadline_kind = local_day(start).isoformat(), "start"
    elif end is not None:
        r.deadline, r.deadline_kind = local_day(end).isoformat(), "end"
    if r.deadline:
        r.days_left = (date.fromisoformat(r.deadline) - today).days

    # 1. duplicado
    if it.key in dups:
        keep = dups[it.key]
        r.status, r.duplicate_of = "duplicate", f"{keep[0]}:{keep[1]}"
        r.reason = f"duplicado de {keep[0]}"
        return r

    # 2. já passou
    last = end or parse_when(it.starts_at, end=True)
    if last is not None and last < ctx.now:
        r.status, r.reason = "past", None
        return r

    # 3. decisão do Miguel
    if r.decision and fold(r.decision) in DECLINE_WORDS:
        r.status, r.reason = "declined", "decisão"
        return r

    # 4. elegibilidade
    found = (
        _ineligible(it, p, fmt, llm_loc)
        or _restricted_by_text(ctx.texts.get(it.key, ""))
        or (_ineligible_by_extraction(ex) if ex is not None else None)
    )
    if found:
        r.status, (r.reason_kind, r.reason) = "ineligible", found
        return r

    # 5. indisponível (um dia bloqueado no perfil) num evento presencial
    if physical and start is not None:
        span_end = end or start
        for u in p.unavailable:
            if local_day(start) <= u.day <= local_day(span_end):
                r.status, r.reason = "unavailable", f"{u.motivo} {fmt_day(u.day, year=False)}"
                return r

    # 6. inscrições fechadas, ou o item já não aparece na fonte
    if reg is not None and reg < ctx.now:
        r.status, r.reason = "closed", "inscrições fechadas"
        return r
    last_run = ctx.source_runs.get(it.source)
    if last_run and it.last_seen_at and it.last_seen_at < last_run:
        r.status, r.reason = "closed", "já não aparece na fonte"
        return r

    r.status = "closing" if r.days_left is not None and r.days_left <= CLOSING_DAYS else "open"
    _score(r, ctx, medians, start, end, physical, ex)
    return r


def _apply_extraction_notes(r: Ranked, ex: Extraction, p: Profile) -> None:
    if ex.trains_models.value and p.ml_partner and r.item.kind != "ml_competition":
        r.notes.append(f"Bom para {p.ml_partner} (treina ou afina modelos).")
    if ex.travel.value:
        r.notes.append("Apoio de viagem.")
    r.llm_summary = ex.how_it_works.summary
    if ex.team.min is not None or ex.team.max is not None:
        r.llm_team = (ex.team.min, ex.team.max)
    r.llm_platform = ex.platform.required
    r.llm_prizes = [(p.place, p.amount, p.currency, p.cash) for p in ex.prizes.items]
    r.llm_sponsors = list(ex.sponsors.names)
    if ex.format.value or ex.format.location:
        r.llm_format = (ex.format.value, ex.format.location)


def _ineligible_by_extraction(ex: Extraction) -> tuple[str, str] | None:
    """As regras da LLM só tiram um item com um valor explícito e citado."""
    if ex.is_hackathon.value is False:
        if ex.is_hackathon.kind == "competition":
            # CTFs, ideathons, desafios de design: fora do ranking, mas na Sheet como
            # "Extra" (decisão do Miguel, D51). Meetups e workshops ficam de fora.
            return ("extra", "competição, não é hackathon")
        return ("llm", f"não é hackathon ({ex.is_hackathon.kind or 'outro'})")
    e = ex.eligibility
    if e.open_to_portugal is False:
        return ("llm", f"restrito: {e.restricted_to or 'fora de Portugal'}")
    if e.partners_only:
        return ("llm", "só para parceiros")
    if e.students_ok is False:
        return ("llm", "não aceita estudantes")
    return None


def _score(
    r: Ranked,
    ctx: Context,
    medians: dict[tuple[str, str | None], int],
    start: datetime | None,
    end: datetime | None,
    physical: bool,
    ex: Extraction | None = None,
) -> None:
    it = r.item
    if it.prize_total and it.prize_total > 0:
        eur = ctx.rates.to_eur(it.prize_total, it.prize_currency)
        r.prize_eur = round(eur, 2) if eur is not None else None
        if eur is None:
            r.notes.append(f"Moeda sem câmbio ({it.prize_currency}).")
    prize = r.prize_eur or 0.0

    if it.participants and it.participants > 0:
        n = it.participants
        if it.source in TEAM_SOURCES:
            n = _people_from_teams(r, ctx, start, end)
    else:
        n = medians.get((it.kind, it.format)) or medians.get(("*", None)) or 100
        r.participants_imputed = True
    r.participants_eff = max(n, PARTICIPANTS_FLOOR)
    competitors = float(r.participants_eff)
    if ctx.concurrency is not None:
        competitors = _predicted_submissions(r, ctx, start, end)

    if physical and start is not None and end is not None:
        h = (end - start).total_seconds() / 3600
        r.hours = min(max(h, HOURS_IN_PERSON_MIN), HOURS_IN_PERSON_MAX)
        r.hours_basis = "duração do evento"
    elif it.kind == "ml_competition":
        r.hours, r.hours_basis = HOURS_ML, "regra para competições de ML"
    else:
        r.hours, r.hours_basis = HOURS_REMOTE, "regra para remotos"
    if ex is not None and ex.hours.value is not None:
        r.hours, r.hours_basis = float(ex.hours.value), "LLM, com citação"
    r.hours = round(r.hours, 1)

    if it.prize_cash_count:
        r.p_any = round(min(1.0, it.prize_cash_count / r.participants_eff), 4)
        if r.submissions_eff:
            r.p_win = round(min(1.0, it.prize_cash_count / r.submissions_eff), 4)

    mult = 1.0
    if r.days_left is not None and r.days_left < LAST_MINUTE_DAYS:
        mult = min(mult, LAST_MINUTE_MULT)
        r.notes.append("Faltam menos de 2 dias.")
    if r.deadline and not physical:
        d = date.fromisoformat(r.deadline)
        for u in ctx.profile.unavailable:
            if timedelta(0) <= d - u.day <= timedelta(days=NEAR_UNAVAILABLE_DAYS):
                mult = min(mult, NEAR_UNAVAILABLE_MULT)
                r.notes.append(f"Prazo colado a {u.motivo} ({fmt_day(u.day, year=False)}).")
                break
    r.deadline_mult = mult

    cv_mult = 1 + CV_STEP * (r.cv - 1)
    r.score = round(prize / competitors / r.hours * cv_mult * mult, 6)


def _ineligible(
    it: Item, p: Profile, fmt: str | None = None, extra_loc: str | None = None
) -> tuple[str, str] | None:
    hay_name = fold(it.name)
    hay_org = " | ".join(fold(o) for o in it.organizers)
    elig = fold(it.eligibility)
    for ex in p.exclusions:
        if ex.organizador and (fold(ex.organizador) in hay_org or fold(ex.organizador) in hay_name):
            return ("exclusion", ex.motivo)
        if ex.evento and fold(ex.evento) in hay_name:
            return ("exclusion", ex.motivo)
        if ex.regra_elegibilidade and fold(ex.regra_elegibilidade) in elig:
            return ("exclusion", ex.motivo)

    level = fold(p.student_level)
    if elig in ("high school", "school students") and level not in ("secundario", "high school"):
        return ("level", "só para o secundário")

    fmt = fmt or it.format
    if fmt is not None and fmt not in p.formats:
        return ("format", f"formato {fmt} fora do perfil")
    if fmt in ("in_person", "hybrid") and p.places and not _near(it, p, extra_loc):
        what = "híbrido" if fmt == "hybrid" else "presencial"
        return ("distance", f"{what} fora de {p.places[0]}")
    return None


# "exclusively for students studying in colleges across Delhi": uma ronda
# regional. A extração com LLM (Fase 3) vai ser medida contra esta regra.
_RESTRICTED = re.compile(
    r"\b(?:exclusively for|only for|open only to|restricted to|limited to)\s+(?:the\s+)?"
    r"(?:students|participants|teams|colleges|institutions)\s+"
    r"(?:from|of|in|studying|enrolled|across|belonging)\b"
)


def _restricted_by_text(raw_text: str) -> tuple[str, str] | None:
    if not raw_text:
        return None
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw_text))
    if _RESTRICTED.search(fold(text)):
        return ("text", "restrito a uma região ou instituição (regra de texto)")
    return None


def _near(it: Item, p: Profile, extra_loc: str | None = None) -> bool:
    loc = " ".join(x for x in (fold(it.location), fold(extra_loc)) if x)
    if not loc:
        # Sem local: só aceita se o país for o de casa (fica a confirmar).
        return (it.country_code or "").upper() == "PT"
    for place in p.places:
        f = fold(place)
        if f in loc or any(a in loc for a in _PLACE_ALIASES.get(f, ())):
            return True
    return False


def _people_from_teams(
    r: Ranked, ctx: Context, start: datetime | None, end: datetime | None
) -> int:
    """Equipas de hoje → pessoas-equivalentes no prazo (rank-v2, D61).

    A projeção é linear no tempo desde a abertura: é uma escolha, não uma medição
    (as entradas no Kaggle concentram-se no início, por isso tende a exagerar, o
    que baixa o score, nunca o sobe). O mínimo de 7 dias decorridos evita que uma
    competição aberta ontem multiplique por 90.
    """
    it = r.item
    teams = it.participants or 0
    factor = 1.0
    if start is not None and end is not None and start < ctx.now < end:
        elapsed = max(ctx.now - start, timedelta(days=TEAM_MIN_ELAPSED_DAYS))
        factor = max(1.0, (end - start) / elapsed)
    projected = round(teams * factor)
    members = 2 if ctx.profile.ml_partner else 1
    if it.team_max:
        members = min(members, it.team_max)
    note = f"Conta equipas: {teams} hoje, ~{projected} no prazo ao ritmo atual"
    if members > 1:
        note += f"; prémio por pessoa numa equipa de {members}"
    r.notes.append(note + ".")
    return projected * members


def _predicted_submissions(
    r: Ranked, ctx: Context, start: datetime | None, end: datetime | None
) -> float:
    """Inscritos (já com o mínimo) → submissões previstas (rank-v3, D67)."""
    it, model = r.item, ctx.concurrency
    assert model is not None
    if it.source in TEAM_SOURCES:
        # O Kaggle conta equipas no leaderboard: já são quem submete [?] (D61, D67).
        r.submissions_eff = float(r.participants_eff or 0)
        r.submissions_basis = "equipas no leaderboard"
        return r.submissions_eff
    if it.kind == "ml_competition" and model.ml_ratio:
        ratio, basis = model.ml_ratio, "mediana das competições de ML do histórico"
    else:
        usd = ctx.rates.per_eur.get("USD")
        ev = PastEvent(
            source=it.source,
            source_id=it.source_id,
            kind=it.kind,
            category=None,
            starts_at=_iso(start) if start and end else None,
            ends_at=_iso(end) if start and end else "",
            registrants=r.participants_eff or PARTICIPANTS_FLOOR,
            target=0,
            prize_usd=r.prize_eur * usd if r.prize_eur and usd else None,
            prize_count=it.prize_cash_count,
        )
        ratio, basis = model.ratio(ev), "modelo de concorrência"
    r.submissions_eff = round(max(1.0, ratio * (r.participants_eff or 0)), 1)
    r.submissions_basis = basis
    r.notes.append(
        f"Submissões previstas: ~{r.submissions_eff:.0f} de {r.participants_eff} inscritos "
        f"({basis}, D67)."
    )
    return r.submissions_eff


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cv_weight(it: Item, p: Profile) -> int:
    best = 1
    hay = [it.name, *it.organizers]
    for org, w in p.cv_weights.items():
        pat = re.compile(rf"\b{re.escape(fold(org))}\b")
        if any(pat.search(fold(h)) for h in hay):
            best = max(best, w)
    return best


def _participant_medians(items: list[Item]) -> dict[tuple[str, str | None], int]:
    groups: dict[tuple[str, str | None], list[int]] = {}
    for it in items:
        if it.source in TEAM_SOURCES:  # equipas, não pessoas: não se misturam
            continue
        if it.participants and it.participants > 0:
            groups.setdefault((it.kind, it.format), []).append(it.participants)
            groups.setdefault(("*", None), []).append(it.participants)
    return {k: int(statistics.median(v)) for k, v in groups.items()}


# ── Persistência ────────────────────────────────────────────────────────────


@dataclass
class WriteStats:
    new: int = 0
    changed: int = 0
    unchanged: int = 0


def save(conn: sqlite3.Connection, ranked: list[Ranked], ctx: Context) -> WriteStats:
    """Upsert em `predictions`. Só muda `changed_at` quando o resultado muda."""
    stats = WriteStats()
    now = ctx.now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    prev = {
        (row["source"], row["source_id"]): row["details_hash"]
        for row in conn.execute(
            "SELECT source, source_id, details_hash FROM predictions WHERE model = ?",
            (ctx.model,),
        )
    }
    with conn:
        for r in ranked:
            details = r.details() | {"fx_date": ctx.rates.day}
            details_json = json.dumps(details, sort_keys=True, ensure_ascii=False)
            h = hashlib.sha256(
                json.dumps([r.status, r.score, r.rank, details_json]).encode()
            ).hexdigest()
            old = prev.get(r.item.key)
            if old == h:
                stats.unchanged += 1
                conn.execute(
                    "UPDATE predictions SET computed_at = ? "
                    "WHERE source = ? AND source_id = ? AND model = ?",
                    (now, r.item.source, r.item.source_id, ctx.model),
                )
                continue
            if old is None:
                stats.new += 1
            else:
                stats.changed += 1
            conn.execute(
                """INSERT INTO predictions
                   (source, source_id, model, status, score, rank, details, details_hash,
                    computed_at, changed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (source, source_id, model) DO UPDATE SET
                     status = excluded.status, score = excluded.score, rank = excluded.rank,
                     details = excluded.details, details_hash = excluded.details_hash,
                     computed_at = excluded.computed_at, changed_at = excluded.changed_at""",
                (
                    r.item.source,
                    r.item.source_id,
                    ctx.model,
                    r.status,
                    r.score,
                    r.rank,
                    details_json,
                    h,
                    now,
                    now,
                ),
            )
    return stats


def latest_decisions(conn: sqlite3.Connection) -> dict[tuple[str, str], str]:
    """A última decisão (coluna U) de cada item, quando não está vazia."""
    rows = conn.execute(
        """SELECT d.source, d.source_id, d.decision FROM decisions d
           JOIN (SELECT source, source_id, max(id) AS id FROM decisions
                 GROUP BY source, source_id) last ON last.id = d.id"""
    )
    return {(r["source"], r["source_id"]): r["decision"] for r in rows if r["decision"]}
