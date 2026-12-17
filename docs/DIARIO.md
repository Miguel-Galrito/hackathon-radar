# Diário de engenharia

O que se fez, o que se descobriu e como retomar. Escrito para quem pega no projeto noutra máquina ou noutra sessão: uma pessoa ou um agente. As decisões formais estão em [DECISOES.md](DECISOES.md); aqui fica a cronologia e o que não cabe lá.

Legenda: **[M]** medido, **[C]** lido no código, **[?]** suposição.

## Como retomar (estado a 13 dez 2026, 20:00)

**Num minuto:** as Fases 0–2, 4 e 5 estão feitas; a Fase 3 continua sem modelo adotado.
- **Extração com LLM:** o x4 + pp8 falhou a D30 no teste 2 (D58). O candidato seguinte é o **x5 + pp9** (D68): `eligibility` 94% nos 346 itens de afinação **[M]**. O **teste 3 está pré-registado (D70)**, mas a base `out/teste3.db` só tem 55 eventos novos com texto e são precisos 100: junta-se o ingest dos próximos dias, sem tirar nenhum, e depois juízes → decisões do Miguel → extração x5 → `finalize --split test3` uma vez.
- **Ranking:** `rank-v3` (D67): o prémio divide-se pelas submissões previstas por um LightGBM treinado com 2 130 eventos terminados (Topcoder e Hackster).
- **Fase 4 medida:** concorrência (D67, adotada), deduplicação com embeddings (D65, não passa), classificador destilado (D66, não passa), revocação do filtro do Go (D63, ~94%; alargado na D69).
- **Fase 5 (D64):** cron diário, base na cache do Actions cifrada e página de saúde. **Só fica ativa com o push e o segredo `RADAR_DB_KEY`** (o Miguel cria-o).
- **Fontes:** Kaggle (D60) e HackQuest (D62) ligados; as stablecoins de dólar contam como USD (D62). O **Devfolio dá 403 da Cloudflare desde 13 dez**: pelas regras, não se contorna.
- **Site e chat (15 dez):** o site público é o `web/` (Vue, em inglês, 4 páginas, D72), a ler `data/*.json` do `radar-py site`. O `radar-py mcp` é um servidor MCP local só de leitura para conversar com o ranking no Claude (D73). **O site só fica no ar quando o Miguel ligar o GitHub Pages** (Settings → Pages → Source: GitHub Actions); o 1.º cron (14 dez) falhou no deploy por isso.

**Onde está cada coisa:**
- **Decisões:** [DECISOES.md](DECISOES.md), de D1 a D71 (a D71: o histórico do Zindi não melhorou o modelo de submissões, por isso nada mudou no ranking). As D52–D56 são o gold feito por juízes LLM; a D57 é o x4+pp8; a D58 é o teste 2 e o seu resultado; a D59 são os termos do dev.events, do HackQuest e do Kaggle; a D60 é o Kaggle ligado; a D61 é o `rank-v2` (equipas do Kaggle).
- **Convenções de marcação:** [GUIA_MARCACAO.md](GUIA_MARCACAO.md) (guia v3, decidido pelo Miguel por perguntas).
- **Fontes:** [FONTES.md](FONTES.md), com a medição de 20 candidatas a 12 dez, e [TERMOS.md](TERMOS.md).
- **Colunas:** [BLUEPRINT.md](BLUEPRINT.md). **Tarefas abertas:** [TAREFAS.md](TAREFAS.md).
- **Diagrama:** [arquitetura.html](arquitetura.html), animado (abre no browser).

**No git (público):** o código Go (ingest e fontes, agora com o Kaggle) e Python (ranking, Sheet, página, extração, evals, juízes), as migrações 0001–0005, os docs, o `adopted.json` (ainda vazio) e o `Modelfile` do Ollama.

**Fora do git (privado), que não chega a outra máquina com `git pull`:**

| O quê | Onde | Como se recria |
|---|---|---|
| Chave do Gemini | `.env` na raiz | copiar `.env.example` e pôr a chave |
| Token do Kaggle | `C:\Users\mapga\.kaggle\access_token` (no WSL, `KAGGLE_CONFIG_DIR=/mnt/c/Users/mapga/.kaggle`) | kaggle.com → Settings → API → novo token |
| Perfil pessoal | `perfil.yaml` | à mão; o modelo é `perfil.example.yaml` |
| Bases SQLite | `out/*.db` (`fase3.db` = avaliação com o gold; `fontes-novas.db` = com o Luma global e o dev.events) | `go run ./go/cmd/radar ingest --db out/radar.db` (~7 min com o Luma global) |
| Gold v3, juízes, decisões do Miguel | `dados/gold/` (`gold.jsonl`, cópias `gold.antes-*`, `juizes/guia-v1-v2` e `juizes/guia-v3` com os lotes e as marcações do Opus e do Sonnet, `opus_mapping.json`, `decisoes_miguel_d54.json`) | **não se recria**: copiar à mão |
| Notas de contexto, links e scripts da sessão | `privado/` (ver `privado/NOTAS-PARA-RETOMAR.md`) | não se recria |

