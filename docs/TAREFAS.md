# Tarefas abertas

Cada tarefa é independente e pode ir para uma pessoa ou um agente diferente. Antes de começar, lê `CLAUDE.md`, a secção "Como retomar" do [DIARIO.md](DIARIO.md) e as decisões citadas em [DECISOES.md](DECISOES.md).

**Regras para todas:**
- Português de Portugal nos docs e nas mensagens; identificadores em inglês.
- Não mexas em `go/internal/sources/` sem perguntar ao Miguel. Pode haver outro agente a trabalhar lá.
- Cada tarefa termina com números medidos (no README só os medidos), uma entrada em `docs/DECISOES.md` e uma linha no `docs/DIARIO.md`.
- Trabalha num ramo; o merge local para o `main` é livre; o push só com o OK do Miguel.
- O gold (`dados/gold/`) é privado e não vem com o git. As tarefas marcadas **(precisa do gold)** só correm numa máquina que o tenha.

Estado de partida: 9 dez 2026, `main` em `08499f1`.

---

## T1. Acabar o bake-off do prompt x2 (precisa do gold) — FEITA a 9 dez

- **Objetivo:** extração x2 nos 12 itens do teste que faltam e nos 23 itens com texto que não estão no gold. A quota grátis do Gemini esgotou-se a 9 dez (D40).
- **Como:**
  ```bash
  cd py
  uv run radar-py bakeoff --db ../out/fase3.db --providers gemini --split test
  uv run radar-py extract --db ../out/fase3.db --providers gemini
  uv run radar-py extract --db ../out/fase3.db --providers gemini   # 2.º run: tem de dar 0 chamadas
  ```
- **Feito quando:** a cobertura no teste é 100%; a tabela do README "Fase 3 em números" tem n=100; o 2.º `extract` mostra 0 chamadas.
- **Esforço:** ~15 min, depois de a quota renovar.

## T2. Ollama com o prompt x2 e o JSON forçado (precisa do gold) — FEITA a 9 dez (D43)

- **Objetivo:** medir quanto do mau resultado do Qwen 3B era formato e quanto era tamanho. O Ollama correu com o prompt x1 e sem saída restrita (16% de respostas inválidas, 71% de citações válidas; D40).
- **Como:**
  - em `py/radar/enrich/llm.py`, para o fornecedor `ollama`, pedir a saída restrita ao esquema: `response_format={"type": "json_schema", "json_schema": {"name": "extraction", "schema": Extraction.model_json_schema()}}`. O Ollama traduz isto para o seu parâmetro `format`. Confirma na documentação da versão instalada (0.40.21) antes de assumir;
  - correr `radar-py bakeoff --providers ollama --split dev` (são ~50 min de CPU num portátil).
- **Feito quando:** há uma tabela x1 contra x2+JSON nos mesmos 50 itens do dev, com inválidas, citações, `is_hackathon` e p95, e uma decisão nova em DECISOES.
- **Não fazer:** editar à mão os ficheiros em `~/.ollama/models/blobs`. São endereçados por conteúdo (o nome é o SHA-256 do conteúdo) e editá-los estraga o modelo. Mudar parâmetros faz-se no `py/ollama/Modelfile.radar` e com `ollama create`.

## T3. Medir o LLM-juiz — feita a 10 dez (65%, D51)

**Para o Miguel:** `cd py; uv run radar-py review --db ../out/fase3.db` e abrir `http://127.0.0.1:8765`. Os 20 itens com ★ estão no topo, e cada um diz qual o campo a confirmar. Decide pelo texto e grava com Ctrl+Enter.

- **Objetivo:** saber quanto vale o gold adjudicado. O juiz (Claude Sonnet) deu razão ao pré-preenchimento (também Claude) em 88 de 109 campos, e pode haver preferência pela própria família (D41).
- **Como:**
  - sortear 20 decisões de `dados/gold/juiz/decisoes_*.jsonl` com uma semente fixa;
  - o Miguel decide cada uma às cegas, na página `radar-py review` ou numa lista simples;
  - medir a concordância juiz × Miguel, com o IC de Wilson.
