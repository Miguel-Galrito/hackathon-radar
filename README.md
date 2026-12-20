# Hackathon Radar

Junta hackathons e competições de ML de várias plataformas numa só base. Ordena-os por valor esperado por hora (prémios × probabilidade ÷ horas) e publica uma página com os factos.

**Site:** https://miguel-galrito.github.io/hackathon-radar/ (em inglês: o ranking com o porquê de cada posição, o método e a saúde do pipeline; D72). **Conversar com o ranking:** um servidor MCP local para o Claude Code ou o Claude Desktop (`radar-py mcp`; D73).

![O ranking do site, com o painel "Why #3" aberto](docs/img/site-ranking-why-desktop-escuro.jpg)

> **Estado (20 dez 2026):** Fases 1, 2, 4 e 5 feitas e em produção: cron diário no GitHub Actions, página pública em Vue (D72) e um servidor MCP local para conversar com o ranking (D73). A Fase 3 continua sem modelo adotado: o Gemini 3.5 Flash-Lite com o x5 + pp9 falhou a regra de adoção em dois testes pré-registados (`eligibility` 84% e 85%, D58 e D70). Uma análise nas decisões que o ranking toma (D79) dá-lhe 98% e 90% contra 89% e 74% das regras; a próxima regra de adoção mede isso (D80, por pré-registar). O ranking é o `rank-v3` (LightGBM, D67).

## Site e chat em números (15 dez 2026)

| O quê | Resultado [M] | Decisão |
|---|---|---|
| Dados do site (`radar-py site`, ingest fresco numa cópia) | 105 eventos publicáveis, 20 abertos fora pelos termos; `ranking.json` + `health.json` = 62 KB; só as chaves da allowlist (testado) | D72 |
| Build do site (Vue 3 + Vite 8, 4 páginas) | JavaScript partilhado 92,7 KB com gzip, + 15,7 KB na página do ranking; a letra é servida pelo próprio site | D72 |
| MCP local (`radar-py mcp`, só leitura) | `top(5)` igual ao `radar-py rank --top 5` (mesmos 5, mesma ordem, mesmos scores); 1.º cálculo ~2 s, depois 1,4 ms; escritas recusadas e a base fica igual | D73 |

## Fases 4 e 5 em números (13 dez 2026)

Tudo medido em cópias da base, sem rede nos testes. Os pormenores estão nas decisões indicadas.

| O quê | Resultado [M] | Decisão |
|---|---|---|
| Concorrência prevista: submissões a partir dos inscritos (2 130 eventos terminados do Topcoder e do Hackster, teste temporal com 426) | LightGBM com MAE 8,60 contra 11,26 da baseline (diferença −2,66, IC 95% [−5,25; −0,72]); adotado no `rank-v3` | D67 |
| Deduplicação entre fontes com embeddings (197 pares julgados por dois juízes LLM, κ 1,00) | regras: precisão 100%, revocação 50%; combinado com o e5: precisão 21%, por isso não foi adotado | D65 |
| Classificador destilado (embeddings + regressão logística, contra o gold de 346) | F1 macro 0,65 (`is_hackathon`) e 0,51 (`open_to_portugal`), contra 0,94 e 0,92 do Gemini; não foi adotado | D66 |
| Revocação do filtro "é um hackathon?" do Go (139 rejeitados julgados, κ 0,97) | 14% dos rejeitados eram hackathons, revocação ~94%; com "hack"/"-thon" no nome, recupera 13 dos 20 | D63, D69 |
| Base persistente no Actions (cache cifrada com AES-256) | 6,3 MB passam a 1,1 MB; cifrar 2,2 s, decifrar 0,9 s | D64 |
| Fontes novas | Kaggle: 11 competições, p95 404 ms; HackQuest: 2 abertos, 4 pedidos por corrida; ambos com 0 mudanças na 2.ª corrida | D60, D62 |

## Fase 3 em números

Medido a 8–9 dez 2026 sobre a base da Fase 2 (`out/fase3.db`, com as migrações 0004 e 0005).