**Comandos:**
```bash
go run ./go/cmd/radar ingest --db out/radar.db [-source luma,devevents] [-accept-growth luma]   # WSL/Linux
cd py && uv sync && uv run pytest
uv run radar-py rank --db ../out/radar.db
uv run radar-py extract --db ../out/radar.db --providers gemini          # prompt x4 (PROMPT_VERSION)
uv run radar-py bakeoff --db ../out/fase3.db --providers gemini --prompt-version x4 --offline --split all --postprocess --pp-version pp8
uv run radar-py new-test --db ../out/fontes-novas.db [--build <pasta>]  # T13
uv run radar-py judges-agreement|judges-merge --db ../out/fontes-novas.db --dir ../dados/gold/juizes/teste2 --prefix n [--new-test]  # D58
uv run radar-py extract --db ../out/fontes-novas.db --providers gemini --ids ../dados/gold/teste2.txt
uv run radar-py judges-agreement|judges-merge --db ../out/fase3.db --dir <pasta dos lotes>
uv run radar-py finalize --db ../out/fontes-novas.db --split test2 --write --count-validated   # já corrido a 13 dez (D58); não repetir
```

**Cuidados aprendidos:**
- Fechar o `radar-py review` antes de reescrever o gold: o servidor grava a versão que tem em memória por cima.
- No Git Bash, `wsl.exe --cd "/mnt/c/..."` precisa de `MSYS_NO_PATHCONV=1`.
- A quota gratuita do Gemini acaba (o `Retry-After` chegou às 7 h): o runner passa a `QuotaExhausted` e repete no dia seguinte.
- Um teste só se usa uma vez por pré-registo.

## 8 dez 2026: Fase 2 (ranking, Sheet e página)

- Ranking por regras: prémio em EUR ÷ inscritos ÷ horas × fator CV × fator prazo (D23). 255 itens em ~0,3 s, e o 2.º run deu 0 mudanças **[M]**.
- **Descoberta:** 7 dos 10 primeiros eram rondas estaduais indianas do "Craft N Code", com 1 a 14 inscritos. Uma regra de texto ("exclusively for students … across <estado>") apanhou 13 de 13 **[M]** (D25).
- O Python não consegue escrever nas tabelas do Go: há um *authorizer* do SQLite na ligação, com teste **[C]** (D22).
- Sheet: o código escreve o separador "Radar" e nunca escreve nas colunas U e V do Miguel **[C]** (D27).
- **Descoberta:** no GitHub Actions a base é nova em cada run, e o `first_seen_at` marcava tudo como "NOVO". A etiqueta passou a viver na própria Sheet.
- Página pública: allowlist de fontes, 75 eventos, 31 KB **[M]**. Print: [docs/img/fase2-pagina-publica-desktop.png](img/fase2-pagina-publica-desktop.png).
- Paridade com a pesquisa manual: 3 de 28, porque 18 das 28 são do Devpost, que está fora pelos termos **[M]**.

## 8–9 dez 2026: Fase 3 (extração com LLM e evals)

**Construído:**
- o esquema Pydantic com citação obrigatória por campo, verificada por código;
- o cliente compatível com a API da OpenAI (Gemini, GitHub Models, Groq, Ollama), com retries, failover e ritmo por minuto;
- a cache por `content_hash` e versão do prompt;
- o gold set de 150 itens com uma página local de revisão;
- o bake-off com IC de Wilson;
- a regra de adoção, posta no git antes do 1.º resultado (D30, commit `d468c84`).

**Cronologia e descobertas:**
1. **Gold pré-preenchido pelo Claude:** 6 agentes em paralelo, 150 de 150 itens válidos, todas as citações encontradas no texto **[M]**.
2. **O `gemini-2.5-flash-lite` do plano já dá 404.** O Flash-Lite atual é o `gemini-3.5-flash-lite`, e o id ficou fixo (sem `-latest`) (D37).
3. **A chave nova do Google começa por `AQ.`** e não por `AIza`, e tem 53 caracteres. Funciona **[M]**.
4. **Primeiro run (x1, 150 itens):** `eligibility` a 31%, porque o Gemini dava `partners_only=false` onde o gold tinha `null` (89 itens). `is_hackathon` ficava `null` em 20 itens. A "plataforma" era o Devfolio ou o Unstop **[M]**. Eram convenções, não falta de compreensão.
5. **Antes de mudar o prompt:** a divisão dev (50) / teste (100) foi para o git (D38, commit `abb6c3b`), para não afinar no teste.
6. **x2 no dev:** as citações válidas caíram para 87%. Vi uma a uma as falhas que inspecionei: **eram Markdown** (`**36 hours**` citado sem os asteriscos), não alucinações. O verificador passou a ignorar os marcadores (D39), e a resposta bruta passou a ficar guardada (coluna `raw`, `radar-py reverify`). Depois disso, as citações válidas foram 99% no dev **[M]**.
7. **x2 no teste:** `is_hackathon` 94%, `eligibility` 81%, citações 98%, p95 de 3,9 s, contra o pré-preenchimento **[M]**.
8. **Quota grátis do Gemini:** acabou ao fim de ~490 pedidos num dia. O 429 traz `retryDelay` no corpo (27 999 s). O cliente parou limpo **[M]**.
9. **2.º run seguido: 0 chamadas** ao vivo **[M]**.
10. **Ollama** (`qwen2.5:3b`, CPU Intel Core Ultra 7 155H, prompt x1, dev): `is_hackathon` 60%, citações 71%, 16% de respostas inválidas, p95 de 73 s **[M]**. O contexto por omissão cortava os prompts: o `Modelfile` passou a pôr `num_ctx 8192`.
11. **LLM-juiz** (a pedido do Miguel, em vez da revisão humana): o Claude Sonnet decidiu às cegas, como A ou B, os 109 campos de desacordo em 72 itens. Deu razão ao **pré-preenchimento em 88** e ao Gemini em 15; os outros 6 foram "ambos" ou "nenhum" **[M]**. O pré-preenchimento também é do Claude, por isso há suspeita de preferência pela própria família (D41).
12. **Contra o gold adjudicado, no teste (88 itens):** `is_hackathon` 95%, `eligibility` 84%, `hours` 85% **[M]**.
13. **Defeito encontrado no Windows:** o `ThreadingHTTPServer` liga a porta com `SO_REUSEADDR`, e isso deixa dois servidores escutar na mesma porta sem erro. A página de revisão mostrava dados velhos, servidos pelo processo antigo. O servidor passou a ligar a porta em modo exclusivo, com teste.