- **Feito quando:** há um número de concordância em D41 e uma decisão: o gold adjudicado conta ou não para a regra D30.
- **Depois da revisão (D50):**
  1. `uv run radar-py judge-agreement` dá a concordância e quantas escolhas "pre" e "gemini" foram desfeitas;
  2. responder às perguntas de convenção abaixo;
  3. `uv run radar-py finalize --db ../out/fase3.db --write` (mais `--count-adjudicated` se o juiz contar). Só com a base completa da T10, porque aqui o x3 cobre 84 de 100 itens do teste.
- **Perguntas de convenção para o gold (D47).** Os erros que sobram em `format` e `hours` são escolhas de marcação contraditórias, não erros da LLM. Uma resposta curta a cada uma chega:
  1. Uma citação que é só um local ("Venue: KPRIET, Coimbatore"), sem a palavra "presencial", conta como `in_person`? Proposta: sim.
  2. Uma triagem online antes de um evento presencial ("Round 1: PPT submission (online)") é `hybrid` ou `in_person`? Proposta: `in_person`, porque o que interessa é ter de ir ao local.
  3. `hours` de um evento de uma noite (2,5 h nas datas): o valor das datas, ou `null`? E uma janela de calendário longa ("Duration: 4 Dec to 13 Dec"): `null`? Proposta: as datas, e `null` acima de 72 h.
  4. CTFs, ideathons e desafios de design com prémio em dinheiro devem entrar no ranking? Hoje saem como "não é hackathon". Proposta: continuam fora.
  5. Que prompt se adota? A D49 viu que o x2 acerta mais nos campos antigos (no dev: `eligibility` 48 contra 46, `trains_models` 42 contra 37; no teste: 96% contra 92%). Mas só o x3 dá prémios por lugar, patrocinadores e formato. Proposta: o x3 + pp2, porque passa a D30 e foste tu que pediste esses campos. Afinar o x3 nos campos antigos fica para um x4.

## T4. Failover sem criar conta nova: GitHub Models

- **Objetivo:** ter um segundo fornecedor para quando a quota do Gemini acaba. O Miguel não quer conta no Groq.
- **Precisa:** de um token fine-grained do GitHub do Miguel, com "Models: read", no `.env` (`GITHUB_MODELS_TOKEN`). No Actions usa-se o `GITHUB_TOKEN`, que já está no `daily.yml`.
- **Como:** `radar-py bakeoff --providers github --split test` (precisa do gold). Confirmar o id do modelo no catálogo (D37: nada de aliases).
- **Feito quando:** o GitHub Models está medido no teste, e o `adopted.json` tem um failover se a regra D30 passar.

## T5. Fase 4a: classificador destilado (precisa do gold para avaliar) — medida a 13 dez (D66): fica parada

- **13 dez (D66):** não há nenhum label do Gemini fora do gold (os 346 itens com texto estão todos no gold), por isso a D35 tal como está dá 0 pontos. O desvio pré-registado é o *cross-fitting* no gold: o aluno treina com os labels do professor (x4 + pp8) em 4 partes e é avaliado contra o gold na 5.ª. Código em `py/radar/ml/` (`embed.py`, `distill.py`); `uv sync --group ml` e depois `uv run radar-py distill --dbs ../out/ml-fase3.db,../out/ml-fontes-novas.db --report ../out/ml-distill.md`.
- **Resultado (D66) [M]:** o aluno (bge-small + regressão logística, ~276 labels do professor) dá F1 macro 0,65 em `is_hackathon` e 0,51 em `open_to_portugal`, contra 0,94 e 0,92 do professor x4 + pp8 e 0,49 e 0,42 das regras. A curva ainda sobe quando os itens acabam. Fica a mais de 0,05 do professor, por isso, como pré-registado, a destilação fica parada até haver labels fora do gold ou um professor adotado.
- **Para retomar:** rotular com o x4 os itens que entrarem depois de 13 dez (quando houver quota) e correr a curva pela D35, com o gold só como teste; ou experimentar dar ao aluno só as frases de elegibilidade.
- **A deduplicação (D65) foi medida a 13 dez e não passa:** os juízes concordam em 197/197; as regras têm precisão 100% e revocação 50%; o combinado com o e5 tem precisão 21% (precisava de ≥ 90%). Fica com as regras. Um limiar mais alto (≥ 0,96) só pode ser adotado com um pré-registo e pares novos.
- **Objetivo:** um modelo local e rápido (milissegundos) para os campos que tiram itens do ranking: `is_hackathon` e `open_to_portugal`. Treina-se com os labels do Gemini x2 e avalia-se no gold, que nunca entra no treino.
- **Como:** embeddings locais em CPU (`bge-small` ou `e5-small`, com `sentence-transformers`) mais uma regressão logística. Seguir o protocolo da curva de aprendizagem escrito em D35, antes de ver resultados.
- **Atenção:** só há 173 itens com texto (D31). A curva vai parar cedo, e isso também é um resultado.
- **Feito quando:** há F1 macro com IC para cada campo no gold, a curva medida, a latência por item, e uma decisão nova em DECISOES.

