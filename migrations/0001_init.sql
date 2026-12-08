-- 0001: tabela de runs (observabilidade).
-- As tabelas raw_snapshots e hackathons chegam na Fase 1, com o docs/BLUEPRINT.md.

-- Uma linha por fonte e por execução de `radar ingest`.
CREATE TABLE runs (
    id               INTEGER PRIMARY KEY,
    run_id           TEXT    NOT NULL,              -- partilhado pelas fontes da mesma execução
    source           TEXT    NOT NULL,              -- ex.: devpost, devfolio, luma
    started_at       TEXT    NOT NULL,              -- RFC 3339, UTC
    finished_at      TEXT,
    status           TEXT    NOT NULL DEFAULT 'running'
                     CHECK (status IN ('running', 'ok', 'error', 'guard_failed')),
    items_seen       INTEGER NOT NULL DEFAULT 0,
    items_new        INTEGER NOT NULL DEFAULT 0,
    items_changed    INTEGER NOT NULL DEFAULT 0,
    items_unchanged  INTEGER NOT NULL DEFAULT 0,
    errors           INTEGER NOT NULL DEFAULT 0,
    http_requests    INTEGER NOT NULL DEFAULT 0,
    http_retries     INTEGER NOT NULL DEFAULT 0,
    latency_p50_ms   INTEGER,
    latency_p95_ms   INTEGER,
    duration_ms      INTEGER,
    error_message    TEXT,
    UNIQUE (run_id, source)
);

CREATE INDEX runs_source_started ON runs (source, started_at);