**Prints:** [docs/img/fase2-pagina-publica-desktop.png](img/fase2-pagina-publica-desktop.png). Os da página de revisão ficam em `dados/prints/` (privado), porque mostram texto das fontes.

## Lições que valem cartões de estudo

- Antes de culpar o modelo, abre os casos que falharam. Os 91% de citações "falsas" eram Markdown.
- Escreve a regra de adoção, e a divisão dev/teste, antes de veres resultados. O git é a prova.
- Uma convenção de rótulos (`null` contra `false`) pode valer mais pontos do que trocar de modelo.
- Um LLM-juiz da mesma família que um dos candidatos não é neutro, mesmo às cegas.
- "Grátis e ilimitado" (Ollama) não chega se a qualidade não passa a regra.

## 9 dez 2026: push da Fase 3 e o Ollama por dentro

- Push do `main` para o GitHub (`08499f1`): o CI passou em go, python e secrets **[M]**.
- **Como o Ollama guarda um modelo** (visto no disco, `%USERPROFILE%\.ollama\models`):
  - um único ficheiro grande com os pesos (`blobs/sha256-5ee4…`, 1,84 GB, formato GGUF, matrizes quantizadas a ~4 bits e o tokenizador);
  - ficheiros minúsculos com o template, a licença e os parâmetros (por exemplo `{"num_ctx":8192,"temperature":0}`);
  - um *manifest* por modelo, com a lista dos blobs. O `radar-qwen2.5-3b` reutiliza o blob de pesos do `qwen2.5:3b` sem o copiar.
- **Os blobs são endereçados por conteúdo:** o nome é o SHA-256 do conteúdo. Verifiquei os 9: estão todos íntegros **[M]**. Editar um à mão (por exemplo a temperatura) faz o hash deixar de bater e o Ollama dá o ficheiro como corrompido. Mudar parâmetros faz-se no `Modelfile` e com `ollama create`, ou em cada pedido. O nosso cliente já envia `temperature: 0` em cada chamada, e isso manda mais do que o valor do blob.
- O programa do Ollama ocupa 3,4 GB, quase tudo bibliotecas de GPU (CUDA, HIP) que um portátil com Intel Arc não usa.

## 9 dez 2026: camada determinística depois da LLM (pp1, D44)

- **Sem chamar nenhum modelo:** regras de código sobre a extração já verificada, escolhidas com os erros do dev. Dos 14 erros de `eligibility` no dev, 13 eram um `open_to_portugal` sem a prova certa: "from across India" a descrever o público lido como restrição, ou uma morada em Lisboa lida como "aberto" **[M]**.
- A regra pede, à citação, uma frase de elegibilidade com um lugar (para `false`) ou uma abertura geográfica (para `true`); sem isso, abstém-se. Mais 5 regras pequenas (convenções da equipa e de `partners_only`, horas de calendário) **[C]**.
- **Pré-registo antes do teste:** D44 com as regras e o plano no commit `1171ca4`, e só depois o teste, uma vez **[C]**.
- **Teste (100 itens, x2):** `eligibility` 84% → **96% [90–98]**, `open_to_portugal` 86% → 97%, `hours` 82% → 85%, `is_hackathon` igual (95%). 20 mudanças: 15 corrigem, 1 estraga, 4 trocam um erro por outro **[M]**. Com a camada, o Gemini x2 passa os critérios técnicos da D30; falha só a revisão humana.
- **Lição:** no dev o ganho foi +24 pp e no teste +12 pp. Afinar e medir no mesmo conjunto teria vendido o dobro.

## 9 dez 2026: pp2 (patrocinadores) e a pp1 no x3 (D45)

- A pp1 transfere-se para o x3 sem mudar nada: no dev, `eligibility` 66% → 92% **[M]**.
- **Patrocinadores:** o Gemini põe quem organiza (o núcleo de estudantes, a universidade) como patrocinador. O gold mantém os núcleos que são apresentados como parceiros. Por isso a regra olha para o **papel no texto** ("organized by X" sem "partner" ao lado) e para o organizador do ingest, não para o tipo de nome. No dev: 60% → 98% **[M]**.
- Um teste apanhou um "Sponsored by" da frase seguinte a contar; as janelas de contexto param agora no fim da frase **[C]**.
- O teste do x3 ainda estava a correr: o comando está pré-registado na D45 **[C]**.

## 9 dez 2026 (tarde): T1, T2, x3 e o melhorador