## T6. Experiência opcional: LoRA no Qwen 3B

- **Objetivo:** aprendizagem. Destilar o Gemini num modelo local que corra no Ollama e medir a perda no gold.
- **Onde treinar:** não no portátil (Intel Arc, sem CUDA). Um Colab grátis com uma GPU T4, ou o PC fixo do Miguel se tiver uma NVIDIA.
- **Como:** QLoRA com ~500–1 000 respostas do Gemini x2 (só com citações válidas); exportar para GGUF e importar no Ollama com um `Modelfile`.
- **Expectativa (por medir):** ganha muito em formato e convenções, pouco nos casos de julgamento, e nada em velocidade (o modelo continua do mesmo tamanho).
- **Feito quando:** há uma tabela base contra LoRA nos 50 do dev e uma entrada em DECISOES.

## T7. Guardar os itens que o filtro do Go rejeita — feita a 13 dez (D63)

- **Objetivo:** medir a revocação do filtro "é um hackathon?". Até aqui, os rejeitados não ficavam gravados (D34).
- **Feito (OK do Miguel a 13 dez, D63):**
  - a migração 0006 (tabela `rejected`: só o Go escreve; o Python só lê);
  - o Luma e o Unstop guardam os rejeitados com a regra e um excerto de até 2 000 caracteres (`sources.Rejecter`), e o que entra em `hackathons` não mudou;
  - na cópia `out/rej-ingest.db` **[M]**: 139 rejeitados (Luma 86, Unstop 53), todos pela regra `no_hack_term`; a 2.ª corrida deu 0 mudanças;
  - os dois juízes (κ 0,97, 1 desacordo decidido pelo Miguel): **20/139 = 14% [10%–21%]** dos rejeitados são hackathons, e a revocação do filtro é de ~**94%** (Luma 93%, Unstop 95%) **[M]**.
- **Decidido pelo Miguel (13 dez, D69):** o filtro passa a ver "hack"/"hacks" como palavra e o sufixo "-thon", só no nome (13 dos 20 hackathons perdidos, 3 falsos, nos 139 da D63).

## T8. Fase 5: automação e observabilidade — feita a 13 dez (D64); o cron liga com o push

- **Objetivo:**
  - o `daily.yml` com cron;
  - a base persistente entre runs;
  - uma página de saúde com runs por fonte, erros, p50/p95, chamadas à LLM e 429.
- **Feito (D64):**
  - **Cron:** todos os dias às 05:23 UTC, mais o `workflow_dispatch`, com `concurrency` para nunca correrem dois runs ao mesmo tempo. Uma fonte com falha já não pára a Sheet nem a página; um job `alertas` põe o run a vermelho no fim.
  - **Base persistente:** na `actions/cache`, cifrada com o segredo `RADAR_DB_KEY` (`scripts/base-cifrada.sh`). O "git scraping" foi rejeitado porque não guarda as fontes que não se podem publicar (5 das 13), e o artefacto porque num repo público qualquer pessoa o descarrega. Na cópia, a base de 6,3 MB fica com 1,08 MB cifrada **[M]**.
  - **Página de saúde:** `out/site/saude.html`, gerada pelo `radar-py site` (ou só ela, com `radar-py health`) e com link no rodapé da página principal. Tem 15 testes em `py/tests/test_health.py`. Print: [img/fase5-saude-desktop.jpg](img/fase5-saude-desktop.jpg).
  - **Plano B:** `scripts/plano-b.ps1`, para o Agendador de Tarefas do Windows. Foi testado sem rede; o `-Publish` não foi experimentado.
