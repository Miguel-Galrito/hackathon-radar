-- 0002: snapshots brutos e hackathons normalizados (Fase 1).
-- O significado de cada coluna, por fonte, está em docs/BLUEPRINT.md.

-- Uma linha por versão diferente do registo bruto de cada item.
-- Se o conteúdo não muda, não entra linha nova (ver content_hash).
CREATE TABLE raw_snapshots (
    source       TEXT NOT NULL,
    source_id    TEXT NOT NULL,
    content_hash TEXT NOT NULL,     -- sha256 do JSON canónico (chaves ordenadas)
    url          TEXT NOT NULL,     -- página do evento
    body         TEXT NOT NULL,     -- JSON canónico
    fetched_at   TEXT NOT NULL,     -- RFC 3339, UTC
    run_id       TEXT NOT NULL,
    PRIMARY KEY (source, source_id, content_hash)
);

-- O estado atual de cada item: upsert idempotente por (source, source_id).
CREATE TABLE hackathons (
    id                    INTEGER PRIMARY KEY,
    source                TEXT    NOT NULL,
    source_id             TEXT    NOT NULL,
    kind                  TEXT    NOT NULL CHECK (kind IN ('hackathon', 'ml_competition', 'watch')),
    name                  TEXT    NOT NULL,
    url                   TEXT    NOT NULL,
    organizers            TEXT    NOT NULL DEFAULT '[]',   -- array JSON
    format                TEXT    CHECK (format IN ('remote', 'in_person', 'hybrid')),
    location              TEXT,
    country_code          TEXT,                            -- ISO 3166-1 alfa-2
    starts_at             TEXT,                            -- AAAA-MM-DD ou RFC 3339 UTC
    ends_at               TEXT,
    registration_deadline TEXT,
    submission_deadline   TEXT,
    prize_total           INTEGER,                         -- unidades da moeda
    prize_currency        TEXT,                            -- ISO 4217
    prize_cash_count      INTEGER,
    participants          INTEGER,
    team_min              INTEGER,
    team_max              INTEGER,
    eligibility           TEXT,
    themes                TEXT    NOT NULL DEFAULT '[]',   -- array JSON
    source_status         TEXT,
    content_hash          TEXT    NOT NULL,                -- hash do bruto (raw_snapshots)
    norm_hash             TEXT    NOT NULL,                -- hash dos campos normalizados
    first_seen_at         TEXT    NOT NULL,
    last_seen_at          TEXT    NOT NULL,
    changed_at            TEXT    NOT NULL,                -- última vez que o bruto ou a normalização mudou
    UNIQUE (source, source_id)
);

CREATE INDEX hackathons_kind ON hackathons (kind);
CREATE INDEX hackathons_source_last_seen ON hackathons (source, last_seen_at);