> **Ainda não há modelo adotado.** Os números desta secção são os de 8–9 dez, contra o pré-preenchimento do gold. Depois, o gold passou a ser marcado por dois juízes LLM às cegas, com os desacordos decididos pelo Miguel (D54–D58), e a medição única no teste 2 deu `eligibility` 84%, abaixo dos 90% da regra (D58). Gasto em APIs: 0 €.

**Texto para a LLM ler:** 173 de 255 itens (Unstop 145, Devfolio 21, Luma 3, hackathonmaxxing 3, Técnico 1). O MLH, o Hack Club, o Hackster e a Zindi não guardam descrição.

**Gold set:**
- 150 itens, estratificados por fonte (semente fixa), divididos em **dev** (50, para afinar o prompt) e **teste** (100, para decidir). A divisão foi posta no git antes de se afinar o prompt (D38).
- Pré-preenchidos pelo Claude, cada campo com citação: 150 de 150 válidos.
- **Revistos por um humano: 0 de 150.** 72 itens estão marcados com desacordos entre o Gemini e o pré-preenchimento (109 campos); a página de revisão mostra-os primeiro.

**Bake-off no teste** (prompt x2, contra o pré-preenchimento; exatidão com IC de Wilson a 95%):

| Campo | Regras (Fases 1–2), n=100 | Gemini 3.5 Flash-Lite, n=86 |
|---|---|---|
| `is_hackathon` ⭐ | 93% [86–97] | 94% [87–97] |
| `eligibility` ⭐ (4 subcampos certos) | 19% [13–28] | 81% [72–88] |
| `eligibility.open_to_portugal` | 67% | 84% |
| `team` | 58% | 100% [96–100] |
| `hours` (±50%) | 36% | 80% |
| `trains_models` | 75% | 81% |
| `how_it_works` (diz ou não diz) | 0% | 93% |
| Citações que existem no texto | — | 98% |
| p95 / 429 / inválidas | — | 3,9 s / 0 / 0% |
| Restrito, exclui PT: precisão / revocação | 100% / 25% | 76% / 100% |

- O Gemini ficou em 86 dos 100 itens do teste porque a quota grátis do dia acabou, ao fim de cerca de 490 pedidos. O cliente parou com `QuotaExhausted` e sem erros. Os 14 que faltam correm quando a quota renovar.
- Pela regra D30 não passa: 0 itens revistos, cobertura de 86% (< 95%) e `eligibility` a 81% (< 90%).

**Camada determinística depois da LLM (pp1, D44):** regras de código sobre a extração já verificada, sem chamar nenhum modelo, escolhidas no dev e medidas no teste uma só vez (x2, n=100, contra o gold adjudicado pelo LLM-juiz da D41):

| Campo | Gemini x2 | Gemini x2 + pp1 |
|---|---|---|
| `is_hackathon` ⭐ | 95% [89–98] | 95% [89–98] |
| `eligibility` ⭐ | 84% [76–90] | 96% [90–98] |
| `eligibility.open_to_portugal` | 86% | 97% |
| `hours` (±50%) | 82% | 85% |

- A camada abstém-se (null) quando a citação não prova o valor: o `open_to_portugal` passa a decidir em 42% dos itens em vez de 55%, e acerta em 95% das vezes que decide, em vez de 75%.
- Com a camada, os critérios técnicos da D30 passam; falta a revisão humana do gold, por isso continua sem modelo adotado.

**Prompt x3 + pp2 no teste** (D42, D45; medido uma única vez a 9 dez, com o x3 completo, n=100, contra o gold adjudicado):

| Campo | Regras (Fases 1–2) | Gemini x3 | Gemini x3 + pp2 |
|---|---|---|---|
| `is_hackathon` ⭐ | 94% [88–97] | 95% [89–98] | 95% [89–98] |
| `eligibility` ⭐ | 18% [12–27] | 80% [71–87] | 92% [85–96] |
| `hours` (±50%) | 36% | 81% | 83% |
| `format` | 21% | 82% [73–88] | 82% |
| `prizes.total` | 63% | 99% [95–100] | 99% |
| `sponsors` | 84% [76–90] | 49% [39–59] | 87% [79–92] |
| Citações válidas / p95 | — | 98% / 10,8 s | 98% / 10,8 s |