- **Falta (Miguel):**
  1. Criar o segredo `RADAR_DB_KEY` com `openssl rand -base64 32` e guardar uma cópia fora do GitHub.
  2. Fazer push.
  3. Ver o primeiro cron e a `saude.html`, para medir se alguma fonte bloqueia os IPs do GitHub.
  4. Correr outra vez à mão no mesmo dia. O 2.º run tem de restaurar a cache e dar 0 itens novos nas fontes estáveis.
- **Decisões em aberto:**
  - A página de saúde lista também as fontes não publicáveis, só com contagens. Filtrar pela `PUBLISHABLE`?
  - Um cartão de estudo para a D64 em `CARTOES.md` (cache cifrada contra artefacto contra git scraping).

## T9. Acabar o x3 e medir a pp2 no teste, uma única vez (precisa do gold) — FEITA a 9 dez (D45)

**Resultado:** x3 completo (173 de 173, o último run com 0 chamadas). No teste, `eligibility` 80% → 92% e `sponsors` 49% → 87% com a pp2; passa os critérios técnicos da D30, falha só a revisão humana. Custo do x3: 1 032 460 tokens de entrada e 130 517 de saída, 0 €.


- **Objetivo:** fechar o x3 nos 16 itens do teste e nos 13 fora do gold que ficaram sem resposta quando a quota acabou (D46), e depois correr a medição pré-registada na D45.
- **Como** (depois de a quota renovar):
  ```bash
  cd py
  uv run radar-py extract --db ../out/fase3.db --providers gemini    # repetir até dar 0 chamadas
  uv run radar-py bakeoff --db ../out/fase3.db --providers gemini --prompt-version x3 --offline --split test --postprocess --ablation
  ```
- **Feito quando:** os números do teste estão no fim da D45, tal como saírem, com ou sem ganho.

## T10. Juntar o estado privado das duas máquinas — resolvida a 10 dez (x3 refeito aqui com a quota)

- **Problema:** a T9 correu noutro PC. As extrações x3 que lá se fizeram estão na `out/fase3.db` de lá; neste portátil o x3 cobre só 84 dos 100 itens do teste.
- **Como:** no PC onde correu a T9, copiar `out/fase3.db` para a pen; aqui, guardar a atual como `out/fase3.antes-t9.db` e pôr a da pen no lugar. Depois, `radar-py bakeoff --providers gemini --prompt-version x3 --offline --split test` tem de dar a cobertura de 100% e os números da D45.
- **De vez:** a Fase 5 prevê guardar o estado no git (snapshots) ou num armazenamento privado; até lá, há uma só base "dona" e as outras copiam-na.

## T11. Eventos com várias trilhas e o prompt x5 (ideia do Miguel, 10 dez) — candidato pronto a 13 dez (D68)

- **Exemplo:** o Nova AI Night tem duas trilhas: Builder (equipas até 4, das 12:00 às 22:00, constrói-se) e Hacker (sozinho ou em equipas de 2–3, das 19:00 às 22:00, sem construir). Para o Miguel são dois eventos diferentes.
- **Feito a 13 dez (D68), no ramo da T11:**
  - o esquema tem `tracks.items[]` (nome, equipa, horas, formato, o que se faz, citação) e `eligibility.students_quote` (a prova própria do `students_ok`);
  - o prompt x5 (o x4 + as trilhas + as regras de elegibilidade afinadas nos erros do x4 nos 346 itens de afinação) e a camada pp9, agora as versões por omissão (`extract`, `bakeoff`, `finalize`);
  - a Sheet mostra uma linha por trilha quando há ≥ 2: a 1.ª fica com o link do evento (e com U e V), as outras com `#trilha-<nome>`. O Rank é do evento. A decisão de uma trilha conta para o evento, e uma recusa só tira o evento se todas as trilhas decididas a derem;
  - o guia ganhou a secção v3.2 (trilhas e exemplos de elegibilidade das decisões da D58), **por aprovar pelo Miguel**.
