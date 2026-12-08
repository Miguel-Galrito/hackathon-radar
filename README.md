# Hackathon Radar

Junta hackathons e competições de ML de várias plataformas numa só base. Ordena-os por valor esperado por hora (prémios × probabilidade ÷ horas) e publica uma página com os factos.

> **Estado:** Fase 0, a base do projeto. Ainda não recolhe nada.

## Como funciona

```
fontes (APIs públicas, 1 pedido/s por host)
   │  Go: ingest idempotente, content_hash, guardas, tabela runs
   ▼
SQLite ── fronteira entre o Go e o Python
   │  Python: extração com LLM (0 €), evals, ML, ranking
   ▼
página estática (GitHub Pages) · resumo semanal
```

Padrões de scraping em produção, feitos de raiz:
- upsert idempotente por `(source, source_id)`;
- reprocessar só o que mudou;
- guardas contra runs vazios ou anómalos;
- retry com `Retry-After`;
- latências p50/p95 por fonte.

## Respeito pelas fontes

- API pública primeiro; nunca um browser headless.
- 1 pedido/s por host, `robots.txt` respeitado, User-Agent genérico.
- Sem login e sem contornar proteções anti-bot.
- A página mostra só factos, com link para a página original.
- Os termos de cada fonte são lidos antes de publicar: ver [docs/TERMOS.md](docs/TERMOS.md).

## Correr

```bash
# Go (Linux ou WSL)
go build ./... && go vet ./... && go test ./...
go run ./go/cmd/radar migrate --db out/radar.db

# Python
cd py && uv sync && uv run pytest
```

Para ativar o hook de pre-commit (bloqueia ficheiros privados e corre o `gitleaks`):

```bash
git config core.hooksPath .githooks
```

## Documentos

- [docs/FONTES.md](docs/FONTES.md): o que se mediu em cada fonte
- [docs/TERMOS.md](docs/TERMOS.md): os termos de uso e o que cada um permite
- [docs/DECISOES.md](docs/DECISOES.md): as decisões técnicas e o que custaram
- [docs/BLUEPRINT.md](docs/BLUEPRINT.md): o significado de cada coluna
- [docs/CARTOES.md](docs/CARTOES.md): cartões de estudo
