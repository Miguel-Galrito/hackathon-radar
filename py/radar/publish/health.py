"""Página de saúde do pipeline (Fase 5, D64).

Mostra, por fonte, o último run do ingest (tabela `runs`, escrita pelo Go), as
últimas execuções e as chamadas à LLM (tabela `extractions`).

Só dados do próprio pipeline: estados, contagens, latências e as nossas
mensagens de erro. Nunca nomes de eventos, descrições ou outro conteúdo das
fontes. Por isso a página pode listar também as fontes que não se publicam
(Kaggle, MLH…): de cada uma só se diz quantos itens o nosso ingest viu.

Uma linha de alerta por fonte quando:
- o último run falhou (`error`) ou a guarda o parou (`guard_failed`);
- o último run ficou em `running` mais de 2 h (o processo morreu a meio);
- o último run correu bem, mas a fonte devolveu 0 itens;
- a fonte não corre há mais de 36 h, contadas até à última execução.
As falhas parciais (D21) dão um aviso, não um alerta.
"""

from __future__ import annotations

import math
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import escape

from radar.text import LISBON, fmt_day, local_day, parse_when

STALE_RUNNING = timedelta(hours=2)  # o ingest todo demora ~7 min (D60)
SILENT_AFTER = timedelta(hours=36)  # o cron é diário: 36 h = um dia falhado e mais uma folga
WINDOW = timedelta(days=30)  # taxa de falha; uma fonte sem runs há mais tempo sai da página
LLM_WINDOW = timedelta(days=7)
EXECUTIONS_SHOWN = 10
MESSAGE_MAX = 200

FAILED = frozenset({"error", "guard_failed", "interrupted"})

_STATE_PT = {
    "ok": "ok",
    "error": "falhou",
    "guard_failed": "guarda",
    "interrupted": "interrompido",
    "running": "a correr",
}


@dataclass(frozen=True)
class Run:
    run_id: str
    source: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    items_seen: int
    items_new: int
    items_changed: int
    items_unchanged: int
    errors: int
    http_requests: int
    http_retries: int
    p50_ms: int | None
    p95_ms: int | None
    duration_ms: int | None
    error_message: str | None

    def state(self, now: datetime) -> str:
        """O estado gravado, mas um `running` antigo passa a `interrupted`."""
        if self.status == "running" and now - self.started_at > STALE_RUNNING:
            return "interrupted"
        return self.status


@dataclass(frozen=True)
class SourceHealth:
    source: str
    last: Run
    state: str
    runs_window: int  # runs nos 30 dias até à última execução
    failed_window: int


@dataclass(frozen=True)
class Alert:
    level: str  # "alerta" ou "aviso"
    source: str
    message: str


@dataclass(frozen=True)
class Execution:
    run_id: str
    started_at: datetime
    finished_at: datetime | None
    sources: int
    failed: int
    seen: int
    new: int
    changed: int


@dataclass(frozen=True)
class LLMUsage:
    provider: str
    model: str
    prompt_version: str
    calls: int
    ok: int
    invalid: int
    error: int
    attempts: int
    http_429: int
    p50_ms: int | None
    p95_ms: int | None
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Health:
    generated_at: datetime
    sources: list[SourceHealth]
    alerts: list[Alert]
    executions: list[Execution]  # as mais recentes primeiro
    llm: list[LLMUsage]
    total_runs: int
    total_executions: int
    first_run: datetime | None
    last_execution: datetime | None


def percentile(values: list[int], p: float) -> int | None:
    """Nearest-rank, igual ao `httpx.Stats.Percentile` do Go."""
    if not values:
        return None
    s = sorted(values)
    rank = min(max(math.ceil(p / 100 * len(s)), 1), len(s))
    return s[rank - 1]


_URL_QUERY = re.compile(r"(https?://[^\s?#]+)[?#]\S*")