- **T1 feita:** o x2 cobre os 100 itens do teste e os 23 fora do gold. 2.º run com 0 chamadas **[M]**. O Gemini deu vários `503` que passaram ao fim de 2 a 6 runs, sempre só nos itens em falta (D33: os erros repetem-se no run seguinte).
- **T2 feita (D43):** o Ollama com o JSON forçado deu 0 respostas inválidas, mas a mesma qualidade, e ficou 50% mais lento. O que falta ao Qwen 3B é capacidade, não formato **[M]**.
- **x3 (D42, D46):** prémios por lugar, patrocinadores, formato e local. No dev: `prizes` 90%, `format` 84%, `sponsors` 60% → 98% com a pp2 **[M]**. O teste ficou a 84% porque a quota acabou; a medição da pp2 no teste espera pelo x3 completo (D45).
- **Melhorador do modelo:** uma sessão à parte fez as camadas pp1 e pp2 fora da LLM, sem chamar modelos. Com a pp1, o x2 no teste passa de 84% para 96% em `eligibility`, e o `gemini+pp1` passa todos os critérios técnicos da D30 **[M]**.
- **Fila do Miguel:** 20 decisões do juiz marcadas com ★ para confirmar (T3).

## 9 dez 2026 (fim da tarde): T9 noutro PC

- **PC novo** (Windows, Ryzen 5 PRO 3350GE, 30 GB de RAM, Radeon RX 580 com 4 GB). O repo foi clonado de novo. Os ficheiros privados (`dados/gold/`, `out/fase3.db`) vieram numa pen: 22 ficheiros, com os hashes conferidos. O `git status` não os mostra.
- **Descoberta (ambiente):** dentro da app Claude, o `uv` não consegue instalar o Python em `%APPDATA%` ("Missing expected target directory for Python minor version link"). Com `UV_PYTHON_INSTALL_DIR=D:\code\.uv-python` funciona. 170 testes verdes **[M]**.
- **Chave do Gemini:** é a gratuita, por isso não se pôs `RADAR_LLM_GEMINI_RPM=60` (fica nos 10 rpm do código).
- **x3 acabado:** 3 runs (29 → 2 → 0 chamadas). O 1.º deu 26 ok, 1 inválida e 2 erros, que passaram no run seguinte (D33) **[M]**.
- **Teste da pp2, uma única vez (D45):** `eligibility` 80% → 92% [85–96], `sponsors` 49% → 87% [79–92] **[M]**. No dev, `sponsors` tinha dado 98%: a mesma queda de ~11 pp entre dev e teste que se viu na D44. **Descoberta:** no teste, o x3 sem camada era pior que as regras das Fases 1–2 em `sponsors` (49% contra 84%), e com a pp2 fica só 3 pp acima delas.
- **Custo do x3:** 1 032 460 tokens de entrada e 130 517 de saída, ~5 970 e ~750 por item, 0 € **[M]**.
- **Em paralelo:** duas sessões em worktrees, cada uma no seu ramo e sem tocar no teste nem no Gemini: `pp3-camadas` (D47, camadas pós-LLM validadas com CV no dev) e `evals-colunas` (D48, bootstrap, McNemar, orçamento do teste e colunas candidatas para um x4). Não se testou o Ollama nesta máquina: a RX 580 tem 4 GB e o 3B já tinha falhado no PC anterior (D37, D43).

## 9 dez 2026 (fim da tarde): um dia de produção e o estado privado dividido

- **T9 feita noutro PC** (D45): o x3 + pp2 no teste dá `eligibility` 92% e `sponsors` 87%, e passa todos os critérios técnicos da D30. Falha só a revisão humana **[M]**.
- **Ingest de 9 dez numa cópia da base** (`out/dia2.db`, para não mexer nos hashes do gold): 0 erros fora da NASA. Novos ou mudados desde 8 dez: Unstop 7 novos e 15 mudados, Devfolio 1 e 1, Zindi 2 mudados, MLH 1 mudado **[M]**.
- **O incremental de um dia:** 24 dos 181 itens com texto precisam da LLM (8 novos e 16 com o bruto mudado) **[M]**. Os outros 157 saltam por terem o mesmo `content_hash`. Bate com a estimativa do plano (~100 por semana).
- **Descoberta:** o estado privado (`out/*.db`, `dados/`) diverge entre máquinas. As ~29 extrações x3 da T9 ficaram na base do outro PC, e este portátil ainda as conta como "por fazer" (mais 25 candidatos falsos). O git só leva o código; até a Fase 5 guardar o estado, a base tem de viajar à mão (T10).

## 9 dez 2026: pp3 no dev, e o que é problema do gold (D47)

- `trains_models`: uma regra pequena (um `false` precisa de uma citação que diga o que se constrói) dá **+2 no dev** (74% → 78%) **[M]**. "App de IA → `false`" corrigia 5 e estragava 6 **[M]**.
- `format` e `hours`: os erros que ficam são convenções do gold que se contradizem. Um local sozinho é `in_person` em 4 itens e `null` em 3; uma triagem online antes de um evento presencial é `hybrid` em 4 e `in_person` em 2 **[M]**. Não se afinam regras contra o gold: a convenção fica para o Miguel decidir.
- Com +2 itens (abaixo do limiar de 3), **o teste não foi usado** pela 3.ª vez. A pp3 fica no código, mas a versão por omissão continua a ser a pp2 **[C]**.

## 9 dez 2026: ensemble x2 × x3, só no dev (D49)