- A pp2 (organizadores fora dos patrocinadores) dá +38 pp em `sponsors` no teste, como no dev, mas acaba 11 pp abaixo dos 98% do dev. Mesmo com ela, fica só 3 pp acima das regras simples.
- `gemini+pp2` passa todos os critérios técnicos da D30; falha só a revisão humana do gold. Sem modelo adotado.

**Contra o gold adjudicado por um LLM-juiz** (D41, a pedido do Miguel): o Claude Sonnet decidiu às cegas os 109 campos de desacordo (72 itens). Deu razão ao pré-preenchimento em 88, ao Gemini em 15, e os outros 6 foram "ambos" ou "nenhum". Como o pré-preenchimento também é do Claude, pode haver preferência pela própria família. No teste (88 itens), o Gemini x2 fica com `is_hackathon` 95% [89–98], `eligibility` 84% [75–90] e `hours` 85%.

**Do x1 ao x2 no dev** (n=50; mudanças de convenção, D38, e o verificador que ignora o Markdown, D39):

| Campo | Gemini x1 | Gemini x2 |
|---|---|---|
| `is_hackathon` | 72% | 94% |
| `eligibility` | 40% | 68% |
| `hours` | 74% | 86% |
| Citações válidas | 91% (nos 150) | 99% |

**Ollama local** (`qwen2.5:3b`, CPU Intel Core Ultra 7 155H, prompt x1, 50 itens do dev): `is_hackathon` 60%, citações válidas 71%, 16% de respostas inválidas, p95 de 73 s. Fica como referência offline: não serve para a extração neste portátil.

**Custo e cache (ao vivo):**
- Gemini, 286 extrações guardadas: 1,21 M tokens de entrada e 139 mil de saída, a 0 €.
- Gemini x3, 173 extrações (todos os itens com texto): 1,03 M tokens de entrada e 131 mil de saída (~5 970 e ~750 por item), a 0 € com a chave gratuita.
- **2.º run seguido: 0 chamadas** (os 150 do x1 já feitos).
- Com o failover, a quota esgotada passa o item ao fornecedor seguinte. Está provado em testes; ao vivo, sem um segundo fornecedor, o run parou limpo.

**Testes:** 117 em `pytest`, `ruff` limpo; Go `build`/`vet`/`test` e `golangci-lint` com 0 problemas.

### Como funciona a extração

```
texto do bruto (limpo de HTML) ──► LLM (JSON + citação por campo) ──► Pydantic valida
        ▲                                                                   │
        │ só se o content_hash mudou                    o código procura cada citação no texto
        │                                               (campo sem prova = campo apagado)
   extractions ◄────────────────────────────────────────────────────────────┘
        │
        └──► ranking (só o modelo adotado, escolhido pela regra D30 contra o gold humano)
```

## Fase 2 em números

Medido a 8 dez 2026 numa base nova (`out/fase2.db`, ingest das 11 fontes às 20:43 UTC).

**Ranking por regras** (`radar-py rank`, perfil pessoal):
- 255 itens (sem as páginas vigiadas) em 333 ms. 1.º run: 255 previsões novas; **2.º run: 0 mudadas**.
- Um 2.º ingest em Go sobre a base já com previsões (21:00 UTC): 0 novos, 0 mudados em todas as fontes, e as chaves estrangeiras das tabelas do Python não o afetam. O único erro continua a ser a página da NASA (TLS).
- Estados: 84 no ranking (52 abertos e 32 a fechar em ≤ 7 dias), 166 não elegíveis, 4 duplicados, 1 indisponível (presencial num dia bloqueado no perfil).
- Não elegíveis por motivo: 139 presenciais ou híbridos fora de Lisboa, 15 só para o secundário (Hack Club), 11 rondas regionais (regra de texto), 1 exclusão do perfil.
- Os 84 do ranking por fonte: unstop 61, zindi 10, hackster 5, devfolio 4, luma 2, hackathonmaxxing 2.
- 38 dos 84 não têm prémio em dinheiro conhecido e ficam com pontuação 0; 3 têm os inscritos imputados.

