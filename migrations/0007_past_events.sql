-- 0007: histórico de eventos já terminados, com os inscritos e as submissões
-- (Fase 4, D67). Serve para treinar a previsão da concorrência real: quantos
-- dos inscritos chegam a submeter. Escrita só pelo Go (`radar backfill`); o
-- Python só a lê. O significado de cada coluna, por fonte, está em
-- docs/BLUEPRINT.md.
--
-- Só factos: nada de descrições, regras, nomes de vencedores nem imagens.
-- Não tem chave estrangeira para `hackathons`: os eventos terminados quase
-- nunca passaram pelo ingest, que só lê os abertos.
CREATE TABLE past_events (
    source           TEXT    NOT NULL,
    source_id        TEXT    NOT NULL,
    kind             TEXT    NOT NULL CHECK (kind IN ('hackathon', 'ml_competition')),
    category         TEXT,                  -- tipo na fonte (Topcoder: "Development/Challenge")
    name             TEXT    NOT NULL,
    url              TEXT    NOT NULL,
    starts_at        TEXT,                  -- RFC 3339 UTC
    ends_at          TEXT,
    registrants      INTEGER NOT NULL CHECK (registrants > 0),  -- inscritos no fim
    submitters       INTEGER,               -- pessoas (ou equipas) que submeteram
    submissions      INTEGER,               -- entregas; pode haver várias por pessoa
    prize_total      INTEGER,               -- unidades da moeda
    prize_currency   TEXT,                  -- ISO 4217
    prize_count      INTEGER,               -- número de prémios
    source_status    TEXT,
    content_hash     TEXT    NOT NULL,      -- sha256 do JSON canónico do registo
    first_seen_at    TEXT    NOT NULL,
    last_seen_at     TEXT    NOT NULL,
    changed_at       TEXT    NOT NULL,
    PRIMARY KEY (source, source_id),
    CHECK (submitters IS NOT NULL OR submissions IS NOT NULL)
);

CREATE INDEX past_events_ends_at ON past_events (source, ends_at);