- A concordância entre as duas versões do prompt é um bom sinal de confiança: onde discordam, o x3 acerta 1 em 10 **[M]**. Mas depois da pp2 já não discordam em nenhum campo crítico (50 de 50), por isso o ensemble não tem nada para fazer aí **[M]**.
- O ensemble ganha +2 itens sobre a pp3 (em `students_ok`) e custa duas chamadas por item. Fica de fora; a medição fica no `radar-py ensemble-check` **[M]**.
- Em `eligibility`, a confiança máxima (as versões concordam e a citação tem uma palavra de elegibilidade) cobre 66% dos itens com 100% de exatidão: serve para marcar "confirmar" na Sheet **[M]**.
- Surpresa: no dev, o x2 sozinho é melhor do que o x3 em `eligibility` e `trains_models` (+2 e +5). O teste da D44/D45 aponta no mesmo sentido. Fica para quem decide o prompt **[M]**.
- Adenda à D49: duas regras de uma auditoria do ranking (exclusões como "other than from NIT Trichy" lidas como restrição; "competition" que descreve construção) mudam só os 2 itens de onde vieram, e esses 2 são do **teste**. No dev, +0. Ficam como pp4, fora da omissão **[M]**.
- Tirar a plataforma ("Unstop") dos patrocinadores: −1 no dev, ou 0 mudanças se se respeitar "powered by". A D42 conta "powered by" como patrocínio e o gold mantém a plataforma em 6 itens. É uma escolha de apresentação na Sheet, não um erro da LLM **[M]**.

## 9 dez 2026 (noite): fecho da Fase 3 preparado (D50)

- Merge da pp3/D47 do melhorador (`314d27f`): a pp3 não foi ao teste (+2 no dev, abaixo do limiar de 3).
- **Corrigido:** o bake-off mudava de referência (e de divisão dev/teste) assim que houvesse um item revisto. Agora a referência é sempre o gold todo **[C]**.
- **Novos comandos:** `judge-agreement` (juiz × Miguel nas ★, por lado escolhido), `finalize` (concordância → bake-off → adoção → ranking, página e Sheet) e a variável `RADAR_ADOPTED` (pré-visualização). Fotografia do gold antes da revisão em `dados/gold/gold.antes-revisao.jsonl`.
- **Pré-visualização com o Gemini adotado:** 49 eventos na página (69 hoje), 50 → 37 abertos. A auditoria das 20 exclusões novas deu 18 certas e 2 erradas **[M]**. Os 2 erros eram itens do teste (fuga registada na D49/D50). As regras pp4 deram +0 no dev e não entram; a plataforma como patrocinador está certa pela D42. Prints em `dados/prints/2026-12-09-site-{atual,preview}.png` (privados).
- **Pesquisa de literatura** (agente): auto-preferência de juízes, abstenção seletiva, reutilização do holdout, Wilson e McNemar. As referências estão em `docs/LINKS.md`. A mais acionável: medir a auto-preferência do juiz pelo lado que o Miguel desfaz nas ★ (o juiz escolheu o lado Claude em 81% dos casos).

## 10 dez 2026 (madrugada): revisão do Miguel e pp5 (D51)

- **Defeito apanhado antes de estragar:** a página de revisão gravava só os campos do formulário e apagava os prémios, os patrocinadores e o formato do item. Foi corrigido antes da primeira gravação; confirmou-se que os 21 itens revistos ficaram com esses campos intactos **[M]**.
- **T3:** o Miguel reviu 21 itens. Juiz × Miguel: 65% **[M]**, por isso o juiz não conta para a D30. Convenções novas (formato com final presencial, Portugal "online e livre", extras) aplicadas ao gold e à pp5: `format` no dev 84% → 98% **[M]**.
- **Quota do Gemini esgotada** (volta ~08:00); a pen não tinha a base do outro PC.
- **Artefacto:** `docs/arquitetura.html`, com o diagrama animado de um dia de produção, um exemplo real (HackNorth) e o prompt. Também está publicado como artefacto privado do Miguel.

## 10 dez 2026 (manhã): x3 completo neste PC (T10 resolvida)

- Com a quota de volta: 16 chamadas (13 ok, 3 com 503) e depois 3 (ok). O x3 cobre os 150 itens do gold, 0 € **[M]**. A base do outro PC já não é precisa.
- O bake-off `--split all` usado para preencher também escreve números do teste no relatório; **não foram lidos** (só a linha da cobertura), para o teste continuar com uma só medição pendente, a do fecho.
- Falta só a T12 (revisão rápida dos 88 itens do teste, do Miguel) e depois o `finalize --write`.

## 12 dez 2026: gold por juízes LLM (D52–D56) e a medição final

- O Miguel não quis marcar mais à mão. A opinião dele entrou por perguntas com contexto (cerca de 20), que deram o **guia de marcação v3** (`docs/GUIA_MARCACAO.md`): `format` = como se entra, `location` = onde se tem de estar, `open_to_portugal` = só as regras.
- **Juízes:** Opus 5.5 (esforço máximo) e Sonnet 5.5, às cegas. A calibração contra o Miguel falhou com o guia v1 e passou entre juízes com o v2 e o v3 (κ ≥ 0,87 nos 4 campos com o v3) **[M]**. Os pré-registos foram feitos antes de cada passo (D52–D56).
- **pp7** (afinada só no dev): `format` 60% → 92% e `eligibility` 86% → 92% no dev **[M]**.
- **Teste (uma vez):** `is_hackathon` 100%, `eligibility` **88%** (< 90%: não passa a D30), `format` 89%, citações 99%, p95 8,3 s **[M]**. Nada adotado. Próximo: T13.
- **Incidente evitado:** o servidor de revisão ficou aberto enquanto o gold era reescrito, e uma gravação na página teria apagado o gold novo. Parei-o antes de alguém gravar.
- **12 dez (noite), D57:** x4 extraído nos 150 itens (0 €). O x4+pp8 dá `is_hackathon` 99%, `eligibility` 92%, `format` 94% e p95 3,2 s nos 150 de afinação **[M]**. É o candidato para o teste novo; nada adotado. Descoberta: o x4 citava o nome do evento em vez do texto (8 itens), e a pp8 corrige-o.