def clean_message(msg: str | None, limit: int = MESSAGE_MAX) -> str:
    """A mensagem de erro do Go, curta e sem query strings nos URLs.

    As mensagens são nossas ("HTTP 403 em <url>"), mas um URL pode levar
    parâmetros que não interessam a ninguém, e uma fonte futura pode pôr uma
    chave na query. Corta-se tudo depois do `?`.
    """
    if not msg:
        return ""
    msg = _URL_QUERY.sub(r"\1?…", msg)
    msg = " ".join(msg.split())
    return msg if len(msg) <= limit else msg[: limit - 1] + "…"


def _dt(s: str | None) -> datetime | None:
    return parse_when(s) if s else None


def _load_runs(conn: sqlite3.Connection) -> list[Run]:
    rows = conn.execute(
        """SELECT run_id, source, started_at, finished_at, status, items_seen, items_new,
                  items_changed, items_unchanged, errors, http_requests, http_retries,
                  latency_p50_ms, latency_p95_ms, duration_ms, error_message
           FROM runs ORDER BY started_at, id"""
    ).fetchall()
    out = []
    for r in rows:
        started = _dt(r[2])
        if started is None:
            continue
        out.append(Run(r[0], r[1], started, _dt(r[3]), *r[4:]))
    return out


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    q = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?"
    return conn.execute(q, (name,)).fetchone() is not None


def _load_llm(conn: sqlite3.Connection, now: datetime) -> list[LLMUsage]:
    if not _has_table(conn, "extractions"):
        return []
    cutoff = now - LLM_WINDOW
    groups: dict[tuple[str, str, str], list[tuple]] = defaultdict(list)
    for r in conn.execute(
        """SELECT provider, model, prompt_version, status, latency_ms, attempts, http_429,
                  input_tokens, output_tokens, created_at FROM extractions"""
    ):
        created = _dt(r[9])
        if created is not None and created >= cutoff:
            groups[(r[0], r[1], r[2])].append(r)
    out = []
    for (provider, model, prompt), rows in sorted(groups.items()):
        lat = [r[4] for r in rows if r[4] is not None]
        out.append(
            LLMUsage(
                provider=provider,
                model=model,
                prompt_version=prompt,
                calls=len(rows),
                ok=sum(1 for r in rows if r[3] == "ok"),
                invalid=sum(1 for r in rows if r[3] == "invalid"),
                error=sum(1 for r in rows if r[3] == "error"),
                attempts=sum(r[5] or 0 for r in rows),
                http_429=sum(r[6] or 0 for r in rows),
                p50_ms=percentile(lat, 50),
                p95_ms=percentile(lat, 95),
                input_tokens=sum(r[7] or 0 for r in rows),
                output_tokens=sum(r[8] or 0 for r in rows),
            )
        )
    return out


def _ago(delta: timedelta) -> str:
    hours = delta.total_seconds() / 3600
    return f"{hours:.0f} h" if hours < 48 else f"{hours / 24:.0f} dias"


def _alert_for(s: SourceHealth, latest: datetime) -> Alert | None:
    last = s.last
    reasons: list[str] = []
    msg = clean_message(last.error_message)
    if s.state == "error":
        reasons.append(f"falhou: {msg}" if msg else "falhou")
    elif s.state == "guard_failed":
        reasons.append(f"a guarda parou o run: {msg}" if msg else "a guarda parou o run")
    elif s.state == "interrupted":
        reasons.append(f"o run de {fmt_when(last.started_at)} ficou a meio (sem fim gravado)")
    elif s.state == "ok" and last.items_seen == 0:
        reasons.append("0 itens no último run")
    silent = latest - last.started_at
    if silent > SILENT_AFTER:
        reasons.append(f"sem runs há {_ago(silent)} (o último foi a {fmt_when(last.started_at)})")
    level = "alerta" if reasons else "aviso"
    if s.state == "ok" and last.errors > 0:
        what = "1 falha parcial" if last.errors == 1 else f"{last.errors} falhas parciais"
        reasons.append(f"{what}: {msg}" if msg else what)
    return Alert(level, s.source, "; ".join(reasons)) if reasons else None


