# Hackathon Radar — regras técnicas

Sistema que recolhe hackathons e competições de ML de fontes públicas, normaliza-os numa base SQLite e ordena-os por valor esperado por hora de trabalho. Objetivo: aprender e mostrar engenharia de dados a sério, com cada escolha medida ("escolhi X porque medi Y").

- Escreve documentação, comentários e mensagens em **português de Portugal**. Os identificadores de código ficam em inglês.
- Se existir `CLAUDE.local.md`, lê-o também: tem o perfil pessoal e as preferências (é privado e está fora do git).

## Ficheiros privados (nunca no git)
Estão no `.gitignore` e **nunca** se adicionam ao repo, nem por `git add -f`:
- `CLAUDE.local.md`, `perfil.yaml`, `.env*` (exceto `.env.example`);
- `dados/`, `privado/`, `docs/PLANO.md`, `*.url`;
- bases de dados (`*.db`, `*.sqlite`).

Os segredos (chaves de API, conta de serviço) vão para os **GitHub Secrets**, nunca para ficheiros. O `gitleaks` corre no pre-commit (`.githooks/pre-commit`); não o contornes com `--no-verify`.

O código, os prompts e os documentos são escritos de raiz. Não se copia nada de outros projetos ou empregadores.

## Estrutura
```
go.mod                     módulo Go na raiz (para o embed das migrações)
go/cmd/radar/              CLI: radar version | migrate | ingest ...
go/internal/httpx/         cliente HTTP comum: rate limit por host, retry, robots, User-Agent
go/internal/sources/<f>/   um adaptador por fonte: List → Normalize
go/internal/store/         SQLite (modernc.org/sqlite, sem cgo) + migrações
go/internal/runs/          registo de cada run por fonte
migrations/*.sql           esquema; o Go aplica-as no arranque (embed)
py/                        projeto uv: radar/{db,rank,dedup,fx,cli,mcp_server}.py, radar/{enrich,evals,ml,publish}/, tests/
web/                       site público (D72): Vue 3 + Vite multi-página + Tailwind; lê data/*.json do `radar-py site`; DESIGN.md
docs/                      BLUEPRINT, FONTES, TERMOS, DECISOES, CARTOES, LINKS
.github/workflows/         ci.yml, daily.yml (cron diário; base na cache, cifrada, D64)
scripts/                   base-cifrada.sh (cifra da base para a cache), plano-b.ps1 (pipeline no PC)
```

## Fronteira Go ↔ Python = o esquema SQLite
- As migrações (`migrations/NNNN_nome.sql`) são do Go. Nunca se altera uma migração já aplicada: cria-se uma nova.
- Cada lado só escreve nas suas tabelas:
  - **Go:** `raw_snapshots`, `hackathons`, `runs`;
  - **Python:** `extractions`, `predictions`, `decisions`. A ligação do Python (`radar/db.py`) tem um *authorizer* do SQLite que recusa o resto; não o contornes.
- O significado de cada coluna, por fonte, está em `docs/BLUEPRINT.md`. Uma coluna nova exige uma linha no BLUEPRINT.

## Ambiente
- **Go** (1.26) corre no **WSL** (`wsl.exe -e bash -ic '...'`). Não há Go nem gcc no Windows; por isso o SQLite é o `modernc.org/sqlite`.
- **Python** usa o **uv** (`uv run`, `uv add`), no Windows ou no WSL.
- **Node** (24) para o `web/`, no Windows. O site é em inglês; os comentários e o `web/DESIGN.md` em português.
- No WSL, a pasta é `/mnt/c/.../Pesquisa Hackathons`.

## Comandos
```bash
# Go (no WSL, na raiz do repo)
go build ./... && go vet ./... && go test ./...
golangci-lint run ./...
go run ./go/cmd/radar migrate --db out/radar.db

# Python (em py/)
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run radar-py rank|sheet|site|health|parity|fx-update|extract|bakeoff|review|gold-merge --db ../out/radar.db
uv run --group mcp radar-py mcp --db ../out/radar.db   # MCP local só de leitura (D73)

# Site (em web/)
uv run radar-py site --db ../out/radar.db --out ../web/public   # (em py/) dados para o dev
npm ci && npm run dev          # http://localhost:5173/hackathon-radar/
npm run build                  # vue-tsc + 4 páginas em web/dist
```

## Regras das fontes (obrigatórias)
1. **Ordem de preferência:** API pública → JSON dentro do HTML (JSON-LD, `__NEXT_DATA__`, Inertia) → HTML. **Nunca um browser headless.**
2. No máximo **1 pedido por segundo por host**, com o `robots.txt` respeitado e um User-Agent genérico do projeto.
3. **Sem login, sem cookies de sessão e sem contornar anti-bots** (captcha, Cloudflare, WAF): a fonte fica de fora. **Nada de scraping do Google.**
4. Retry só para 429/5xx/erros de rede: no máximo 2 tentativas, com backoff e `Retry-After`. Depois disso, `error` no run.
5. **Guardas:** se uma fonte devolve 0 itens, ou mais do triplo do último run, o run falha em vez de escrever.
6. **Idempotência:** upsert por `(source, source_id)`. Se o `content_hash` não mudou, não se escreve nem se chama a LLM.
7. A página pública mostra **só factos** (nome, datas, prémio, local, link para a fonte). Nunca copia descrições nem imagens.
8. O estado dos termos de cada fonte está em `docs/TERMOS.md`. **Não se publica nada de uma fonte com termos "proibido" ou por ler.**

## Testes
- Go: testes em tabela com **fixtures gravadas** (respostas reais guardadas em `testdata/`). **Sem rede nos testes.**
- Python: `pytest` + `ruff`.
- Cada fase termina com números medidos (revocação, p95, idempotência = 0 mudanças no 2.º run, 0 ERROR). Esses números vão para o README; não se escrevem números estimados como se fossem medidos.

## Documentos
- `docs/FONTES.md`: medição das fontes (endpoints, campos, bloqueios), feita a 8/12/2026.
- `docs/TERMOS.md`: o que dizem os termos e o `robots.txt` de cada fonte.
- `docs/DECISOES.md`: decisões técnicas e o porquê.
- `docs/BLUEPRINT.md`: o significado de cada coluna.
- `docs/CARTOES.md`: cartões de estudo para defender cada escolha.
- `docs/LINKS.md`: referências.