## 12 dez 2026 (noite): fontes novas

- Sem Chrome (a extensão não estava ligada), a medição fez-se por HTTP direto, como o ingest: 20 candidatas, 4 boas (docs/FONTES.md).
- **Implementadas:** o Luma com 6 pesquisas globais (3 → **175** hackathons) e o adaptador novo `devevents` (**46**, 33 online). 0 erros, idempotentes (0 mudanças na 2.ª corrida) **[M]**. A base passou de 255 para 481 eventos.
- `radar ingest -accept-growth <fonte>`: desliga a guarda do triplo numa só corrida, como decisão explícita que fica no log. No Actions não é precisa, porque a base começa vazia até à Fase 5.
- **Por fazer:** o Kaggle (precisa da chave do Miguel); o HackQuest (ler os termos; dados em RSC); os termos do dev.events, para o poder publicar.

## 12 dez 2026 (noite, 23:00–23:30): T13, o teste novo marcado; termos das fontes novas

- **Pré-registo primeiro** (D58, commit `7edae0a`), antes de os juízes verem os itens: são 196 eventos fora do gold, que entram todos. O guia ganhou a secção v3.1 (`min_age` e `partners_only`, a regra que o prompt x4 já tinha), e o prompt dos juízes está em `docs/PROMPT_JUIZES.md`.
- **16 juízes em paralelo** (8 lotes × Opus com esforço máximo e Sonnet), às cegas, ~10 min. Opus × Sonnet: `is_hackathon` 100%, `students_ok` κ 0,89, `open_to_portugal` AC1 0,95, `format` κ 0,87. Os 4 passam; 0 citações inválidas **[M]**.
- **O Miguel decidiu os 35 desacordos em 7 perguntas** (2 rondas de AskUserQuestion). Os padrões: restrições a uma instituição ou cidade, "worldwide/from anywhere", "todos os níveis" e indícios de presencial sem local.
- **Código novo:** `GoldItem.split` ("test2"); `--split test2` no `bakeoff`, no `finalize` e no `review`; `judges-agreement`/`judges-merge --prefix n --new-test` (módulo `radar/evals/judges.py`, com 8 testes); `extract --ids`. O merge antigo reproduz o gold v3 (536/14/2, só o TecStorm difere, como devia), e o bake-off de afinação repete a D57.
- **Extração x4 do teste 2:** 157 de 196, 0 inválidas, p95 3,4 s; a quota grátis acabou (`Retry-After` de 8,6 h) **[M]**. A medição única espera pelo resto.
- **Descoberta:** muitos eventos do Luma com "hack" no nome são workshops, meetups ou "hack nights" sociais. Pela regra "a palavra decide" (guia v3), os dois juízes marcaram-nos como hackathon (191 de 196). Isto é uma escolha do guia, não um erro; se o ranking precisar de os separar, é uma conversa para depois do teste.
- **Termos (D59):** o dev.events não tem termos e o FAQ convida a seguir o RSS, por isso entrou na página pública com crédito. O HackQuest só licencia uso pessoal (fica fora da página; o adaptador está proposto na T15). O Kaggle (termos lidos no browser da app, porque são só JavaScript) permite uso pessoal pela API e proíbe publicar.

## 13 dez 2026: a medição única do teste 2 (falha) e o Kaggle ligado

- **A espera pela quota falhou:** o processo em segundo plano que esperava pelas 08:05 morreu antes de correr. A extração correu às 13:05: 39 chamadas, 38 ok e 1 erro (repetido a seguir), 0 inválidas, p95 4,6 s. A 3.ª corrida deu 0 chamadas **[M]**.
- **Medição única (D58):** o x4 + pp8 dá `is_hackathon` 98%, `eligibility` 84% [78%–89%], `open_to_portugal` 94%, `students_ok` 89%, `format` 88%, citações 97%, 0 inválidas, p95 3,8 s e cobertura 100% **[M]**. Falha a D30 na `eligibility`. Nada adotado e nada afinado a olhar para o teste.
- **Kaggle (D60):** o Miguel criou um token novo e guardou-o em `~/.kaggle/access_token`, sem o pôr no chat. O pedido real obrigou a três mudanças: a API recusa `category=all` (HTTP 400), não dá `newEntrantDeadline` e devolve o `ref` como URL inteiro. Das 22 abertas, 11 são "Getting Started" permanentes e ficam de fora. Ingest numa cópia: 11 itens, 0 erros, p95 404 ms, 0 mudanças na 2.ª corrida **[M]**.
- **Descoberta:** com o `rank-v1` atual, o Kaggle fica com os 3 primeiros lugares. O "Physical Engineering's Last Exam" (Google, $400 000, 257 equipas) tem score 71,8, contra 2,2 do 2.º **[M]**. O `participants` do Kaggle conta equipas e o prémio vai só para os primeiros, por isso o "prémio por inscrito" exagera. Não se mudou o ranking: decide o Miguel.
- **Lição [?]:** o processo saiu com o código 4 logo depois de começar a esperar; um `sleep` de 8 h em segundo plano pode não sobreviver à sessão. Para esperar pela quota, é melhor uma tarefa agendada ou correr à mão no dia seguinte.

