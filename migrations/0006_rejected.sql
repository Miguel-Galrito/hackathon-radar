-- 0006: os itens que o filtro "é um hackathon?" do Go deita fora (T7, D63).
-- Só o Go escreve; o Python só lê (mede a revocação do filtro). Antes desta
-- tabela, o Luma e o Unstop perdiam-nos, e a revocação não se podia medir (D34).
-- O significado de cada coluna está em docs/BLUEPRINT.md.

-- Uma linha por item rejeitado: upsert por (source, source_id), como em
-- hackathons. Só factos e a regra; do texto fica só um excerto curto.
CREATE TABLE rejected (
    source        TEXT NOT NULL,
    source_id     TEXT NOT NULL,
    name          TEXT NOT NULL,
    url           TEXT NOT NULL,                   -- página do evento
    format        TEXT CHECK (format IN ('remote', 'in_person', 'hybrid')),
    starts_at     TEXT,                            -- AAAA-MM-DD ou RFC 3339 UTC
    ends_at       TEXT,
    rule          TEXT NOT NULL,                   -- no_hack_term, not_hackathon_type
    excerpt       TEXT NOT NULL DEFAULT '',        -- até 2 000 caracteres do texto que o filtro leu
    run_id        TEXT NOT NULL,                   -- o último run que o viu
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    changed_at    TEXT NOT NULL,                   -- última vez que um facto, a regra ou o excerto mudou
    PRIMARY KEY (source, source_id)
);

CREATE INDEX rejected_source_run ON rejected (source, run_id);