**Regras simples, vistas uma a uma:**
- Duplicados (mesmo URL, ou nome + dia): 4 pares, os 4 certos.
- Rondas regionais ("exclusively for students studying in colleges across…"): 13 itens, os 13 certos. Sem esta regra, 7 dos 10 primeiros eram rondas estaduais do Craft N Code com 1 a 14 inscritos.
- A revocação destas duas regras não está medida (isso precisa do gold set da Fase 3).

**Google Sheet** (`radar-py sheet --dry-run`): 86 linhas de 251 itens (os 84 do ranking, 1 excluído pelo perfil e 1 indisponível). Os presenciais longe, do secundário e regionais não entram. **O sync real ainda não correu**: falta a conta de serviço da Google (ver "Ligar a Google Sheet").

**Página pública** (`radar-py site`, perfil genérico): 75 eventos, 31 KB. 10 eventos abertos ficaram de fora por virem de fontes sem autorização para publicar (MLH, Zindi, Topcoder).

**Paridade com a pesquisa manual** (`radar-py parity`, contra as 28 linhas de 8 dez):
- **3 de 28** (11%): AI Hacking Lisbon, Nova AI Night e TecStorm'27.
- Em falta: 18 do Devpost (fora pelos termos), 2 da NOVA (unl.pt), e 1 de cada: Starfield Labs, Iscte, Eventbrite, hackathonhub.eu e ULisboa.
- O radar tem 83 eventos abertos e elegíveis que a pesquisa manual não tinha.
- A tarefa semanal continua em paralelo até 22 dez 2026; a comparação repete-se nessa data.

**Testes:** 75 em `pytest`, `ruff` limpo; Go `build`/`vet`/`test` e `golangci-lint` com 0 problemas.

### O ranking

```
pontuação = prémio em EUR ÷ submissões previstas ÷ horas × fator CV × fator prazo     (rank-v3, D67)
```

- **Submissões previstas:** os inscritos × a razão submissões ÷ inscritos que o LightGBM prevê (treinado com eventos terminados; corre em Python puro a partir de `py/radar/ml/concurrency_model.json`). Nas competições de ML usa-se a mediana do histórico. Com chances iguais entre quem submete, é o valor esperado por pessoa. Câmbio do BCE, datado (`py/radar/fx_rates.json`); as stablecoins de dólar contam como USD (D62).
- **Inscritos em falta:** a mediana do mesmo tipo e formato. Mínimo de 30, porque os inscritos crescem até ao prazo.
- **Fontes que contam equipas (o Kaggle, `rank-v2`, D61):** as equipas de hoje projetam-se até ao prazo ao ritmo atual e multiplicam-se pelo tamanho da nossa equipa, para dar pessoas como nas outras fontes.
- **Horas:** a duração do evento (presencial, 3 a 48 h), 25 h (remoto) ou 40 h (competição de ML). A estimativa a sério vem com a LLM (Fase 3).
- **Fator CV:** 1 + 0,25 × (peso − 1), com o peso (1–5) da tabela de organizadores do perfil.
- **Fator prazo:** 0,5 com menos de 2 dias; 0,7 se o prazo cai num dia indisponível do perfil ou até 2 dias depois.
- Os pesos são escolhas, não medições. A previsão das submissões (D67) é a única parte treinada com dados.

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
- **Duplicados entre fontes:** ainda existem no ingest. O Nova AI Night, por exemplo, vem do luma e do hackathonmaxxing. O ranking junta os óbvios com uma regra (Fase 2); a deduplicação com embeddings é da Fase 4.

**Fontes fora:**
- Devpost, Eventbrite e DrivenData: os termos proíbem a recolha automática.
- Meetup: o robots proíbe a pesquisa.
- Kaggle: fica para depois, porque precisa de uma chave pessoal.

## Como funciona

