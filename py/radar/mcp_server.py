"""Servidor MCP local e só de leitura: conversar com o Claude sobre o radar (D73).

    uv run --group mcp radar-py mcp --db ../out/radar.db [--perfil ../perfil.yaml]

O Claude Code ou o Claude Desktop arrancam este processo e falam com ele por
stdio. O ranking é calculado em memória com o perfil (o pessoal, se existir),
exatamente como o `radar-py rank`, mas sem `save`: a base abre-se em `mode=ro`
e com um *authorizer* que só deixa ler (`db.connect_readonly`).

Duas camadas:
- `Radar`: a lógica, em Python puro, sem o SDK do MCP (os testes e o CI correm
  sem o grupo `mcp`). Cada método devolve um dict com `computed_at`, o modelo e,
  se o último ingest ok tiver mais de 24 h, um `warning`.
- `build_server`: regista os métodos como ferramentas MCP (só leitura) e os
  recursos (BLUEPRINT, a fórmula, o perfil). O SDK (`mcp`, v2: o FastMCP passou
  a chamar-se `MCPServer`) só se importa aqui.

É privado e local: pode usar as fontes que não se publicam e o perfil pessoal,
porque nada sai daqui para a web. A conversa vai para o fornecedor do Claude,
como qualquer outra.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
import threading
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, is_dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from radar import cli, db, fx, rank
from radar.profile import Profile
from radar.rank import CV_STEP, OPEN_STATUSES, Ranked
from radar.text import fold

REPO = Path(__file__).resolve().parents[2]
STALE_INGEST = timedelta(hours=24)
SNAPSHOT_MAX_AGE = timedelta(minutes=5)
SQL_MAX_ROWS = 1000
SQL_CELL_MAX = 2000
TEXT_MAX = 4000
COMPARE_MAX = 6

STATUSES = (
    "open",
    "closing",
    "closed",
    "past",
    "ineligible",
    "unavailable",
    "declined",
    "duplicate",
)
FORMATS = ("remote", "in_person", "hybrid")

INSTRUCTIONS = """\
Hackathon Radar: hackathons e competições de ML de várias fontes, ordenados pelo
rank-v3 (prémio em EUR ÷ submissões previstas ÷ horas × fator CV × fator prazo),
calculado agora com o perfil do Miguel. Tudo é só leitura.

