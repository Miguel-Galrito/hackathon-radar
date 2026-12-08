-- 0004: extrações com LLM (Fase 3). O Go cria a tabela; só o Python escreve nela.
-- O significado de cada coluna está em docs/BLUEPRINT.md.

-- Uma linha por item, versão do bruto (content_hash), modelo e versão do prompt.
-- É também o registo de cada chamada (latência, tentativas, 429, tokens): a
-- página de saúde da Fase 5 lê daqui. Se a linha já existe com status ok ou
-- invalid, a LLM não volta a ser chamada para esse item.
CREATE TABLE extractions (
    id             INTEGER PRIMARY KEY,
    source         TEXT    NOT NULL,
    source_id      TEXT    NOT NULL,
    content_hash   TEXT    NOT NULL,                -- o bruto que a LLM leu
    provider       TEXT    NOT NULL,                -- gemini, github, groq, ollama
    model          TEXT    NOT NULL,                -- ex.: gemini-2.5-flash-lite
    prompt_version TEXT    NOT NULL,                -- ex.: x1
    status         TEXT    NOT NULL CHECK (status IN ('ok', 'invalid', 'error')),
    output         TEXT,                            -- JSON validado (Pydantic), só com citações verificadas
    quotes_total   INTEGER,                         -- citações que a LLM deu
    quotes_found   INTEGER,                         -- citações que existem mesmo no texto
    latency_ms     INTEGER,                         -- soma das tentativas
    attempts       INTEGER NOT NULL DEFAULT 1,
    http_429       INTEGER NOT NULL DEFAULT 0,
    input_tokens   INTEGER,
    output_tokens  INTEGER,
    error          TEXT,
    created_at     TEXT    NOT NULL,                -- RFC 3339, UTC
    UNIQUE (source, source_id, content_hash, provider, model, prompt_version),
    FOREIGN KEY (source, source_id) REFERENCES hackathons (source, source_id)
);

CREATE INDEX extractions_model ON extractions (provider, model, prompt_version, status);