def collect(conn: sqlite3.Connection, now: datetime) -> Health:
    runs = _load_runs(conn)
    latest = max((r.started_at for r in runs), default=None)
    by_source: dict[str, list[Run]] = defaultdict(list)
    for r in runs:
        by_source[r.source].append(r)

    sources: list[SourceHealth] = []
    alerts: list[Alert] = []
    if latest is not None:
        since = latest - WINDOW
        for name in sorted(by_source):
            rs = by_source[name]
            last = rs[-1]
            if last.started_at < since:
                continue  # fonte retirada ou parada há mais de 30 dias
            recent = [r for r in rs if r.started_at >= since]
            s = SourceHealth(
                source=name,
                last=last,
                state=last.state(now),
                runs_window=len(recent),
                failed_window=sum(1 for r in recent if r.state(now) in FAILED),
            )
            sources.append(s)
            if (a := _alert_for(s, latest)) is not None:
                alerts.append(a)
    alerts.sort(key=lambda a: (a.level != "alerta", a.source))

    by_exec: dict[str, list[Run]] = defaultdict(list)
    for r in runs:
        by_exec[r.run_id].append(r)
    executions = []
    for run_id, rs in by_exec.items():
        ends = [r.finished_at for r in rs]
        executions.append(
            Execution(
                run_id=run_id,
                started_at=min(r.started_at for r in rs),
                finished_at=None if None in ends else max(e for e in ends if e),
                sources=len(rs),
                failed=sum(1 for r in rs if r.state(now) in FAILED),
                seen=sum(r.items_seen for r in rs),
                new=sum(r.items_new for r in rs),
                changed=sum(r.items_changed for r in rs),
            )
        )
    executions.sort(key=lambda e: e.started_at, reverse=True)

    return Health(
        generated_at=now,
        sources=sources,
        alerts=alerts,
        executions=executions[:EXECUTIONS_SHOWN],
        llm=_load_llm(conn, now),
        total_runs=len(runs),
        total_executions=len(executions),
        first_run=runs[0].started_at if runs else None,
        last_execution=latest,
    )


# ── Apresentação ─────────────────────────────────────────────────────


def fmt_when(dt: datetime) -> str:
    local = dt.astimezone(LISBON)
    return f"{fmt_day(local.date())}, {local:%H:%M}"


def fmt_ms(ms: int | None) -> str:
    if ms is None:
        return "—"
    if ms < 1000:
        return f"{ms} ms"
    if ms < 60_000:
        return f"{ms / 1000:.1f} s".replace(".", ",")
    m, s = divmod(round(ms / 1000), 60)
    return f"{m} min {s} s"


def _n(v: int) -> str:
    return f"{v:,}".replace(",", " ")


def _span_ms(e: Execution) -> int | None:
    if e.finished_at is None:
        return None
    return int((e.finished_at - e.started_at).total_seconds() * 1000)


def alert_lines(h: Health, *, github: bool = False) -> list[str]:
    """Uma linha por alerta, para o log. No Actions, como anotações do run."""
    out = []
    for a in h.alerts:
        if github:
            kind = "error" if a.level == "alerta" else "warning"
            out.append(f"::{kind} title={_gh_prop('saúde: ' + a.source)}::{_gh_data(a.message)}")
        else:
            out.append(f"{a.level}: {a.source}: {a.message}")
    return out


def _gh_data(s: str) -> str:
    """Escapa a mensagem de um comando do Actions: uma linha só, sem comandos novos."""
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _gh_prop(s: str) -> str:
    """Escapa o valor de uma propriedade (o título), onde `:` e `,` também contam."""
    return _gh_data(s).replace(":", "%3A").replace(",", "%2C")