- **Medido (afinação, não é adoção) [M]:** x5 extraído nos 346 itens (0 por fazer; 2.ª corrida com 0 chamadas). Nos 346: `eligibility` 88% (x4 + pp8) → **94% [91–96]** (x5 + pp9), +6,1 pp [+2,6; +9,5] pareado; `is_hackathon` 99% → 99%. Nos 196 do teste 2 (agora afinação): 84% → 93%. Trilhas: o x5 deu-as em 28 itens; depois da pp9 fica só o Nova AI Night (as outras 27 eram temas, público ou casos sem regras diferentes).
- **Falta:**
  1. o Miguel aprova (ou corrige) a secção v3.2 do guia e a dúvida "UC Berkeley" (D68);
  2. o commit do pré-registo do teste 3 (rascunho no fim da D68), **antes** de construir o teste 3;
  3. ~~o `--split test3` no código~~ **feito a 13 dez**, no ramo do teste 3: as divisões estão em `gold.TESTS` e `gold.SPENT_TESTS`, e o `--split all` é a afinação (os 150 e o teste 2 gasto, 346 itens) sem o `test3`. Os comandos estão na T13;
  4. um ingest novo, o teste 3 (`radar-py new-test`), os dois juízes com o guia v3.2, as decisões do Miguel e a medição única do x5 + pp9 (comandos na T13);
  5. depois, se o x5 for adotado: medir a revocação das trilhas (hoje só a precisão, 1 de 1) e, se o Miguel quiser, um Rank por trilha (horas diferentes; mexe no `rank.py`).

## T12. Revisão rápida do teste (precisa do Miguel, ~45 min, pode ser às partes)

- **Para o Miguel:** `cd py; uv run radar-py review --db ../out/fase3.db --split test --fast`, abrir `http://127.0.0.1:8765` e, em cada item, ver só `is_hackathon`, `eligibility` e `format` contra o texto, com as convenções da D51. Grava com Ctrl+Enter. Pode parar e continuar quando quiser.
- **Feito quando:** os 100 itens do teste estão revistos (mais os 9 do dev, são 109 ≥ 100, o mínimo da D30).
- **Depois:** com a quota do Gemini, `radar-py bakeoff --db ../out/fase3.db --providers gemini --split all` completa o x3. A seguir, `radar-py finalize --db ../out/fase3.db --write` (pp5) mede no teste e adota.

## T13. Passar a D30 com um teste novo (depois da D56)

- **Resultado (13 dez, D58): não passou.** O x4 + pp8 deu `is_hackathon` 98%, `eligibility` **84%** (Wilson 78%), citações 97%, p95 3,8 s e cobertura 100% nos 196 itens do teste 2 **[M]**. Falha só a `eligibility`. Nada adotado, nada afinado a olhar para o teste 2.
- **Próximo passo (decide o Miguel):** o teste 2 está gasto. Outra tentativa é a T11 (prompt x5), afinada só nos itens de afinação (os 150 e, agora, também os 196 do teste 2), mais um teste 3 com eventos que entrem depois de 13 dez e um pré-registo novo.

