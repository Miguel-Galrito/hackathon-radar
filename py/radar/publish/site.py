"""Dados da página pública (GitHub Pages): só factos, com link e atribuição (D28, D72).

O site (`web/`, Vue) só desenha o que este módulo exporta. As regras dos termos
ficam aqui, testadas, e não no JavaScript:
- só entram as fontes de `PUBLISHABLE` (publicar = permitido ou cinzento a
  favor, docs/TERMOS.md). É uma allowlist: uma fonte nova fica de fora até ser
  acrescentada aqui, depois de lidos os termos. MLH, Zindi, Topcoder, HackQuest,
  Kaggle e as páginas vigiadas (HackUPC, NASA) não entram;
- só factos: nome, datas, formato e local, prémio total, prazo e link para a
  página original (TERMOS, "O que a página pública mostra"). Nada de
  descrições, resumos da LLM, temas, logótipos, imagens ou inscritos. Os
  números do "porquê" do rank são nossos (câmbio, submissões previstas, horas);
- cada evento leva a fonte, e as fontes que pedem crédito (Hack Club,
  hackathonmaxxing) e os agregadores (dev.events) levam-no também;
- o ranking usa o perfil genérico (perfil.example.yaml), sem dados pessoais.

Cada evento tem só as chaves de `EVENT_KEYS` e `WHY_KEYS`; os testes falham se
aparecer outra.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from radar.publish import health as health_mod
from radar.rank import CV_STEP, OPEN_STATUSES, Ranked
from radar.text import local_day, parse_when


@dataclass(frozen=True)
class Attribution:
    label: str  # nome da fonte na página
    credit: str | None = None  # texto do crédito pedido pela fonte
    credit_url: str | None = None


PUBLISHABLE: dict[str, Attribution] = {
    "devfolio": Attribution("Devfolio"),
    "unstop": Attribution("Unstop"),
    "luma": Attribution("Luma"),
    "tecnico": Attribution("Técnico"),
    "hackster": Attribution("Hackster"),
    "hackclub": Attribution(
        "Hack Club", "Hack Club Hackathons", "https://hackathons.hackclub.com/"
    ),
    "hackathonmaxxing": Attribution(
        "hackathonmaxxing", "via hackathonmaxxing.com", "https://www.hackathonmaxxing.com/"
    ),
    # dev.events: sem página de termos; o FAQ convida a seguir o RSS. Cinzento a favor,
    # com crédito, porque é um agregador e os factos vêm da curadoria deles (D59).
    "devevents": Attribution("dev.events", "via dev.events", "https://dev.events/"),
}

SCHEMA_VERSION = 1

EVENT_KEYS = (
    "position",
    "name",
    "url",
    "source",
    "kind",
    "status",
    "starts_on",
    "ends_on",
    "deadline",
    "deadline_kind",
    "days_left",
    "format",
    "location",
    "prize",
    "score",
    "why",
)
PRIZE_KEYS = ("amount", "currency", "eur")
WHY_KEYS = (
    "submissions",
    "submissions_basis",
    "hours",
    "hours_basis",
    "cv_factor",
    "deadline_factor",
    "p_win",
)

# Os motivos do rank.py estão em português; o site é em inglês (D72), por isso
# saem como códigos e o `web/src/content/fields.ts` dá-lhes o texto.
_HOURS_BASIS = {
    "duração do evento": "event_duration",
    "regra para remotos": "rule_online",
    "regra para competições de ML": "rule_ml",
    "LLM, com citação": "llm",
}
_SUBMISSIONS_BASIS = {
    "modelo de concorrência": "model",
    "mediana das competições de ML do histórico": "ml_median",
    "equipas no leaderboard": "leaderboard",
}


def publishable(ranked: list[Ranked]) -> list[Ranked]:
    rows = [r for r in ranked if r.status in OPEN_STATUSES and r.item.source in PUBLISHABLE]
    return sorted(rows, key=lambda r: r.rank or 0)


def _code(table: dict[str, str], value: str | None) -> str | None:
    if not value:
        return None
    return table.get(value, "other")


def _day(s: str | None, *, end: bool = False) -> str | None:
    dt = parse_when(s, end=end)
    return local_day(dt).isoformat() if dt else None


def _event(position: int, r: Ranked) -> dict:
    it = r.item
    physical = it.format in ("in_person", "hybrid")
    prize = None
    if it.prize_total:
        prize = {"amount": it.prize_total, "currency": it.prize_currency, "eur": r.prize_eur}
    why = {
        "submissions": r.submissions_eff,
        "submissions_basis": _code(_SUBMISSIONS_BASIS, r.submissions_basis),
        "hours": r.hours,
        "hours_basis": _code(_HOURS_BASIS, r.hours_basis),
        "cv_factor": round(1 + CV_STEP * (r.cv - 1), 2),
        "deadline_factor": r.deadline_mult,
        "p_win": r.p_win,
    }
    return {
        "position": position,
        "name": it.name,
        "url": it.url,
        "source": it.source,
        "kind": it.kind,
        "status": r.status,
        "starts_on": _day(it.starts_at),
        "ends_on": _day(it.ends_at, end=True),
        "deadline": r.deadline,
        "deadline_kind": r.deadline_kind,
        "days_left": r.days_left,
        "format": it.format,
        "location": it.location if physical else None,
        "prize": prize,
        "score": r.score,
        "why": why,
    }


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def export_ranking(
    ranked: list[Ranked], *, generated_at: datetime, fx_day: str, model: str
) -> dict:
    """O `ranking.json`: os eventos publicáveis, pela ordem do rank, e o contexto."""
    rows = publishable(ranked)
    events = [_event(i, r) for i, r in enumerate(rows, start=1)]
    per_source: dict[str, int] = {}
    for e in events:
        per_source[e["source"]] = per_source.get(e["source"], 0) + 1
    hidden = sum(
        1 for r in ranked if r.status in OPEN_STATUSES and r.item.source not in PUBLISHABLE
    )
    sources = [
        {
            "id": sid,
            "label": a.label,
            "credit": a.credit,
            "credit_url": a.credit_url,
            "events": per_source.get(sid, 0),
        }
        for sid, a in PUBLISHABLE.items()
    ]
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": _utc(generated_at),
        "fx_day": fx_day,
        "model": model,
        "counts": {"published": len(events), "hidden_by_terms": hidden},
        "sources": sources,
        "events": events,
    }


def _ms(v: int | None) -> int | None:
    return int(v) if v is not None else None


def export_health(h: health_mod.Health) -> dict:
    """O `health.json`: só dados do próprio pipeline (D64), como a saude.html.

    As mensagens de erro vêm do Go, em português, já limpas pelo `clean_message`;
    o site mostra-as como linhas de log.
    """
    now = h.generated_at
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": _utc(now),
        "last_execution": _utc(h.last_execution) if h.last_execution else None,
        "first_run": _utc(h.first_run) if h.first_run else None,
        "total_runs": h.total_runs,
        "total_executions": h.total_executions,
        "silent_after_hours": int(health_mod.SILENT_AFTER.total_seconds() // 3600),
        "alerts": [
            {
                "level": "alert" if a.level == "alerta" else "warning",
                "source": a.source,
                "message": a.message,
            }
            for a in h.alerts
        ],
        "sources": [
            {
                "source": s.source,
                "publishable": s.source in PUBLISHABLE,
                "state": s.state,
                "last_run": _utc(s.last.started_at),
                "seen": s.last.items_seen,
                "new": s.last.items_new,
                "changed": s.last.items_changed,
                "errors": s.last.errors,
                "requests": s.last.http_requests,
                "retries": s.last.http_retries,
                "p50_ms": _ms(s.last.p50_ms),
                "p95_ms": _ms(s.last.p95_ms),
                "duration_ms": _ms(s.last.duration_ms),
                "runs_30d": s.runs_window,
                "failed_30d": s.failed_window,
            }
            for s in h.sources
        ],
        "executions": [
            {
                "started_at": _utc(e.started_at),
                "duration_ms": int((e.finished_at - e.started_at).total_seconds() * 1000)
                if e.finished_at
                else None,
                "sources": e.sources,
                "failed": e.failed,
                "seen": e.seen,
                "new": e.new,
                "changed": e.changed,
            }
            for e in h.executions
        ],
        "llm": [
            {
                "provider": u.provider,
                "model": u.model,
                "prompt": u.prompt_version,
                "calls": u.calls,
                "ok": u.ok,
                "invalid": u.invalid,
                "error": u.error,
                "http_429": u.http_429,
                "p50_ms": u.p50_ms,
                "p95_ms": u.p95_ms,
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
            }
            for u in h.llm
        ],
    }


def dumps(data: dict) -> str:
    """JSON determinista: a mesma entrada dá os mesmos bytes."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def write_data(out_dir: Path, ranking: dict, health: dict) -> list[Path]:
    """Escreve `data/ranking.json` e `data/health.json` dentro de `out_dir`."""
    data = out_dir / "data"
    data.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, payload in (("ranking.json", ranking), ("health.json", health)):
        p = data / name
        p.write_text(dumps(payload), encoding="utf-8")
        paths.append(p)
    return paths