# A folha de estilo da antiga página principal (D28). Desde a D72 o site público é o
# `web/` (Vue) e a saude.html fica só para uso local (`radar-py health`).
CSS = """
:root{--bg:#fbfaf8;--fg:#1f1d1a;--muted:#6b665e;--line:#e6e2dc;--accent:#1f3b66;--row:#f4f1ec}
@media (prefers-color-scheme:dark){:root{--bg:#161514;--fg:#ece8e2;--muted:#a19b92;
--line:#2c2a27;--accent:#8fb3ff;--row:#1d1c1a}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1080px;margin:0 auto;padding:32px 16px 48px}
h1{font-size:26px;margin:0 0 4px;letter-spacing:-.01em}
p{margin:8px 0;color:var(--muted);max-width:70ch}
a{color:var(--accent)}
table{width:100%;border-collapse:collapse;margin-top:24px;font-size:14px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
tbody tr:hover{background:var(--row)}
td.num{white-space:nowrap;font-variant-numeric:tabular-nums}
footer{margin-top:32px;font-size:13px;color:var(--muted)}
@media (max-width:720px){
 thead{display:none}
 table,tbody,tr,td{display:block;width:100%}
 tr{border-bottom:1px solid var(--line);padding:10px 0}
 td{border:0;padding:2px 0}
 td[data-l]::before{content:attr(data-l) ": ";color:var(--muted)}
}
"""

_CSS_EXTRA = """
.alerts{list-style:none;padding:0;margin:16px 0}
.alerts li{padding:8px 12px;margin:6px 0;border-left:4px solid;background:var(--row)}
.alerts li.alerta{border-color:#c0392b}
.alerts li.aviso{border-color:#d68910}
.ok-line{padding:8px 12px;border-left:4px solid #1e8449;background:var(--row)}
td.st-ok{color:#1e8449}
td.st-error,td.st-guard_failed,td.st-interrupted{color:#c0392b;font-weight:600}
h2{font-size:18px;margin:32px 0 0}
"""


def _source_row(s: SourceHealth) -> str:
    r = s.last
    retries = f" ({r.http_retries} retries)" if r.http_retries else ""
    cells = [
        f'<td class="name">{escape(s.source)}</td>',
        f'<td data-l="Último run">{escape(fmt_when(r.started_at))}</td>',
        f'<td data-l="Estado" class="st-{escape(s.state)}">{escape(_STATE_PT[s.state])}</td>',
        f'<td data-l="Vistos" class="num">{_n(r.items_seen)}</td>',
        f'<td data-l="Novos" class="num">{_n(r.items_new)}</td>',
        f'<td data-l="Mudados" class="num">{_n(r.items_changed)}</td>',
        f'<td data-l="Erros" class="num">{_n(r.errors)}</td>',
        f'<td data-l="Pedidos" class="num">{_n(r.http_requests)}{retries}</td>',
        f'<td data-l="p50" class="num">{fmt_ms(r.p50_ms)}</td>',
        f'<td data-l="p95" class="num">{fmt_ms(r.p95_ms)}</td>',
        f'<td data-l="Duração" class="num">{fmt_ms(r.duration_ms)}</td>',
        f'<td data-l="Falhas 30 d" class="num">{s.failed_window} de {s.runs_window}</td>',
    ]
    return "<tr>" + "".join(cells) + "</tr>"


def _execution_row(e: Execution) -> str:
    cells = [
        f'<td class="name">{escape(fmt_when(e.started_at))}</td>',
        f'<td data-l="Fontes" class="num">{e.sources}</td>',
        f'<td data-l="Com falha" class="num">{e.failed}</td>',
        f'<td data-l="Vistos" class="num">{_n(e.seen)}</td>',
        f'<td data-l="Novos" class="num">{_n(e.new)}</td>',
        f'<td data-l="Mudados" class="num">{_n(e.changed)}</td>',
        f'<td data-l="Duração" class="num">{fmt_ms(_span_ms(e))}</td>',
    ]
    return "<tr>" + "".join(cells) + "</tr>"