- top: o ranking (filtros por estado, formato, prazo, fonte e prémio).
- explain: porque é que um evento está naquela posição, com os números da fórmula.
- event: tudo sobre um evento (factos, parcelas, notas, decisões da Sheet).
- search, deadlines, compare, stats, health; sql para perguntas que as outras não cobrem.
Os eventos identificam-se por "fonte:id" (o campo `id`) ou por parte do nome.
O significado de cada coluna está no recurso radar://blueprint e a fórmula em
radar://formula. Se a resposta trouxer `warning`, diz ao Miguel que os dados podem
estar desatualizados. Responde em português de Portugal."""


# ── Snapshot do ranking ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class Snapshot:
    ctx: rank.Context
    ranked: list[Ranked]
    by_id: dict[str, Ranked]
    computed_at: datetime
    last_ingest: datetime | None
    warning: str | None


def event_id(r: Ranked) -> str:
    return f"{r.item.source}:{r.item.source_id}"


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _parse(s: str | None) -> datetime | None:
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def freshness(source_runs: dict[str, str], now: datetime) -> tuple[datetime | None, str | None]:
    """(último run ok de ingest, aviso se tiver mais de 24 h ou se não houver nenhum)."""
    last = max((t for t in map(_parse, source_runs.values()) if t), default=None)
    if last is None:
        return None, "A base não tem nenhum run ok de ingest: os dados podem não servir."
    age = now - last
    if age > STALE_INGEST:
        hours = age.total_seconds() / 3600
        return last, (
            f"O último ingest ok foi há {hours:.0f} h ({_iso(last)}). Para dados frescos: "
            "scripts/plano-b.ps1 no PC, ou exportar a base cifrada do Actions (export_db)."
        )
    return last, None


class Radar:
    """O ranking e as consultas, sobre uma base aberta só para leitura."""

    def __init__(
        self,
        db_path: str | Path,
        profile: Profile,
        *,
        rates=None,
        concurrency: Any = cli._DEFAULT,
        clock=lambda: datetime.now(UTC),
        max_age: timedelta = SNAPSHOT_MAX_AGE,
    ) -> None:
        self.db_path = Path(db_path)
        connect = db.connect_readonly(self.db_path)  # falha já se a base não serve
        connect.close()
        self.profile = profile
        self._rates = rates if rates is not None else fx.load()
        self._concurrency = cli._concurrency_model() if concurrency is cli._DEFAULT else concurrency
        self._clock = clock
        self._max_age = max_age
        self._lock = threading.Lock()
        self._cache: tuple[tuple[int, int], Snapshot] | None = None

    # ── base ──

    def _connect(self):
        return closing(db.connect_readonly(self.db_path))

    def snapshot(self) -> Snapshot:
        """O ranking calculado agora; reutilizado durante 5 min se a base não mudar."""
        st = self.db_path.stat()
        key = (st.st_mtime_ns, st.st_size)
        now = self._clock()
        with self._lock:
            if self._cache and self._cache[0] == key:
                snap = self._cache[1]
                if timedelta(0) <= now - snap.computed_at < self._max_age:
                    return snap
            with self._connect() as conn:
                ctx = cli.ranking_context(
                    conn, self.profile, now, rates=self._rates, concurrency=self._concurrency
                )
                ranked = rank.rank_items(db.load_items(conn), ctx)
            last, warning = freshness(ctx.source_runs, now)
            snap = Snapshot(
                ctx=ctx,
                ranked=ranked,
                by_id={event_id(r): r for r in ranked},
                computed_at=now,
                last_ingest=last,
                warning=warning,
            )
            self._cache = (key, snap)
            return snap

    def _envelope(self, snap: Snapshot, **payload: Any) -> dict:
        out: dict[str, Any] = {
            "computed_at": _iso(snap.computed_at),
            "model": snap.ctx.model,
            "fx_date": snap.ctx.rates.day,
            "last_ingest": _iso(snap.last_ingest),
        }
        if snap.warning:
            out["warning"] = snap.warning
        out.update(payload)
        return out

    def resolve(self, query: str, snap: Snapshot | None = None) -> Ranked:
        """Um evento a partir de "fonte:id" ou de parte do nome (sem acentos)."""
        snap = snap or self.snapshot()
        q = query.strip()
        if q in snap.by_id:
            return snap.by_id[q]
        fq = fold(q)
        if not fq:
            raise LookupError("pergunta vazia: dá um id fonte:id ou parte do nome")
        exact = [r for r in snap.ranked if fold(r.item.name) == fq]
        cands = exact or [r for r in snap.ranked if fq in fold(r.item.name)]
        if len(cands) > 1:
            kept = [r for r in cands if r.status != "duplicate"]
            cands = kept or cands
        if len(cands) == 1:
            return cands[0]
        if not cands:
            raise LookupError(
                f"nenhum evento corresponde a {query!r}; usa search() ou o id fonte:id"
            )
        cands.sort(key=_order)
        shown = "; ".join(f"{event_id(r)} — {r.item.name} ({r.status})" for r in cands[:10])
        more = f" (e mais {len(cands) - 10})" if len(cands) > 10 else ""
        raise LookupError(
            f"{len(cands)} eventos correspondem a {query!r}: {shown}{more}. Usa o id."
        )

    # ── ferramentas ──

    def top(
        self,
        n: int = 10,
        status: str = "open",
        format: str | None = None,
        max_days: int | None = None,
        source: str | None = None,
        min_prize_eur: float | None = None,
    ) -> dict:
        snap = self.snapshot()
        if status == "open":
            wanted: tuple[str, ...] = OPEN_STATUSES
        elif status == "all":
            wanted = STATUSES
        elif status in STATUSES:
            wanted = (status,)
        else:
            raise ValueError(f"estado {status!r} desconhecido; usa open, all ou um de {STATUSES}")
        if format is not None and format not in FORMATS:
            raise ValueError(f"formato {format!r} desconhecido; usa um de {FORMATS}")
        rows = [
            r
            for r in snap.ranked
            if r.status in wanted
            and (format is None or effective_format(r) == format)
            and (max_days is None or (r.days_left is not None and 0 <= r.days_left <= max_days))
            and (source is None or r.item.source == source)
            and (min_prize_eur is None or (r.prize_eur or 0) >= min_prize_eur)
        ]
        rows.sort(key=_order)
        n = max(1, min(n, 100))
        return self._envelope(
            snap,
            filters={
                k: v
                for k, v in {
                    "status": status,
                    "format": format,
                    "max_days": max_days,
                    "source": source,
                    "min_prize_eur": min_prize_eur,
                }.items()
                if v is not None
            },
            total=len(rows),
            events=[brief(r) for r in rows[:n]],
        )

    def event(self, query: str, with_text: bool = False) -> dict:
        snap = self.snapshot()
        r = self.resolve(query, snap)
        it = r.item
        d = brief(r) | {
            "kind": it.kind,
            "organizers": list(it.organizers),
            "starts_at": it.starts_at,
            "ends_at": it.ends_at,
            "registration_deadline": it.registration_deadline,
            "submission_deadline": it.submission_deadline,
            "team": [it.team_min, it.team_max] if it.team_min or it.team_max else None,
            "eligibility": it.eligibility,
            "themes": list(it.themes) or None,
            "first_seen_at": it.first_seen_at,
            "last_seen_at": it.last_seen_at,
            "reason_kind": r.reason_kind,
            "duplicate_of": r.duplicate_of,
            "why": why(r),
            "notes": r.notes or None,
        }
        ex = snap.ctx.extractions.get(it.key)
        if ex is not None:
            d["extraction"] = ex.model_dump(mode="json", exclude_none=True)
        with self._connect() as conn:
            hist = conn.execute(
                "SELECT decision, notes, origin, read_at FROM decisions "
                "WHERE source = ? AND source_id = ? ORDER BY id",
                it.key,
            ).fetchall()
        if hist:
            d["decisions"] = [dict(h) for h in hist]
        if with_text:
            text = clean_text(snap.ctx.texts.get(it.key, ""))
            d["text"] = _cut(text, TEXT_MAX) if text else None
        return self._envelope(snap, event=_compact(d))

    def explain(self, query: str) -> dict:
        snap = self.snapshot()
        r = self.resolve(query, snap)
        out: dict[str, Any] = {"event": brief(r)}
        if r.status not in OPEN_STATUSES:
            why_not = f"Fora do ranking: estado {r.status}"
            out["explanation"] = why_not + (f" ({r.reason})." if r.reason else ".")
            if r.duplicate_of:
                out["see"] = r.duplicate_of
            return self._envelope(snap, **out)
        out |= formula(r)
        ranked = sorted((x for x in snap.ranked if x.rank), key=lambda x: x.rank or 0)
        i = (r.rank or 1) - 1
        out["neighbours"] = [
            {"rank": x.rank, "id": event_id(x), "name": x.item.name, "score": x.score}
            for x in ranked[max(0, i - 1) : i + 2]
            if x is not r
        ]
        out["notes"] = r.notes or None
        return self._envelope(snap, **_compact(out))

    def search(self, text: str, limit: int = 20) -> dict:
        snap = self.snapshot()
        q = fold(text)
        if not q:
            raise ValueError("texto vazio")
        hits = [r for r in snap.ranked if q in _haystack(r)]
        hits.sort(key=_order)
        limit = max(1, min(limit, 100))
        return self._envelope(
            snap, query=text, total=len(hits), events=[brief(r) for r in hits[:limit]]
        )

    def deadlines(self, days: int = 14) -> dict:
        snap = self.snapshot()
        rows = [
            r
            for r in snap.ranked
            if r.status in OPEN_STATUSES and r.days_left is not None and 0 <= r.days_left <= days
        ]
        rows.sort(key=lambda r: (r.days_left, r.rank or 0))
        return self._envelope(snap, days=days, total=len(rows), events=[brief(r) for r in rows])

    def compare(self, queries: list[str]) -> dict:
        if not queries:
            raise ValueError("dá pelo menos um evento")
        if len(queries) > COMPARE_MAX:
            raise ValueError(f"no máximo {COMPARE_MAX} eventos de cada vez")
        snap = self.snapshot()
        rows = [self.resolve(q, snap) for q in queries]
        return self._envelope(snap, events=[_compact(brief(r) | {"why": why(r)}) for r in rows])

    def stats(self) -> dict:
        snap = self.snapshot()
        by_status = Counter(r.status for r in snap.ranked)
        open_rows = [r for r in snap.ranked if r.status in OPEN_STATUSES]
        by_source = Counter(r.item.source for r in snap.ranked)
        open_by_source = Counter(r.item.source for r in open_rows)
        inelig = [r for r in snap.ranked if r.status == "ineligible"]
        return self._envelope(
            snap,
            items=len(snap.ranked),
            by_status=dict(by_status.most_common()),
            open_by_source=dict(open_by_source.most_common()),
            items_by_source=dict(by_source.most_common()),
            ineligible_by_kind=dict(Counter(r.reason_kind or "?" for r in inelig).most_common()),
            ineligible_top_reasons=dict(Counter(r.reason or "?" for r in inelig).most_common(8)),
            open_without_cash_prize=sum(1 for r in open_rows if not r.prize_eur),
            open_prize_eur_total=round(sum(r.prize_eur or 0 for r in open_rows)),
            with_decision=sum(1 for r in snap.ranked if r.decision),
            last_ok_run_by_source=dict(sorted(snap.ctx.source_runs.items())),
        )

    def health(self) -> dict:
        from radar.publish import health

        now = self._clock()
        with self._connect() as conn:
            h = health.collect(conn, now)
            last, warning = freshness(db.latest_ok_runs(conn), now)
        sources = [
            {
                "source": s.source,
                "state": s.state,
                "last_started": _iso(s.last.started_at),
                "items_seen": s.last.items_seen,
                "new": s.last.items_new,
                "changed": s.last.items_changed,
                "errors": s.last.errors,
                "p50_ms": s.last.p50_ms,
                "p95_ms": s.last.p95_ms,
                "duration_ms": s.last.duration_ms,
                "error": health.clean_message(s.last.error_message) or None,
                "runs_30d": s.runs_window,
                "failed_30d": s.failed_window,
            }
            for s in h.sources
        ]
        out: dict[str, Any] = {"computed_at": _iso(now), "last_ingest": _iso(last)}
        if warning:
            out["warning"] = warning
        out |= {
            "sources": [_compact(s) for s in sources],
            "alerts": [asdict(a) for a in h.alerts],
            "executions": [_jsonable(asdict(e)) for e in h.executions[:5]],
            "llm_7d": [_jsonable(asdict(u)) for u in h.llm],
        }
        return out

    def sql(self, query: str, limit: int = 200) -> dict:
        if not _SQL_START.match(query):
            raise ValueError("só consultas de leitura: SELECT ou WITH")
        limit = max(1, min(limit, SQL_MAX_ROWS))
        now = self._clock()
        with self._connect() as conn:
            try:
                cur = conn.execute(query)
            except sqlite3.DatabaseError as e:
                if "not authorized" in str(e):
                    raise ValueError(
                        "a base está aberta só para leitura: escritas, PRAGMA e ATTACH recusados"
                    ) from e
                raise
            cols = [c[0] for c in cur.description or ()]
            rows = cur.fetchmany(limit + 1)
            last, warning = freshness(db.latest_ok_runs(conn), now)
        out: dict[str, Any] = {"computed_at": _iso(now), "last_ingest": _iso(last)}
        if warning:
            out["warning"] = warning
        return out | {
            "columns": cols,
            "rows": [[_cell(v) for v in row] for row in rows[:limit]],
            "truncated": len(rows) > limit,
        }

    # ── recursos ──

    def profile_summary(self) -> dict:
        p = self.profile
        return {
            "name": p.name,
            "student_level": p.student_level,
            "formats": sorted(p.formats),
            "places": list(p.places),
            "unavailable": [{"day": u.day.isoformat(), "motivo": u.motivo} for u in p.unavailable],
            "exclusions": [_compact(asdict(e)) for e in p.exclusions],
            "cv_weights": dict(sorted(p.cv_weights.items(), key=lambda kv: (-kv[1], kv[0]))),
            "ml_partner": p.ml_partner,
        }


# ── Formatação ────────────────────────────────────────────────────────────────


def effective_format(r: Ranked) -> str | None:
    """O formato que o ranking usou: o da extração adotada manda sobre o do ingest."""
    if r.llm_format and r.llm_format[0]:
        return r.llm_format[0]
    return r.item.format


def _prize(r: Ranked) -> dict | None:
    it = r.item
    if not it.prize_total:
        return None
    return _compact({"amount": it.prize_total, "currency": it.prize_currency, "eur": r.prize_eur})


def brief(r: Ranked) -> dict:
    it = r.item
    return _compact(
        {
            "id": event_id(r),
            "rank": r.rank,
            "status": r.status,
            "name": it.name,
            "source": it.source,
            "format": effective_format(r),
            "location": it.location,
            "prize": _prize(r),
            "score": r.score,
            "deadline": r.deadline,
            "deadline_kind": r.deadline_kind,
            "days_left": r.days_left,
            "reason": r.reason,
            "decision": r.decision,
            "url": it.url,
        }
    )


def why(r: Ranked) -> dict:
    """As parcelas do score (as chaves do `details` no BLUEPRINT)."""
    return _compact(
        {
            "prize_eur": r.prize_eur,
            "cash_prizes": r.item.prize_cash_count,
            "registrants": r.item.participants,
            "registrants_eff": r.participants_eff,
            "registrants_imputed": r.participants_imputed or None,
            "submissions": r.submissions_eff,
            "submissions_basis": r.submissions_basis,
            "hours": r.hours,
            "hours_basis": r.hours_basis,
            "cv_weight": r.cv,
            "cv_factor": 1 + CV_STEP * (r.cv - 1),
            "deadline_factor": r.deadline_mult,
            "p_win": r.p_win,
            "p_any": r.p_any,
        }
    )


def _num(x: float) -> str:
    s = f"{x:,.0f}" if abs(x) >= 100 else f"{x:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", " ")


def formula(r: Ranked) -> dict:
    """A fórmula do rank-v3 (ou v2) com os números deste evento."""
    prize = r.prize_eur or 0.0
    if r.submissions_eff:
        comp, comp_label = r.submissions_eff, f"submissões previstas ({r.submissions_basis})"
    else:
        comp = float(r.participants_eff or 0)
        comp_label = "inscritos (mínimo 30" + (", imputados)" if r.participants_imputed else ")")
    hours = r.hours or 0.0
    cv = 1 + CV_STEP * (r.cv - 1)
    value = prize / comp / hours * cv * r.deadline_mult if comp and hours else 0.0
    text = (
        f"{_num(prize)} € ÷ {_num(comp)} {comp_label} ÷ {_num(hours)} h ({r.hours_basis}) "
        f"× {_num(cv)} (CV {r.cv}) × {_num(r.deadline_mult)} (prazo) = {value:.6f}"
    )
    steps = [
        {
            "factor": "prize_eur",
            "value": prize,
            "note": "prémio total convertido pelo câmbio do BCE",
        },
        {"factor": "competitors", "value": comp, "note": comp_label},
        {"factor": "hours", "value": hours, "note": r.hours_basis},
        {"factor": "cv_factor", "value": cv, "note": f"1 + 0,25 × (peso {r.cv} − 1)"},
        {"factor": "deadline_factor", "value": r.deadline_mult, "note": _deadline_note(r)},
    ]
    if not prize:
        steps[0]["note"] = "sem prémio em dinheiro conhecido: o score é 0"
    return {"formula": text, "score": r.score, "rank": r.rank, "steps": steps, "why": why(r)}


def _deadline_note(r: Ranked) -> str:
    if r.deadline_mult == 1.0:
        return f"sem penalização (faltam {r.days_left} dias)" if r.days_left is not None else "—"
    if r.deadline_mult == rank.LAST_MINUTE_MULT:
        return "faltam menos de 2 dias"
    return "o prazo cai num dia indisponível do perfil, ou até 2 dias depois"


def _order(r: Ranked) -> tuple:
    ranked = r.status in OPEN_STATUSES and r.rank is not None
    return (0 if ranked else 1, r.rank or 0, r.deadline or "9999", fold(r.item.name))


def _haystack(r: Ranked) -> str:
    it = r.item
    parts = [it.name, event_id(r), *it.organizers, *it.themes, it.location or ""]
    return " | ".join(fold(p) for p in parts if p)


def clean_text(raw: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    return re.sub(r"\s+", " ", text).strip()


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n] + f"… [+{len(s) - n} caracteres]"


def _cell(v: Any) -> Any:
    if isinstance(v, bytes):
        return f"<blob de {len(v)} bytes>"
    if isinstance(v, str):
        return _cut(v, SQL_CELL_MAX)
    return v


def _compact(d: dict) -> dict:
    """Sem chaves vazias: menos tokens para o Claude ler."""
    return {k: v for k, v in d.items() if v is not None and v != [] and v != {}}


def _jsonable(v: Any) -> Any:
    if isinstance(v, datetime):
        return _iso(v)
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, list | tuple | set | frozenset):
        return [_jsonable(x) for x in v]
    if is_dataclass(v) and not isinstance(v, type):
        return _jsonable(asdict(v))
    return v


# Comentários iniciais permitidos; depois, SELECT ou WITH. O resto é recusado pelo
# authorizer de qualquer forma (connect_readonly): isto só dá uma mensagem clara.
_SQL_START = re.compile(r"^\s*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*(?:select|with)\b", re.I | re.S)


def dumps(obj: Any) -> str:
    return json.dumps(_jsonable(obj), ensure_ascii=False, separators=(",", ":"))


# ── O servidor MCP ────────────────────────────────────────────────────────────


def build_server(radar: Radar):
    """As ferramentas e os recursos sobre um `Radar`. Precisa do grupo `mcp`."""
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    from radar import __version__

    server = MCPServer(
        name="hackathon-radar",
        title="Hackathon Radar",
        instructions=INSTRUCTIONS,
        version=__version__,
    )
    read_only = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)

    def tool(fn):
        return server.tool(annotations=read_only, structured_output=False)(fn)

    def run(call) -> str:
        """Erros previstos (id ambíguo, SQL recusado…) chegam ao modelo com a mensagem.
        Sem o ToolError, o SDK trata-os como crash e o modelo só lê "Error executing tool"."""
        try:
            return dumps(call())
        except (ValueError, LookupError, sqlite3.Error) as e:
            raise ToolError(str(e)) from e

    @tool
    def top(
        n: int = 10,
        status: str = "open",
        format: str | None = None,
        max_days: int | None = None,
        source: str | None = None,
        min_prize_eur: float | None = None,
    ) -> str:
        """O ranking pessoal, do melhor para o pior.

        status: "open" (abertos e a fechar, o ranking), "all", ou um estado
        (closing, closed, past, ineligible, unavailable, declined, duplicate).
        format: remote, in_person ou hybrid. max_days: prazo até N dias.
        source: a fonte (unstop, luma, kaggle…). min_prize_eur: prémio mínimo em EUR.
        """
        return run(lambda: radar.top(n, status, format, max_days, source, min_prize_eur))

    @tool
    def event(query: str, with_text: bool = False) -> str:
        """Tudo sobre um evento: factos, parcelas do score, notas, extração e decisões.

        query: o id "fonte:id" ou parte do nome. with_text: junta o texto da fonte
        (até 4 000 caracteres), para perguntas sobre regras ou como funciona.
        """
        return run(lambda: radar.event(query, with_text))

    @tool
    def explain(query: str) -> str:
        """Porque é que um evento está nesta posição: a fórmula com os números dele,
        cada fator com a sua origem e os vizinhos no ranking. Num evento fora do
        ranking, o motivo (não elegível, fechado, duplicado…)."""
        return run(lambda: radar.explain(query))

    @tool
    def search(text: str, limit: int = 20) -> str:
        """Procura no nome, no id, nos organizadores, nos temas e no local (sem acentos)."""
        return run(lambda: radar.search(text, limit))

    @tool
    def deadlines(days: int = 14) -> str:
        """Os eventos do ranking cujo prazo (inscrição ou submissão) cai nos próximos N dias."""
        return run(lambda: radar.deadlines(days))

    @tool
    def compare(queries: list[str]) -> str:
        """Compara até 6 eventos lado a lado, com as parcelas do score de cada um."""
        return run(lambda: radar.compare(queries))

    @tool
    def stats() -> str:
        """Contagens: estados, fontes, motivos de não elegibilidade, prémios abertos."""
        return run(lambda: radar.stats())

    @tool
    def health() -> str:
        """A saúde do pipeline: o último run de cada fonte, erros, latências e alertas."""
        return run(lambda: radar.health())

    @tool
    def sql(query: str, limit: int = 200) -> str:
        """Uma consulta SQL de leitura (SELECT ou WITH) à base SQLite, para o que as
        outras ferramentas não cobrem. Tabelas: hackathons, raw_snapshots, runs,
        predictions, decisions, extractions, rejected, past_events (ver radar://blueprint).
        Qualquer escrita é recusada. Até 1 000 linhas; textos longos vêm cortados."""
        return run(lambda: radar.sql(query, limit))

    @server.resource(
        "radar://blueprint",
        name="blueprint",
        description="O significado de cada coluna da base (docs/BLUEPRINT.md)",
        mime_type="text/markdown",
    )
    def blueprint() -> str:
        return (REPO / "docs" / "BLUEPRINT.md").read_text(encoding="utf-8")

    @server.resource(
        "radar://formula",
        name="formula",
        description="A fórmula do ranking e o porquê de cada fator (radar/rank.py)",
        mime_type="text/markdown",
    )
    def ranking_formula() -> str:
        return rank.__doc__ or ""

    @server.resource(
        "radar://perfil",
        name="perfil",
        description="O perfil usado no ranking: locais, formatos, dias indisponíveis, pesos de CV",
        mime_type="application/json",
    )
    def perfil() -> str:
        return dumps(radar.profile_summary())

    return server
