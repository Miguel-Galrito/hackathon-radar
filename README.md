# Hackathon Radar

Junta hackathons e competições de ML de várias plataformas numa só base. Ordena-os por valor esperado por hora (prémios × probabilidade ÷ horas) e publica uma página com os factos.

> **Estado:** Fase 1 feita: o ingest recolhe 11 fontes para SQLite. A extração com LLM, o ranking e a página pública vêm nas fases seguintes.

## Fase 1 em números

Medido a 8 dez 2026 numa base nova (`out/fase1.db`), com dois runs seguidos de todas as fontes.

| Fonte | Itens | Pedidos | p95 (ms) | 2.º run: novos / mudados / erros |
|---|---:|---:|---:|---|
| unstop | 142 | 8 | 193 | 0 / 0 / 0 |
| mlh | 51 | 5 | 1 002 | 0 / 0 / 0 |
| devfolio | 23 | 25 | 738 | 0 / 0 / 0 |
| hackclub | 14 | 2 | 1 268 | 0 / 0 / 0 |
| zindi | 10 | 12 | 305 | 0 / 0 / 0 |
| hackster | 5 | 7 | 596 | 0 / 0 / 0 |
| watch | 5 | 11 | 860 | 0 / 0 / 1 (*) |
| hackathonmaxxing | 4 | 2 | 262 | 0 / 0 / 0 |
| luma | 3 | 40 | 826 | 0 / 0 / 0 |
| tecnico | 1 | 3 | 690 | 0 / 0 / 0 |
| topcoder | 0 | 2 | 552 | 0 / 0 / 0 (sem desafios ativos sem login) |
| **Total** | **258** | **117** | | **0 / 0 / 1** |

- **Idempotência:** no 2.º run, os 258 itens deram `unchanged` e 0 retries.
- **Duração:** cerca de 1 min 50 s por run. O luma é o mais lento (39 s, 40 pedidos para 3 itens).
- (*) A página da NASA Space Apps falha a verificação TLS ("certificate signed by unknown authority"). A verificação não se desliga, por isso conta como 1 erro.
  - No 2.º run, essa falha só aparecia no log e o run dizia 0 erros.
  - Foi corrigido com `sources.PartialError` (DECISOES D21) e confirmado num 3.º run ao vivo: `errors=1`, com o motivo.
- **Inscritos preenchidos:** 182 de 258 itens (unstop, devfolio, zindi, hackster e 2 do hackathonmaxxing).
- **Revocação face à pesquisa manual** (28 linhas, 8 dez 2026):
  - **fora do Devpost:** 3 de 5 eventos com data (AI Hacking Lisbon, Nova AI Night, TecStorm'27);
  - **em falta:** Dark Factory (Starfield Labs, que não é fonte) e INITIATE (Iscte, sem fonte);
  - **Devpost:** 0 de 19, porque está fora pelos termos (ver [docs/TERMOS.md](docs/TERMOS.md)).
- **O que a pesquisa manual não tinha:** os eventos de Lisboa no Luma e o ETHGlobal Lisbon 2027. Pelo menos um ("AI Builders Lisbon") é um meetup, não um hackathon: o filtro por regras deixa passar alguns e o classificador com LLM fica para a Fase 3.
- **Duplicados entre fontes:** ainda existem. O Nova AI Night, por exemplo, vem do luma e do hackathonmaxxing. A deduplicação é da Fase 2.

**Fontes fora:**
- Devpost, Eventbrite e DrivenData: os termos proíbem a recolha automática.
- Meetup: o robots proíbe a pesquisa.
- Kaggle: fica para depois, porque precisa de uma chave pessoal.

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
go run ./go/cmd/radar sources                      # lista as fontes registadas
go run ./go/cmd/radar ingest --db out/radar.db     # todas as fontes
go run ./go/cmd/radar ingest --db out/radar.db --source luma,tecnico
go run ./go/cmd/radar fetch -o x.json URL          # grava uma fixture (respeita o robots)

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