## 13 dez 2026 (tarde): rank-v2, as equipas do Kaggle (D61)

- O Miguel pediu para ajustar o ranking depois de ver o Kaggle nos 3 primeiros lugares.
- **Causa:** era de unidades. O Kaggle conta equipas, e equipas de hoje numa competição de meses. Não era preciso inventar pesos novos.
- **rank-v2:** as equipas projetam-se até ao prazo ao ritmo atual (pelo menos 7 dias decorridos) e multiplicam-se pelos membros (2 com o André, senão 1). As medianas deixam de misturar equipas e pessoas.
- **Resultado na cópia da base:** os lugares do Kaggle passam de 1, 2, 3, 9, 12 para 1, 4, 9, 27, 28. A Google ($400 000, 257 equipas) continua em 1.º, com score 21,2 contra 1,07 **[M]**. A projeção é uma escolha [?], e a Fase 4 troca-a por dados.

## 13 dez 2026 (tarde e noite): seis agentes em paralelo, e as decisões do Miguel

- O Miguel pediu "faz tudo". Lancei 6 agentes, cada um num ramo (worktree), com hosts de rede separados e só um a usar a quota do Gemini: HackQuest (D62), rejeitados do filtro (D63), Fase 5 (D64), deduplicação e classificador (D65, D66), concorrência prevista (D67) e o prompt x5 (D68). Antes, juntei o grupo opcional `ml` ao pyproject, para não haver conflitos no `uv.lock`. O merge de cada ramo foi feito por mim, com os testes Go e Python a correr depois de cada um.
- **Juízes LLM em dois pontos novos** (Opus e Sonnet, às cegas): os 139 rejeitados (κ 0,97; 1 desacordo, decidido pelo Miguel) e 197 pares de duplicados (κ 1,00) **[M]**.
- **Decisões do Miguel:** stablecoins de dólar = USD; HackQuest aceita 0 abertos; filtro alargado no nome; guia v3.2 aprovado; uma instituição na regra de quem participa dá `false` (2 itens do gold mudaram); as trilhas partilham o Rank; `rank-v3` adotado, com o modelo no repo público; o Zindi entra no histórico "por conta dele".
- **Ingest de 13 dez à noite (`out/teste3.db`)** **[M]**: 30 eventos novos (Luma 20, Unstop 4, MLH 2, HackQuest 2, Hack Club 1, Topcoder 1), 0 erros fora do Devfolio (403) e do watch (NASA). Para o teste 3 há 55 eventos com texto fora do gold.
- **Zindi no histórico (D71):** 233 competições terminadas (245 pedidos, 0 falhas, 0 mudanças na 2.ª corrida). Com elas, o modelo perde no teste temporal pré-registado (+2,64 de MAE, IC [−0,90; +6,28]), por isso o `concurrency_model.json` e o rank-v3 ficaram iguais **[M]**.
- **Lição:** juntar as decisões no fim do DECISOES em paralelo dá conflitos em todos os merges. Um script ordena as secções por número (D60…) e resolve-os sem perder texto.

## 15 dez 2026: o site em Vue (D72) e o MCP local (D73)

- **Pedido do Miguel (13 dez):** um front-end para mostrar o projeto a recrutadores e uma forma de "falar com o Claude sobre o ranking". Escolheu, por perguntas: site + MCP local; Vue + Vite (skill `design-jose`); site só em inglês.
- **O 1.º cron (14 dez, 22:56 UTC; o GitHub atrasou-o ~17 h) [M]:** o job `radar` correu (ingest, extração, dados), mas o `pages` falhou com "Ensure GitHub Pages has been enabled": o Pages nunca foi ligado no repo. Sem o segredo `RADAR_DB_KEY`, a base também não ficou guardada.
- **Dois agentes em paralelo:** eu no site (Partes A–C) e um fork num worktree no MCP (ramo `mcp-servidor`, Parte D). O merge foi sem conflitos (o `cli.py` mudou em funções diferentes).
- **Ingest fresco numa cópia (`out/teste3.db` → `out/web.db`, 15:11 UTC) [M]:** 12 fontes ok; o Devfolio deu 403 (já conhecido) e o **Luma deu 429** numa página de evento. Causa: outra sessão começou um ingest na `out/teste3.db` 80 s depois, e os dois processos pediram ao Luma ao mesmo tempo (~2 pedidos/s). Os dois levaram 429. A outra sessão mudou a seguir o Luma para que uma página falhada tire só esse evento (`PartialError`, commit `f38672a`). **Lição:** nunca correr dois ingests ao mesmo tempo na mesma máquina; o teste 3 ficou sem o Luma deste dia (repetir com `--source luma`).
- **A mesma pasta, duas sessões:** a outra sessão mudou o checkout para o `main` enquanto eu tinha mudanças por fazer commit; vieram atrás, sem perdas. Antes de um commit, confirmar o ramo com `git branch --show-current`.
- **Site [M]:** 105 eventos publicáveis, 20 fora pelos termos, JSON de 62 KB; JavaScript partilhado de 92,7 KB com gzip (a maior parte é o motion-v). Verificado no browser a 1280 px (escuro) e a 375 px (claro): no telemóvel, o cabeçalho transbordava e os filtros ocupavam meio ecrã; corrigido (o nome esconde-se, os filtros passam a 2 colunas). Contas do "Why #N" confirmadas à mão (ex.: 1 744 € ÷ 14 ÷ 25 h = 4,98).
- **Prints:** [img/site-home-desktop-escuro.jpg](img/site-home-desktop-escuro.jpg), [img/site-ranking-why-desktop-escuro.jpg](img/site-ranking-why-desktop-escuro.jpg), [img/site-ranking-why-375-claro.jpg](img/site-ranking-why-375-claro.jpg). Foram tirados com o painel do browser em segundo plano, onde as animações não correm; para os prints, uma regra CSS temporária pôs as secções no estado final (o código não mudou).
- **MCP [M]:** `top(5)` igual ao `radar-py rank --top 5` numa cópia da `teste3.db` com o perfil pessoal; escritas recusadas; 24 testes. Não foi testado numa sessão real do Claude Code nem do Claude Desktop, só pelo handshake por stdio.
- **Falta (Miguel):** ligar o GitHub Pages; criar o `RADAR_DB_KEY`; push; registar o MCP (`claude mcp add`, no README) apontado a uma base fresca.