def _llm_row(u: LLMUsage) -> str:
    cells = [
        f'<td class="name">{escape(u.provider)} · {escape(u.model)}</td>',
        f'<td data-l="Prompt">{escape(u.prompt_version)}</td>',
        f'<td data-l="Chamadas" class="num">{_n(u.calls)}</td>',
        f'<td data-l="ok / inválidas / erro" class="num">{u.ok} / {u.invalid} / {u.error}</td>',
        f'<td data-l="Tentativas" class="num">{_n(u.attempts)}</td>',
        f'<td data-l="429" class="num">{_n(u.http_429)}</td>',
        f'<td data-l="p50" class="num">{fmt_ms(u.p50_ms)}</td>',
        f'<td data-l="p95" class="num">{fmt_ms(u.p95_ms)}</td>',
        f'<td data-l="Tokens" class="num">{_n(u.input_tokens)} / {_n(u.output_tokens)}</td>',
    ]
    return "<tr>" + "".join(cells) + "</tr>"


def render(h: Health) -> str:
    stamp = fmt_when(h.generated_at)
    if h.alerts:
        items = "\n".join(
            f'<li class="{a.level}"><strong>{escape(a.level.capitalize())} · '
            f"{escape(a.source)}</strong>: {escape(a.message)}</li>"
            for a in h.alerts
        )
        alerts = f'<ul class="alerts">\n{items}\n</ul>'
    else:
        alerts = '<p class="ok-line">Sem alertas: todas as fontes correram bem no último run.</p>'

    if h.last_execution is not None and h.first_run is not None:
        summary = (
            f"Última execução: {escape(fmt_when(h.last_execution))} (Lisboa). "
            f"Histórico na base: {_n(h.total_runs)} runs de fontes em "
            f"{_n(h.total_executions)} execuções, desde {escape(fmt_day(local_day(h.first_run)))}."
        )
    else:
        summary = "Ainda não há runs na base."

    sources = "\n".join(_source_row(s) for s in h.sources)
    executions = "\n".join(_execution_row(e) for e in h.executions)
    if h.llm:
        llm = (
            "<table>\n<thead><tr><th>Modelo</th><th>Prompt</th><th>Chamadas</th>"
            "<th>ok / inválidas / erro</th><th>Tentativas</th><th>429</th><th>p50</th>"
            "<th>p95</th><th>Tokens (entrada / saída)</th></tr></thead>\n<tbody>\n"
            + "\n".join(_llm_row(u) for u in h.llm)
            + "\n</tbody>\n</table>"
        )
    else:
        days = LLM_WINDOW.days
        llm = f"<p>Sem chamadas à LLM nos últimos {days} dias.</p>"

    return f"""<!DOCTYPE html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Saúde do pipeline · Hackathon Radar</title>
<meta name="robots" content="noindex">
<style>{CSS}{_CSS_EXTRA}</style>
</head>
<body>
<main>
<h1>Saúde do pipeline</h1>
<p>O último run de cada fonte, as últimas execuções e as chamadas à LLM. Só dados do
próprio pipeline (estados, contagens, latências e as nossas mensagens de erro), sem
conteúdo das fontes.</p>
<p>{summary}</p>
{alerts}
<h2>Fontes</h2>
<table>
<thead><tr><th>Fonte</th><th>Último run</th><th>Estado</th><th>Vistos</th><th>Novos</th>
<th>Mudados</th><th>Erros</th><th>Pedidos</th><th>p50</th><th>p95</th><th>Duração</th>
<th>Falhas 30 d</th></tr></thead>
<tbody>
{sources}
</tbody>
</table>
<h2>Últimas execuções</h2>
<table>
<thead><tr><th>Início</th><th>Fontes</th><th>Com falha</th><th>Vistos</th><th>Novos</th>
<th>Mudados</th><th>Duração</th></tr></thead>
<tbody>
{executions}
</tbody>
</table>
<h2>Chamadas à LLM (últimos {LLM_WINDOW.days} dias)</h2>
{llm}
<footer>
<p>Gerada a {escape(stamp)} (Lisboa). Alerta quando uma fonte falha, é parada pela
guarda, fica a meio, devolve 0 itens ou não corre há mais de
{SILENT_AFTER.total_seconds() / 3600:.0f} h. As falhas parciais dão um aviso.
p50 e p95 são as latências dos pedidos HTTP de cada run.</p>
</footer>
</main>
</body>
</html>
"""