```
fontes (APIs públicas, 1 pedido/s por host)
   │  Go: ingest idempotente, content_hash, guardas, tabela runs
   ▼
SQLite ── fronteira entre o Go e o Python (o Python só escreve as suas tabelas)
   │  Python: ranking por regras (Fase 2) · extração com LLM, evals, ML (Fases 3–4)
   ▼
Google Sheet (vista privada) · página estática (GitHub Pages) · resumo semanal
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

# Python (em py/)
uv sync && uv run pytest
uv run radar-py rank --db ../out/radar.db            # ranking → predictions
uv run radar-py sheet --db ../out/radar.db --dry-run # o que iria para a Sheet
uv run radar-py sheet --db ../out/radar.db           # sync real (precisa dos segredos)
uv run radar-py site --db ../out/radar.db --out ../web/public   # dados do site (data/*.json)
uv sync --group mcp && uv run --group mcp radar-py mcp --db ../out/radar.db   # MCP local (stdio)

# Site (em web/, Node 24)
npm ci && npm run dev        # http://localhost:5173/hackathon-radar/ (lê web/public/data)
npm run build                # vue-tsc + build das 4 páginas em web/dist
uv run radar-py parity --db ../out/radar.db --manual <linhas.json>
uv run radar-py fx-update                            # taxas do BCE
uv run radar-py gold-merge                           # junta o pré-preenchimento ao gold (privado)
uv run radar-py review --db ../out/radar.db          # revisão do gold em http://127.0.0.1:8765
uv run radar-py bakeoff --db ../out/radar.db --providers gemini --split test
uv run radar-py gold-flag --db ../out/radar.db       # marca os desacordos no gold para a revisão
uv run radar-py reverify --db ../out/radar.db        # volta a verificar citações sem chamar o modelo
uv run radar-py extract --db ../out/radar.db         # só o que mudou, com o modelo adotado
```

As chaves dos fornecedores de LLM vão para o `.env` local (ver `.env.example`) e para os GitHub Secrets; no Actions, o GitHub Models usa o `GITHUB_TOKEN`.

O perfil vem de `perfil.yaml` (privado) se existir, senão de `perfil.example.yaml`. A página pública usa sempre o exemplo.

### Ligar a Google Sheet

1. Na Google Cloud, cria um projeto, ativa a **Google Sheets API** e cria uma **conta de serviço**, sem papéis. Gera uma chave JSON e guarda-a **fora** da pasta do repo.
2. Na Sheet, partilha-a com o email da conta de serviço (`...@...iam.gserviceaccount.com`) como **Editor**.
3. Localmente: copia `.env.example` para `.env` e preenche `RADAR_SHEET_ID` e `GOOGLE_APPLICATION_CREDENTIALS` (o caminho da chave).
4. No GitHub: Settings → Secrets → Actions, com `GOOGLE_SERVICE_ACCOUNT_JSON` (o conteúdo da chave), `RADAR_SHEET_ID` e `PERFIL_YAML` (o conteúdo do `perfil.yaml`).

O código escreve o separador **"Radar"** (colunas A–T) e só lê as colunas U ("Decisão do Miguel") e V ("Notas do Miguel"). Nunca apaga linhas. Ver DECISOES D27.

Para ativar o hook de pre-commit (bloqueia ficheiros privados e corre o `gitleaks`):

```bash
git config core.hooksPath .githooks
```

### Conversar com o ranking (MCP, D73)

O `radar-py mcp` dá ao Claude o ranking pessoal (calculado em memória com o `perfil.yaml`), o porquê de cada posição, a saúde do pipeline e um SQL só de leitura. Para o ligar ao Claude Code (uma vez):

```bash
claude mcp add radar --scope user -- uv run --directory "<repo>/py" --group mcp radar-py mcp --db "<repo>/out/radar.db"
```

No Claude Desktop: Settings → Developer → Edit Config, com o mesmo comando em `mcpServers`. A base tem de estar fresca (ingest local ou a base cifrada exportada do Actions); o servidor avisa quando o último ingest tem mais de 24 h.

## Documentos

- [docs/DIARIO.md](docs/DIARIO.md): diário de engenharia, como retomar noutra máquina e o que está em aberto
- [docs/TAREFAS.md](docs/TAREFAS.md): tarefas abertas, prontas para outra pessoa ou outro agente pegar

- [docs/FONTES.md](docs/FONTES.md): o que se mediu em cada fonte
- [docs/TERMOS.md](docs/TERMOS.md): os termos de uso e o que cada um permite
- [docs/DECISOES.md](docs/DECISOES.md): as decisões técnicas e o que custaram
- [docs/BLUEPRINT.md](docs/BLUEPRINT.md): o significado de cada coluna
- [docs/CARTOES.md](docs/CARTOES.md): cartões de estudo