- **Teste 3 (D70): o código está pronto (13 dez).** Cada teste novo é uma linha em `gold.TESTS` (`py/radar/evals/gold.py`): o nome no gold (`split`), a decisão e o prefixo dos ids opacos. Daí saem os ficheiros e o rótulo: no teste 3, os lotes `t1`…, os ids `t001`…, a lista `dados/gold/teste3.txt`, `desacordos_d70.json`, `decisoes_miguel_d70.json`, a cópia `gold.antes-teste3.jsonl` e `adjudicated_by = "juizes-d70:opus+sonnet"` (mais `+miguel` ou `+opus-desempata`). Um teste medido vai para `gold.SPENT_TESTS` e passa a contar na afinação (o teste 2 desde a D68).
  - **Divisões:** `--split all` é a afinação, ou seja, os itens sem divisão e os dos testes gastos (346 hoje), nunca um teste por medir. `dev` e `test` são a divisão antiga dos 150, como antes. `test2` e `test3` são só esse teste. Num teste gasto, o `--write` é ignorado (reproduz a medição, mas não adota). Em `all`, os campos que os juízes não marcam (equipa, horas, prémios, patrocinadores…) medem-se só nos 150 que os têm.
  - **Comandos, por esta ordem** (depois do commit do pré-registo D70):
    ```bash
    # 0. ingest novo (depois de 13 dez) numa base própria, no WSL: go run ./go/cmd/radar ingest --db out/teste3.db
    cd py
    uv run radar-py new-test --db ../out/teste3.db                      # conta os eventos com texto fora do gold (mínimo 100)
    uv run radar-py new-test --db ../out/teste3.db --split test3 --build ../dados/gold/juizes/teste3 --per-batch 25
    #    → lotes t1…tN com ids t001…, o mapa em dados/gold/opus_mapping.json e a lista dados/gold/teste3.txt
    #    → exclui todos os itens do gold (afinação e testes anteriores); não se refaz se a lista já existir
    # 1. os dois juízes, às cegas, com docs/PROMPT_JUIZES.md (trocar a pasta teste2 por teste3 e copiar o check.py):
    #    t*.out.jsonl (Opus 5.5, esforço máximo) e t*.son.jsonl (Sonnet 5.5) em dados/gold/juizes/teste3
    uv run radar-py judges-agreement --db ../out/teste3.db --dir ../dados/gold/juizes/teste3 --new-test test3
    #    → kappa/AC1 Opus × Sonnet e os desacordos em dados/gold/desacordos_d70.json
    # 2. o Miguel decide os desacordos → dados/gold/decisoes_miguel_d70.json ({"fonte:id": {"campo": valor}})
    uv run radar-py judges-merge --db ../out/teste3.db --dir ../dados/gold/juizes/teste3 --new-test test3
    #    → itens novos com split="test3"; sem decisão, desempata o Opus (fica no adjudicated_by)
    # 3. extração x5 só nos itens do teste 3, repetida até dar 0 chamadas
    uv run radar-py extract --db ../out/teste3.db --providers gemini --ids ../dados/gold/teste3.txt
    # 4. a medição única: x5 + pp9 (os valores por omissão), offline, contra o teste 3
    uv run radar-py finalize --db ../out/teste3.db --split test3 --write --count-validated
    ```
  - **Depois da medição:** acrescentar `"test3"` a `SPENT_TESTS` (passe ou falhe, o teste 3 fica gasto) e, para um teste 4, uma linha nova em `TESTS` com outro prefixo.
  - **Afinação nos 346, num só comando** (os 150 estão numa base e os 196 noutra; `--also-db` só funciona com `--offline`): `uv run radar-py bakeoff --db ../out/x5-fase3.db --also-db ../out/x5-novas.db --providers gemini --prompt-version x5 --pp-version pp9 --postprocess --offline --split all`. Com o gold da D68, reproduz os números dela ao item **[M]**: x5 + pp9 dá `is_hackathon` 343/346, `eligibility` 324/346 (94% [91–96]), `open_to_portugal` 339, `students_ok` 331, `format` 320 e p95 3 971 ms; x4 + pp8 dá 342, 303, 334, 314, 314 e p95 3 577 ms. O `--split test2` na `x5-novas.db` dá a D58 (x4 + pp8: `eligibility` 165/196 = 84% [78–89]).

- **Estado (12 dez, 23:30, D58):** o teste 2 está construído e marcado. São 196 itens (Luma 165, Unstop 30, Devfolio 1). Os dois juízes passam o alvo nos 4 campos, e os 35 desacordos foram decididos pelo Miguel. O gold tem agora 346 itens: 150 de afinação e 196 com `split = "test2"`. Falta extrair o x4 em 39 itens, porque a quota grátis do Gemini acabou (volta ~08:00).
- **Para acabar** (o pré-registo está no commit `7edae0a`):
  ```bash
  cd py
  uv run radar-py extract --db ../out/fontes-novas.db --providers gemini --ids ../dados/gold/teste2.txt   # repetir até 0 chamadas
  uv run radar-py finalize --db ../out/fontes-novas.db --split test2 --write --count-validated            # UMA vez
  ```

