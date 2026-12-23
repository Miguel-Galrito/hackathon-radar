"""Corre a extração sobre os itens que mudaram, com failover entre fornecedores.

Idempotência (CLAUDE.md regra 6): a LLM só é chamada para um item se ainda não
há uma extração `ok` ou `invalid` para o seu `content_hash` atual e a versão do
prompt, por qualquer fornecedor da cadeia. Um 2.º run seguido faz 0 chamadas.
Uma extração `error` (rede, 5xx, quota) volta a ser tentada no run seguinte.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from radar.enrich.llm import LLM, CallResult, MissingKey, QuotaExhausted
from radar.enrich.schema import PROMPT_VERSION, Extraction
from radar.enrich.source_text import SourceText


@dataclass
class RunStats:
    candidates: int = 0
    skipped: int = 0  # já extraídos com este content_hash
    calls: int = 0  # itens enviados a um fornecedor (com retries e reparação dentro)
    ok: int = 0
    invalid: int = 0
    error: int = 0
    failovers: int = 0
    unavailable: list[str] = field(default_factory=list)  # fornecedores sem chave ou sem quota
    latencies_ms: list[int] = field(default_factory=list)
    by_provider: Counter[str] = field(default_factory=Counter)

    def p95_ms(self) -> int | None:
        return percentile(self.latencies_ms, 0.95)


def percentile(values: list[int], q: float) -> int | None:
    """Nearest-rank, como no Go (o p95 de 10 valores é o 10.º)."""
    if not values:
        return None
    s = sorted(values)
    k = max(1, -(-int(q * len(s) * 1000) // 1000))  # ceil sem floats estranhos
    return s[min(k, len(s)) - 1]


def done_keys(
    conn: sqlite3.Connection, chain: list[LLM], prompt_version: str = PROMPT_VERSION
) -> set[tuple[str, str, str]]:
    names = [(llm.provider.name, llm.provider.model) for llm in chain]
    out = set()
    for r in conn.execute(
        "SELECT source, source_id, content_hash, provider, model FROM extractions "
        "WHERE prompt_version = ? AND status IN ('ok', 'invalid')",
        (prompt_version,),
    ):
        if (r["provider"], r["model"]) in names:
            out.add((r["source"], r["source_id"], r["content_hash"]))
    return out


def run(
    conn: sqlite3.Connection,
    texts: list[SourceText],
    chain: list[LLM],
    *,
    now: datetime | None = None,
    limit: int | None = None,
    max_seconds: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> RunStats:
    """`limit` e `max_seconds` param a corrida; o que falta fica para a seguinte."""
    t0 = clock()
    stats = RunStats(candidates=len(texts))
    done = done_keys(conn, chain, chain[0].prompt_version if chain else PROMPT_VERSION)
    alive = list(chain)
    for st in texts:
        if (st.source, st.source_id, st.content_hash) in done:
            stats.skipped += 1
            continue
        if limit is not None and stats.calls >= limit:
            break
        if max_seconds is not None and clock() - t0 >= max_seconds:
            stats.unavailable.append(f"tempo esgotado ({max_seconds / 60:.0f} min)")
            break
        if not alive:
            break
        tried = False
        for i, llm in enumerate(list(alive)):
            try:
                res = llm.extract(st)
            except (QuotaExhausted, MissingKey) as e:
                alive.remove(llm)
                stats.unavailable.append(f"{llm.provider.name}: {e}")
                continue
            tried = True
            stats.calls += 1
            stats.by_provider[llm.provider.name] += 1
            if i > 0:
                stats.failovers += 1
            save(conn, st, llm, res, now or datetime.now(UTC))
            if res.status != "error":
                stats.latencies_ms.append(res.latency_ms)
                if res.status == "ok":
                    stats.ok += 1
                else:
                    stats.invalid += 1
                break
        else:
            if tried:
                stats.error += 1
    return stats


def save(
    conn: sqlite3.Connection, st: SourceText, llm: LLM, res: CallResult, now: datetime
) -> None:
    ts = now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    output = res.output.model_dump_json() if res.output is not None else None
    with conn:
        conn.execute(
            """INSERT INTO extractions
               (source, source_id, content_hash, provider, model, prompt_version, status, output,
                quotes_total, quotes_found, latency_ms, attempts, http_429, input_tokens,
                output_tokens, error, created_at, raw)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (source, source_id, content_hash, provider, model, prompt_version)
               DO UPDATE SET status = excluded.status, output = excluded.output,
                 quotes_total = excluded.quotes_total, quotes_found = excluded.quotes_found,
                 latency_ms = excluded.latency_ms, attempts = excluded.attempts,
                 http_429 = excluded.http_429, input_tokens = excluded.input_tokens,
                 output_tokens = excluded.output_tokens, error = excluded.error,
                 created_at = excluded.created_at, raw = excluded.raw""",
            (
                st.source, st.source_id, st.content_hash, llm.provider.name, llm.provider.model,
                llm.prompt_version, res.status, output, res.quotes_total, res.quotes_found,
                res.latency_ms, res.attempts, res.http_429, res.input_tokens, res.output_tokens,
                res.error, ts, res.raw,
            ),
        )  # fmt: skip


@dataclass
class ReverifyStats:
    rows: int = 0
    changed: int = 0
    without_raw: int = 0
    quotes_total: int = 0
    quotes_found: int = 0


def reverify(
    conn: sqlite3.Connection,
    texts: list[SourceText],
    provider: str,
    model: str,
    prompt_version: str = PROMPT_VERSION,
) -> ReverifyStats:
    """Volta a verificar as citações das respostas guardadas (coluna raw), sem
    chamar o modelo. Serve para quando o verificador muda (D39)."""
    from radar.enrich.llm import CallResult, parse, verify_into

    by_key = {(t.source, t.source_id, t.content_hash): t for t in texts}
    stats = ReverifyStats()
    rows = conn.execute(
        """SELECT id, source, source_id, content_hash, output, raw FROM extractions
           WHERE provider = ? AND model = ? AND prompt_version = ? AND status = 'ok'""",
        (provider, model, prompt_version),
    ).fetchall()
    with conn:
        for r in rows:
            st = by_key.get((r["source"], r["source_id"], r["content_hash"]))
            if st is None:
                continue
            stats.rows += 1
            if not r["raw"]:
                stats.without_raw += 1
                continue
            res = CallResult(status="ok")
            verify_into(res, parse(r["raw"]), st.text)
            stats.quotes_total += res.quotes_total
            stats.quotes_found += res.quotes_found
            out = res.output.model_dump_json()
            if out != r["output"]:
                stats.changed += 1
            conn.execute(
                "UPDATE extractions SET output = ?, quotes_total = ?, quotes_found = ?, "
                "error = ? WHERE id = ?",
                (out, res.quotes_total, res.quotes_found, res.error, r["id"]),
            )
    return stats


def load_current(
    conn: sqlite3.Connection,
    models: list[tuple[str, str]],
    prompt_version: str = PROMPT_VERSION,
) -> dict[tuple[str, str], Extraction]:
    """As extrações ok do content_hash atual de cada item, pela ordem de `models`
    (o adotado primeiro, depois o failover)."""
    rank = {m: i for i, m in enumerate(models)}
    best: dict[tuple[str, str], tuple[int, Extraction]] = {}
    rows = conn.execute(
        """SELECT e.source, e.source_id, e.provider, e.model, e.output FROM extractions e
           JOIN hackathons h ON h.source = e.source AND h.source_id = e.source_id
                            AND h.content_hash = e.content_hash
           WHERE e.status = 'ok' AND e.prompt_version = ?""",
        (prompt_version,),
    )
    for r in rows:
        pos = rank.get((r["provider"], r["model"]))
        if pos is None:
            continue
        key = (r["source"], r["source_id"])
        if key not in best or pos < best[key][0]:
            best[key] = (pos, Extraction.model_validate(json.loads(r["output"])))
    return {k: v for k, (_, v) in best.items()}