## 15 dez 2026: otimizar o custo e a velocidade do modelo (D74, D75)

- **Linha de base do x5 [M]:** 6 760 tokens de entrada por chamada, dos quais ~5 100 são fixos (as instruções e o esquema JSON); o texto do evento são ~580. Saída ~650; latência p50 1,7 s.
- **Sondas [M]:** a cache implícita do Gemini funciona (37% dos tokens numa 2.ª chamada igual); não há tokens de pensamento; a saída estruturada nativa recusa o esquema completo ("too many states") mas aceita só a estrutura, e o esquema não conta como entrada.
- **x6 (D74):** o esquema pela saída nativa. Num dia mau do Google (49% de 503) e com a quota gasta às 17:30, ficaram 124 de 346: −35% de tokens, mas −5,6 pp na `eligibility` (o `students_ok` passa a `null`). Intercalar, não é a decisão.
- **x6b (D75):** o esquema volta ao prompt, compacto, com as regras ao lado dos campos (−38% de caracteres). Pré-registado; corre quando a quota voltar.
- **Outros:** o extract diário salta os eventos que já passaram ou fecharam (8% dos itens com texto); o Luma passa a tirar só o evento cuja página falha (um 429 a 15 dez parou a fonte toda); o alerta do daily corre mesmo quando o deploy falha; o GitHub Pages foi ligado pelo Miguel (origem: GitHub Actions). O teste 3 tem 74 de 100 eventos.
- **Contexto para o LinkedIn:** `C:\Users\mapga\Desktop\linkedin\CONTEXTO_HACKATHON_RADAR.md` (10 ângulos com números [M]); atualizar quando o modelo estiver fechado.

## 16 dez 2026: o melhor modelo possível, no grátis, e o teste 3 marcado (D76, D77, D70)

- **"Quero o melhor modelo possível" (Miguel):** pré-registei a comparação (D76) e corri os modelos maiores da chave. Nenhum tem quota grátis que chegue **[M]**: o 3.1 Pro tem zero, e o 3.5 Flash e o 3.8 Flash acabam ao fim de ~20 pedidos (o 3.8 pensa e passava dos 60 s). Pelos preços oficiais, o 3.8 Flash custaria ~$0,015–0,03 por evento em 2027 [C]. **O Miguel escolheu ficar no grátis:** o modelo é o 3.5 Flash-Lite.
- **O x6 e o x6b no Flash-Lite:** o x6 poupa 35% dos tokens mas perde 5,6 pp na `eligibility` (124 itens); o x6b poupa ~40% à 1.ª tentativa, mas precisa muitas vezes de uma reparação. Combinar o x5 com o x6 daria no máximo +1 item. Com a quota grátis, os tokens não custam e a quota é curta (~400 tentativas por dia, contando os 503, que à tarde foram 72%), por isso a quota vai primeiro para o teste 3 (D77). Depois de um 503, o extract passa a esperar 15–45 s e a abrandar.
- **Teste 3 (D70):** com os ingests de 13, 15 e 16 dez, **136 eventos** (Luma 70, Unstop 66). Dois juízes: κ 0,87–0,97 nos 4 campos, 0 citações inválidas; o Miguel decidiu os 19 desacordos em 7 perguntas. O gold tem 482 itens. O candidato (x5 + pp9) está confirmado igual ao do pré-registo.
- **Falta:** `extract --ids ../dados/gold/teste3.txt` na `out/teste3.db` quando a quota voltar (17 dez, ~08:00), repetido até 0 chamadas, e depois **uma vez** `finalize --db ../out/teste3.db --split test3 --write --count-validated`.

## 17 dez 2026: a medição única do teste 3 (falha)

- Extração x5 nos 136 itens: 135 ok; um item deu sempre 503. Medição pré-registada (D70) corrida uma vez: `is_hackathon` 92%, `eligibility` **85%** (Wilson 78%), citações 98%, p95 6,3 s, cobertura 99% **[M]**. Falha a D30 outra vez, pela mesma margem do teste 2 (84%). Nada adotado; o teste 3 está gasto.
- **Lição:** dois testes pré-registados dão o mesmo número (84–85%) e a afinação dá 92–94%. O que se afina em poucas centenas de itens não passa todo para eventos novos. Antes de outra tentativa, a pergunta é se a regra (90% com os 4 subcampos certos) é a certa para o uso, ou se a `eligibility` tem de se medir campo a campo.