- **Estado (12 dez, D57):** o passo 1 está feito. O x4 foi extraído e afinado nos 150 itens, e o candidato é **x4 + pp8** (`is_hackathon` 99%, `eligibility` 92%, `format` 94% e p95 3,2 s, nos 150 de afinação). Falta o passo 2 (o teste novo, quando `radar-py new-test` contar ≥ 100; hoje são 31) e o 3 (o ranking já usa o formato da extração; falta confirmá-lo na Sheet).

- **Onde estamos:** o Gemini x3 + pp7 dá `eligibility` 88% no teste (faltam 2 itens para os 90%) e `is_hackathon` 100% (D56). Esses 100 itens já não servem para medir.
- **1. Feito (D57):** x4 + pp8 é o candidato. Afinar com 150 itens: o dev (50) e o teste antigo (100), que agora pode ser usado para afinar. Um prompt **x4** que diz ao Gemini as regras do guia v3 (formato = como se entra; Portugal só pelas regras; estudantes pressupostos), em vez de as corrigir depois com regex. Re-extrai ~170 itens, ~1 M tokens, 0 € (2 dias de quota).
- **2. Teste novo:** os eventos que ainda não estão no gold. Hoje há 31 na `dia2.db`, mas **196 na `out/fontes-novas.db`**, com o Luma global e o dev.events (12 dez): já dá para construir. Quando houver ≥ 100, os dois juízes (Opus e Sonnet, guia v3) marcam-nos, o Miguel decide os desacordos por pergunta e mede-se **uma vez** (pré-registo antes).
- **3. Ranking:** "pode participar" = regras não excluem **e** (`remote`, ou local presencial em Portugal), com a nota "final presencial em X" na Sheet (D55).

## T14. Fonte Kaggle (feita a 13 dez, D60)

- **Feito:** os termos foram lidos (D59: ler pela API oficial = cinzento a favor; publicar = proibido). O adaptador `go/internal/sources/kaggle` está escrito, num ramo à parte. Lê `/api/v1/competitions/list`, aceita o token novo ou o `kaggle.json` antigo e, sem chave, o ingest salta a fonte em vez de falhar.
- **Feito a 13 dez (D60):** a chave do Miguel está em `C:\Users\mapga\.kaggle\access_token`. Há fixtures reais em `testdata/` (cortadas: sem descrições nem campos da conta) e testes em tabela de List e Normalize. O ingest numa cópia da base deu 11 itens, 0 erros, p95 404 ms e 0 mudanças na 2.ª corrida [M]. O `daily.yml` lê o segredo `KAGGLE_API_TOKEN`.
- **Falta (Miguel):** pôr o token nos GitHub Secrets (`KAGGLE_API_TOKEN`) antes do próximo push. O ranking passou a converter as equipas do Kaggle em pessoas no prazo (`rank-v2`, D61): o Kaggle passa de 3 para 1 no top 3.
- **Onde guardar a chave:** um `kaggle.json` vai para `C:\Users\mapga\.kaggle\kaggle.json` (no WSL, `KAGGLE_CONFIG_DIR=/mnt/c/Users/mapga/.kaggle`); um token novo vai para `C:\Users\mapga\.kaggle\access_token` (só o token) ou para `KAGGLE_API_TOKEN`. No Actions usa-se o segredo `KAGGLE_API_TOKEN`.

## T15. Fonte HackQuest (feita a 13 dez, D62)

