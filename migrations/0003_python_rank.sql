-- 0003: tabelas do lado Python (Fase 2): ranking e decisões do Miguel.
-- O Go cria-as (é o dono do esquema), mas só o Python escreve nelas.
-- A tabela extractions chega na Fase 3, com o esquema da extração com LLM.
-- O significado de cada coluna está em docs/BLUEPRINT.md.

-- Uma linha por item e por modelo. Na Fase 2, o "modelo" é o ranking por
-- regras, com um perfil: rank-v1/pessoal (perfil.yaml) ou rank-v1/generico
-- (perfil.example.yaml, o da página pública).
CREATE TABLE predictions (
    source       TEXT    NOT NULL,
    source_id    TEXT    NOT NULL,
    model        TEXT    NOT NULL,                 -- ex.: rank-v1/pessoal
    status       TEXT    NOT NULL
                 CHECK (status IN ('open', 'closing', 'closed', 'past',
                                   'ineligible', 'unavailable', 'declined', 'duplicate')),
    score        REAL,                             -- pontuação do modelo; NULL fora dos abertos
    rank         INTEGER,                          -- 1 = melhor, só entre open e closing
    details      TEXT    NOT NULL DEFAULT '{}',    -- JSON com as parcelas e os motivos
    details_hash TEXT    NOT NULL,                 -- sha256 de status+score+rank+details
    computed_at  TEXT    NOT NULL,                 -- último cálculo (RFC 3339, UTC)
    changed_at   TEXT    NOT NULL,                 -- última vez que o details_hash mudou
    PRIMARY KEY (source, source_id, model),
    FOREIGN KEY (source, source_id) REFERENCES hackathons (source, source_id)
);

CREATE INDEX predictions_model_rank ON predictions (model, rank);

-- Histórico das colunas U ("Decisão do Miguel") e V ("Notas do Miguel") da
-- Google Sheet. Só entra uma linha quando o valor muda.
CREATE TABLE decisions (
    id         INTEGER PRIMARY KEY,
    source     TEXT NOT NULL,
    source_id  TEXT NOT NULL,
    decision   TEXT,                               -- coluna U, tal como escrita
    notes      TEXT,                               -- coluna V
    origin     TEXT NOT NULL DEFAULT 'sheet',
    read_at    TEXT NOT NULL,                      -- quando foi lida (RFC 3339, UTC)
    FOREIGN KEY (source, source_id) REFERENCES hackathons (source, source_id)
);

CREATE INDEX decisions_item ON decisions (source, source_id, id);