- **Proposta (D59):** ler o `sitemap.xml` (115 URLs `/hackathons/<alias>`), pedir só as páginas que ainda não estão na base ou que mudaram (1 pedido/s, ~2 min na 1.ª corrida) e tirar do RSC (`self.__next_f`) o nome, as datas, `registrationClose` e o prémio total. Nunca o `/api/`. Só para uso pessoal (ranking e Sheet), fora da página pública.
- **Feito a 13 dez, com o OK do Miguel (D62):** o sitemap ficou de fora (16,5 MB, e o `lastmod` não distingue os que acabaram). A página `/hackathons` já traz no RSC a lista dos ativos (2 a 13 dez), por isso o adaptador `go/internal/sources/hackquest` pede a lista e a página de cada ativo com inscrições abertas: 4 pedidos por corrida. Há fixtures reais cortadas, testes em tabela (List, Normalize, paginação, falhas, RSC) e um teste do ingest de ponta a ponta (idempotência e guarda de 0 itens). O ingest numa cópia da base deu 2 itens, 0 erros, p95 1,2 s e 0 mudanças na 2.ª corrida [M].
- **Decidido pelo Miguel (13 dez, D62):** as stablecoins de dólar contam como USD 1:1 (também no Devfolio), e o HackQuest aceita dias com 0 abertos (`EmptyOK`).

## T16. Concorrência prevista (Fase 4, ponto 1; feita a 13 dez, D67 e D71)

- **Feito:** o histórico vem do Topcoder e do Hackster, as fontes com ler "cinzento, a favor" que dão inscritos **e** submissões de eventos terminados. O Devpost está proibido; o Zindi tem as duas contagens, mas os termos apontam contra; o Kaggle só dá equipas; o Devfolio deu 403 da Cloudflare. Tabela `past_events` (migração 0007), `radar backfill` e `radar-py concurrency`.
- **Resultado (D67) [M]:** 2 130 eventos (Topcoder 1 991, Hackster 139). No teste temporal pré-registado (426 eventos), o LightGBM dá MAE 8,60 (55%) contra 11,26 (72%) da mediana por fonte: −2,66, IC 95% [−5,25; −0,72]. Passa a regra de ganho, mas continua a errar ~metade das submissões.
- **O `rank-v3`** (submissões previstas no denominador e P(ganhar)) foi adotado pelo Miguel a 13 dez (D67).
- **O Zindi no histórico (D71, 13 dez):** o Miguel decidiu "Usa, por minha conta", só para o modelo (nunca na página pública). Fez-se assim:
  - `radar backfill --source zindi`: 233 competições públicas terminadas (as 286 privadas ficam de fora), 245 pedidos a 1 pedido/s, ~4 min, 0 falhas e 0 mudanças na 2.ª corrida [M];
  - a medição pré-registada, no mesmo corte da D67: o LightGBM com o Zindi **não** bate o rank-v3 de hoje. No teste todo, +2,64 submissões, IC 95% [−0,90; +6,28]. No Zindi, a mediana de ML de hoje (75,10) é melhor do que a mediana do próprio Zindi (83,96) e do que as árvores com o Zindi (90,86) [M]. **Nada muda** no `concurrency_model.json` nem no rank-v3: ficam os 0,336;
  - observação depois do teste [?]: a razão do Zindi subiu com o tempo (mediana 0,219 até jun 2023, 0,279 depois). Os 0,336 devem prever ~20% de submissões a mais no Zindi. Rever isto pede um pré-registo novo e competições que acabem depois de 13 dez.
- **Como repetir:**
  ```bash
  cp out/kaggle-ingest.db out/hist-d67.db
  go run ./go/cmd/radar backfill --db out/hist-d67.db --source topcoder --pages 20    # ~35 s
  go run ./go/cmd/radar backfill --db out/hist-d67.db --source hackster --ids 1-560 --interval 3s   # ~45 min; a 1 s houve 429
  cd py && uv sync --group ml && uv run radar-py concurrency --db ../out/hist-d67.db [--export radar/ml/concurrency_model.json]
  # D71: o Zindi numa cópia, e a medição (o --export só escreve se a tabela de casos o pedir)
  cp out/hist-d67.db out/hist-d71.db
  go run ./go/cmd/radar backfill --db out/hist-d71.db --source zindi    # ~4 min
  cd py && uv run radar-py concurrency --d71 --db ../out/hist-d71.db [--export ../out/z-d71-model.json]
  ```
- **Decide o Miguel:** (1) o Devfolio a dar 403 também no ingest diário; (2) se quer um pré-registo novo para rever a mediana das competições de ML com as competições do Zindi que acabarem daqui para a frente (ver a D71).
