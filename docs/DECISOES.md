# Decisões técnicas

Cada decisão tem o contexto, a escolha e o custo. Quando uma mudar, não se apaga: marca-se como substituída e acrescenta-se a nova.

## D1. Go no ingest, Python no resto, SQLite no meio (8 dez 2026)

- **Contexto:** o ingest é rede, concorrência e parsing. Já a extração com LLM, os evals e o ML vivem no ecossistema Python.
- **Escolha:**
  - o Go escreve `raw_snapshots`, `hackathons` e `runs`, e é dono das migrações;
  - o Python escreve `extractions`, `predictions` e `decisions`;
  - nenhum dos lados escreve nas tabelas do outro.
- **Custo:** duas toolchains e dois CI. Com o contrato numa base de dados, cada lado testa-se sozinho.

## D2. `modernc.org/sqlite`, sem cgo (8 dez 2026)

- **Contexto:** não há gcc no ambiente de desenvolvimento, e o cgo complica o cross-compile e o CI.
- **Escolha:** o driver em Go puro, `modernc.org/sqlite`.
- **Custo:** é mais lento que o `mattn/go-sqlite3`, mas para milhares de linhas por dia não se nota.

## D3. Sem WAL (8 dez 2026)

- **Contexto:** a pasta do projeto vive num disco do Windows montado no WSL. Aí a memória partilhada do WAL não é fiável.
- **Escolha:**
  - journal por omissão;
  - `busy_timeout(5000)`;
  - `SetMaxOpenConns(1)`, ou seja, um só escritor.
- **Custo:** quem lê espera por quem escreve. Os runs são sequenciais por fonte, por isso não pesa.

## D4. `go.mod` na raiz e `migrations/` partilhada (8 dez 2026)

- **Contexto:** o `//go:embed` não aceita caminhos com `..`, e o SQL das migrações é o contrato entre o Go e o Python.
- **Escolha:**
  - o módulo Go fica na raiz;
  - `migrations/` também fica na raiz, com um `embed.go`;
  - o código Go vive em `go/`.
- **Custo:** a raiz tem ficheiros dos dois mundos.

## D5. Migrações feitas à mão (8 dez 2026)

- **Contexto:** chega uma tabela `schema_migrations` e ficheiros `NNNN_nome.sql`.
- **Escolha:**
  - cerca de 60 linhas em `go/internal/store`;
  - cada migração corre na sua transação;
  - é idempotente e está testado, incluindo o rollback de uma migração partida.
- **Custo:** não há "down migrations". Para corrigir, escreve-se uma migração nova.

## D6. Ambiente (8 dez 2026)

- **Escolha:**
  - Go 1.26 e golangci-lint 2.12 no WSL;
  - Python com `uv` (no Windows ou no WSL);
  - o CI corre em Ubuntu.
- **Custo:** os comandos Go no Windows passam por `wsl.exe`.

## D7. Python com layout plano e `uv_build` (8 dez 2026)

- **Escolha:**
  - `py/radar/` sem `src/` (`module-root = ""`);
  - `ruff` para lint e formatação, `pytest` para os testes;
  - `requires-python >= 3.12`, com o 3.14 fixado no `.python-version`;
  - o `uv.lock` vai para o git.

## D8. LF em todo o repo (8 dez 2026)

- **Escolha:** `.gitattributes` com `* text=auto eol=lf`, exceto os `.bat`.
- **Porquê:** o repo é editado no Windows e corre no WSL e no CI em Linux, e assim não há diffs de fim de linha.

## D9. Nada pessoal no git (8 dez 2026)

- **Escolha:**
  - ficam fora do git: `CLAUDE.local.md`, `perfil.yaml`, `.env*`, `dados/`, `privado/` e as notas de planeamento;
  - o `perfil.example.yaml` é o modelo público;
  - o hook `.githooks/pre-commit` bloqueia esses caminhos e corre o `gitleaks` (`git config core.hooksPath .githooks`);
  - o CI volta a correr o `gitleaks` sobre todo o histórico;
  - o push protection do GitHub fica ligado.

## D10. Termos das fontes antes de publicar (8 dez 2026)

- **Escolha:** os termos de cada fonte ficam resumidos em `TERMOS.md` com um veredito para "ler" e outro para "publicar".
- **Pendente:** o Devpost proíbe a recolha automática. Fica de fora até haver decisão.

## D11. Um só cliente HTTP para todas as fontes (8 dez 2026)

- **Contexto:** as regras das fontes (robots, 1 pedido/s, retry) não podem depender de cada adaptador se lembrar delas.
- **Escolha:**
  - `go/internal/httpx` é a única porta para a rede. Os adaptadores recebem o cliente no `List`.
  - **robots.txt** (RFC 9309):
    - o grupo `hackathon-radar` ganha ao `*`;
    - regras com `*` e `$`; ganha o padrão mais comprido e, em empate, o Allow;
    - 4xx no robots quer dizer sem restrições; 5xx, 429 ou erro de rede quer dizer tudo proibido;
    - o `Crawl-delay` é respeitado.
  - **Ritmo:** cada pedido reserva o próximo intervalo livre do host, por isso o limite vale também com goroutines.
  - **Retry:** só para 429, 5xx e erros de rede, no máximo 2. Espera 2 s e depois 4 s, ou o `Retry-After`. Se o `Retry-After` passar de 60 s, desiste.
  - **Sem cookie jar:** não há sessões.
- **Custo:** um pedido extra por host para ler o robots.txt.

## D12. Dois hashes por item (8 dez 2026)

- **Contexto:** "se nada mudou, não se escreve nem se chama a LLM". Mas uma correção no código de normalização também tem de chegar às linhas que já existem.
- **Escolha:**
  - `content_hash` é o sha256 do registo bruto em JSON canónico (chaves ordenadas). Só ele cria uma linha nova em `raw_snapshots` e, na Fase 3, uma chamada à LLM;
  - `norm_hash` é o hash dos campos normalizados. Se só ele mudar, atualiza-se a linha sem snapshot novo;
  - cada adaptador tira do registo bruto os campos voláteis (contagens decrescentes, posição na lista), para o hash ser estável.
- **Custo:** um item igual ainda leva uma escrita, a do `last_seen_at`. É a forma de saber que continua listado.

## D13. Um run de uma fonte é uma transação (8 dez 2026)

- **Escolha:**
  - os upserts de um run entram ou saem todos juntos;
  - a linha em `runs` grava-se fora da transação: lê-se o último run antes de a abrir e fecha-se o run depois;
  - isto é obrigatório, porque com `SetMaxOpenConns(1)` uma query fora da transação ficaria à espera da ligação que a transação tem.
- **Custo:** um erro da base de dados a meio deita fora o run inteiro. É o que se quer: nunca fica meio run escrito.

## D14. As guardas têm um mínimo absoluto (8 dez 2026)

- **Escolha:** o run falha (`guard_failed`) sem escrever nada em três casos:
  - a fonte devolve 0 itens, salvo se implementar `EmptyOK`;
  - vêm mais de 3× os itens do último run ok **e** mais de 20 itens a mais.
- **Porquê o mínimo:** numa fonte pequena, passar de 2 para 7 eventos é normal e não deve parar o run.

## D15. Filtro por regras nas fontes ruidosas (8 dez 2026)

- **Contexto:** as pesquisas por "hackathon" no Luma, no Meetup ou no Eventbrite dão entre 1 em 13 e 1 em 34 hackathons de verdade.
- **Escolha:** `extract.LooksLikeHackathon` procura termos em PT e EN (hackathon, datathon, game jam, maratona de programação…) no nome, na descrição e nas etiquetas.
- **Depois:** o classificador com LLM da Fase 3 vai ser medido contra este filtro.

## D16. Os adaptadores registam-se sozinhos (8 dez 2026)

- **Escolha:**
  - cada fonte é um pacote que chama `sources.Register` no `init()`;
  - o pacote `sources/all` importa-os a todos.
- **Porquê:** três agentes escreveram adaptadores em paralelo sem tocar em nenhum ficheiro comum.

## D17. Fixtures gravadas com o próprio cliente (8 dez 2026)

- **Escolha:**
  - `radar fetch -o ficheiro URL` grava respostas reais com o mesmo robots, User-Agent e retry do ingest;
  - cada fixture tem no máximo 300 KB e não leva dados pessoais;
  - os testes não usam rede.

## D18. Prémios na moeda da fonte (8 dez 2026)

- **Escolha:**
  - o Go grava `prize_total` e `prize_currency` tal como a fonte os dá;
  - a conversão para uma moeda comum fica para o Python (Fase 2), com uma taxa de câmbio datada.
- **Porquê:** uma conversão sem data faz o content_hash mudar sozinho.

## D19. Os inscritos ficam fora dos hashes (8 dez 2026)

- **Contexto:** o número de inscritos sobe ao longo do dia. Medido a 8 dez, a Zindi GenAI passou de 1 130 para 1 139 entre as 14:02 e as 17:30. Se entrasse nos hashes, quase todos os itens dariam `changed` todos os dias.
- **Escolha:**
  - os contadores vão para `Raw.Volatile`, que chega ao `Normalize` mas não entra no `content_hash`;
  - o `norm_hash` ignora `participants`;
  - o `participants` atualiza-se em todos os runs, sem contar como mudança.
- **Custo:** não fica histórico dos inscritos. Se fizer falta para o ML (Fase 4), passa a haver uma tabela de métricas por run.

## D20. Fontes fora pelos termos ou pelo robots (8 dez 2026)

- **Fora:**
  - Devpost, Eventbrite e DrivenData: os termos proíbem a recolha automática;
  - Meetup: o robots proíbe o URL de pesquisa e os termos proíbem publicar.
- **Pendente:** o Kaggle, que precisa de uma chave pessoal.
- **Custo:** 19 das 28 linhas da pesquisa manual vinham do Devpost. Sem ele, a revocação global cai muito (ver o README).

## D21. Falhas parciais contam nos erros do run (8 dez 2026)

- **Contexto:** o watch, o hackster e a zindi pedem uma página por item. Quando uma falhava, o adaptador escrevia um aviso no log e seguia, e o run ficava com `errors=0`. A medição da Fase 1 apanhou isto: a página da NASA falhava (TLS) e o run dizia 0 erros.
- **Escolha:**
  - o `List` devolve os itens que conseguiu e um `*sources.PartialError{Failed, Err}`;
  - o ingest grava esses itens e soma `Failed` aos erros, com o motivo em `error_message`;
  - o run continua `ok`. Se nada vier, é `error`.
- **Porquê:** um run com 5 de 6 páginas é útil e não deve deitar fora as 5. Mas o número de erros tem de ser verdadeiro, porque é o que o alerta da Fase 2 vai ler.
- **Pormenor:** as falhas da listagem não contam para a regra "todos os itens falharam a normalização". 1 item visto com 1 falha na listagem não é um run falhado.

## D22. As tabelas do Python vêm do Go, e o guarda está na ligação (8 dez 2026)

- **Contexto:** a regra "cada lado só escreve nas suas tabelas" (D1) dependia de disciplina.
- **Escolha:**
  - a migração `0003` cria `predictions` e `decisions`, com chaves estrangeiras para `hackathons`. A `extractions` só entra na Fase 3, quando houver esquema para ela;
  - o Python abre a base com um *authorizer* do SQLite (`sqlite3.set_authorizer`) que recusa `INSERT`/`UPDATE`/`DELETE` fora das tabelas do Python e qualquer DDL. Um teste confirma que escrever em `hackathons` dá "not authorized";
  - o Python nunca cria o esquema: sem a `0003`, o `connect` falha e manda correr `radar migrate`.
- **Custo:** as chaves estrangeiras obrigam o Go a nunca apagar linhas de `hackathons`. Hoje já é assim (o upsert é `INSERT` + `UPDATE`, sem `REPLACE`).

## D23. Ranking por regras: prémio por inscrito por hora (8 dez 2026)

- **Contexto:** a Fase 2 é "ranking sem LLM". A pesquisa manual ordenava por prémio por inscrito, nº de prémios, peso no CV, horas e prazo.
- **Escolha:** `pontuação = prémio em EUR ÷ inscritos ÷ horas × fator CV × fator prazo`.
  - Com chances iguais, prémio ÷ inscritos é o valor esperado por pessoa (os prémios de equipa dividem-se, e os inscritos contam pessoas).
  - O nº de prémios não muda esse valor esperado; fica como desempate e como `p_any`.
  - Inscritos em falta: a mediana do mesmo (kind, formato), marcada como imputada. Mínimo de 30, porque os inscritos crescem até ao prazo.
  - Horas: a duração do evento (presencial, entre 3 e 48 h), 25 h (remoto) ou 40 h (competição de ML).
  - Fator CV: 1 + 0,25 × (peso − 1). Fator prazo: 0,5 com menos de 2 dias; 0,7 se o prazo cai num dia indisponível do perfil ou até 2 dias depois.
- **Estados:** um item que não apareceu no último run ok da sua fonte fica `closed` ("já não aparece na fonte"). O Devfolio, por exemplo, só lista inscrições abertas: quando um evento sai da lista, sai do ranking. O Python lê `runs` para isto, mas não escreve lá.
- **Custo:** os pesos são escolhas, não medições. A Fase 4 troca as chances iguais por uma previsão das submissões, e a fórmula passa a ser medida contra a baseline.

## D24. Câmbio do BCE num ficheiro datado (8 dez 2026)

- **Contexto:** D18 deixou a conversão de moedas para o Python, "com uma taxa de câmbio datada". 85 dos 255 itens estão em INR.
- **Escolha:** `radar-py fx-update` descarrega as taxas de referência do BCE (1 pedido, robots e User-Agent do projeto) para `py/radar/fx_rates.json`, que vai para o git. O ranking lê sempre o ficheiro, e cada previsão guarda o `fx_date`.
- **Porquê:** o ranking não depende da rede, e um run não muda só porque o câmbio mexeu.

## D25. Regra de texto para rondas regionais (8 dez 2026)

- **Contexto:** sem ela, 7 dos 10 primeiros do ranking eram rondas estaduais do "Craft N Code" (Unstop), com 1 a 14 inscritos cada. A descrição diz que são "exclusively for students studying in colleges across" um estado indiano.
- **Escolha:** um regex ("exclusively for / only for / open only to … students from / studying / enrolled …") sobre a descrição do registo bruto marca o item como não elegível, com `reason_kind=text`. O texto é só lido, nunca copiado.
- **Medido (8 dez):** apanha 13 itens, todos rondas regionais do Craft N Code (13 de 13 certos, vistos um a um). 11 eram remotos; os outros 2 já caíam por serem presenciais longe.
- **Depois:** a extração da elegibilidade com LLM (Fase 3) mede-se contra esta regra.

## D26. Duplicados: só a regra simples (8 dez 2026)

- **Escolha:** dois itens são o mesmo se têm o mesmo URL (sem esquema, `www.`, query e barra final), ou o mesmo dia de início em Lisboa e um nome igual ou que começa pelo outro (≥ 8 caracteres). Fica o da fonte primária (os agregadores no fim).
- **Medido (8 dez):** 4 pares, os 4 certos: Nova AI Night (luma × hackathonmaxxing), AI Hacking Lisbon (2× no hackathonmaxxing), Makeathon 9.0 e Techacks 5.0 (MLH × Devfolio).
- **Depois:** a Fase 4 faz a deduplicação com embeddings, com precisão e revocação em pares marcados à mão.

## D27. A Sheet: separador próprio, chave pelo link, U e V intocáveis (8 dez 2026)

- **Contexto:** durante 2 semanas a tarefa semanal continua a escrever no separador "Hackathons". Se o código escrevesse lá, cada um apagaria o trabalho do outro e não se podia comparar.
- **Escolha:**
  - o código escreve no separador **"Radar"** (`--tab` muda-o). Quando a tarefa for desligada, passa a ser o separador principal;
  - a chave de cada linha é o link (coluna S). As linhas existentes atualizam-se no sítio, as novas entram no fim e um `sortRange` pela coluna A arruma tudo. Como o sort move linhas inteiras, U e V viajam com a linha;
  - o código **nunca escreve em U e V** (só o cabeçalho e a lista de validação da U). Um teste confirma que nenhum intervalo escrito começa em U ou V;
  - nunca se apagam linhas: o que deixa de aparecer fica com "—" e "Já não listado (d mmm)";
  - só entram linhas novas para itens abertos, fechados há pouco, indisponíveis ou excluídos pelo perfil. Os ~150 presenciais longe, do secundário ou regionais não entram;
  - "NOVO (d mmm)." vive na própria Sheet e cai ao fim de 7 dias. No Actions a base é nova em cada run, e o `first_seen_at` marcaria tudo como novo;
  - a coluna J usa `INDEX(F:F,ROW())`, que não tem o número da linha e por isso sobrevive ao sort;
  - texto das fontes que comece por `=`, `+`, `-` ou `@` leva um `'` à frente (formula injection).
- **Custo:** se uma fonte mudar o URL de um evento, a linha antiga fica "Já não listado" e a decisão do Miguel não passa para a nova.

## D28. A página pública: allowlist de fontes e perfil genérico (8 dez 2026)

- **Escolha:**
  - só entram as fontes de `PUBLISHABLE` em `py/radar/publish/site.py`: Devfolio, Unstop, Luma, Técnico, Hackster, Hack Club e hackathonmaxxing (publicar = permitido ou cinzento a favor, em TERMOS.md). É uma allowlist: uma fonte nova fica de fora até alguém ler os termos e a acrescentar;
  - MLH, Zindi, Topcoder e as páginas vigiadas ficam de fora (cinzento contra ou por ler). Medido a 8 dez: 10 eventos abertos ficaram de fora por isso;
  - só factos (nome, datas, formato e local, prémio, prazo, link) e o crédito pedido pelo Hack Club e pelo hackathonmaxxing em cada linha e no rodapé;
  - o ranking da página usa o `perfil.example.yaml`: sem datas indisponíveis, sem exclusões pessoais, sem pesos de CV;
  - HTML estático, sem JavaScript, com o texto das fontes escapado.

## D29. Segredos e Actions na Fase 2 (8 dez 2026)

- **Escolha:**
  - a conta de serviço da Google entra por `GOOGLE_SERVICE_ACCOUNT_JSON` (conteúdo, nos GitHub Secrets) ou `GOOGLE_APPLICATION_CREDENTIALS` (caminho fora do repo). O id da Sheet vem de `RADAR_SHEET_ID`. Nenhum dos dois está no repo;
  - o perfil pessoal vai para o secret `PERFIL_YAML`, escrito num ficheiro temporário só durante o passo da Sheet;
  - o `daily.yml` só corre à mão: ingest → Sheet (só com os segredos) → página → GitHub Pages. O cron e a base persistente são da Fase 5.
- **Custo:** no Actions a base é nova em cada run. O histórico de `decisions` só fica completo localmente até a Fase 5 guardar a base.

## D30. Regra de adoção do modelo, escrita antes do bake-off (8 dez 2026)

- **Contexto:** o plano manda escolher o modelo por eval e não por opinião. Para isso valer, a regra tem de existir antes dos resultados. Este texto e o código (`py/radar/evals/bakeoff.py`, `ADOPTION`) entram no git num commit próprio, antes de qualquer chamada a um modelo.
- **Regra:** um modelo passa se, no gold set:
  - há pelo menos **100 itens revistos por um humano** (sem isso, o bake-off é provisório e nada é adotado);
  - nos **campos críticos** (`is_hackathon` e `eligibility`), a exatidão é ≥ 90% **e** o limite inferior do IC de Wilson a 95% é ≥ 80%;
  - ≥ 95% das citações que dá existem mesmo no texto (verificado por código);
  - ≤ 5% de respostas inválidas no esquema (depois de 1 reparação);
  - p95 da latência ≤ 15 s;
  - responde a ≥ 95% dos itens do gold sem esgotar a quota.
- **Escolha:** adota-se o primeiro que passa por esta ordem: Gemini Flash-Lite, GitHub Models, Groq 70B, Ollama local. O segundo que passa é o failover. Se nenhum passar, não se adota nada e o ranking continua só com as regras da Fase 2.
- **Choque com o plano:** o plano dá como campos críticos "datas, prémio, formato, elegibilidade". As datas, o prémio e o formato não são extraídos pela LLM: vêm dos campos estruturados do ingest ("a LLM extrai, o código calcula"). Os campos críticos ficam os dois que tiram um item do ranking: `is_hackathon` e `eligibility`.
- **Como se conta "certo":** `eligibility` só está certo se `students_ok`, `open_to_portugal`, `partners_only` e `min_age` baterem todos. `hours` aceita ±50% (mínimo ±2 h). O resumo `how_it_works` não se compara à letra: só se ambos dizem, ou não dizem, algo.

## D31. A extração: o que a LLM lê, o que devolve e como se prova (8 dez 2026)

- **O que lê:** o texto livre do registo bruto (`details`, `description`, `desc`, `summary`, `text`), limpo de HTML de forma determinística (`py/radar/enrich/source_text.py`), até 12 000 caracteres.
  - Medido a 8 dez: **173 dos 255 itens têm texto** (Unstop 145, Devfolio 21, Luma 3, hackathonmaxxing 3, Técnico 1).
  - O MLH, o Hack Club, o Hackster e a Zindi não guardam descrição: a LLM não tem nada para ler neles.
  - Ler as páginas de detalhe pede mudanças nos adaptadores Go (`go/internal/sources/`). Isso fica para decidir com o Miguel.
- **O que devolve:** o esquema Pydantic `Extraction` (`py/radar/enrich/schema.py`), com 8 campos: `is_hackathon`, `eligibility`, `team`, `platform`, `trains_models`, `travel`, `how_it_works` e `hours`.
  - Cada campo com valor exige uma `quote`.
  - Datas, prémio e formato não são extraídos: vêm do ingest ("a LLM extrai, o código calcula").
- **Como se prova:**
  - o código verifica que cada citação existe à letra no texto (com espaços, maiúsculas e aspas normalizados);
  - um campo com uma citação que não existe é apagado antes de gravar: sem prova, não há valor;
  - a extração guarda quantas citações a LLM deu e quantas existiam.
- **Versão do prompt:** `PROMPT_VERSION = "x1"`. Mudar o prompt ou o esquema obriga a mudar a versão, e isso faz a LLM correr outra vez para todos os itens.

## D32. Gold set: pré-preenchido pelo Claude, revisto pelo Miguel (8 dez 2026)

- **Amostra:** 150 itens estratificados por fonte, com semente fixa (`py/radar/evals/gold.py`).
  - As fontes pequenas entram todas: Devfolio 21, hackathonmaxxing 3, Luma 3 e Técnico 1.
  - Os outros 122 vêm do Unstop, sorteados.
- **Pré-preenchimento:** como diz o plano, o Claude (Claude Code) pré-preencheu cada campo com uma citação.
  - Foram 6 agentes em paralelo, com 25 itens cada e o mesmo guia de marcação. Cada um validou o seu lote com `radar.evals.prefill_check`.
  - Medido: **150 de 150 itens válidos no esquema e com todas as citações encontradas no texto**.
  - Ficaram 51 itens com dúvidas anotadas. As mais comuns: "across India" restringe a participação ou só a descreve? E horas estimadas sem uma duração clara.
- **Revisão:** `radar-py review` abre uma página local (127.0.0.1) com o texto, os campos e as dúvidas.
  - A página só grava se o esquema e as citações validarem.
  - Só os itens com `reviewed=True` contam como gold humano.
  - A 8 dez, **0 de 150 estão revistos**.
- **Onde vive:** `dados/gold/` (privado). O gold tem citações das páginas das fontes, e algumas (Zindi, MLH, Técnico) não permitem reproduzir o texto.
- **Distribuição do pré-preenchimento (8 dez):**
  - 136 hackathons e 14 não (10 concursos, 2 meetups, 1 workshop e 1 outro);
  - `open_to_portugal`: 42 falsos, 13 verdadeiros, 95 sem informação;
  - `trains_models`: 4 verdadeiros, 33 falsos, 113 sem informação.

## D33. Cliente LLM, cache por hash e failover (8 dez 2026)

- **Cliente:** o SDK `openai`, usado só como cliente compatível (`py/radar/enrich/llm.py`).
  - Cada um dos quatro fornecedores do plano é uma linha de configuração.
  - O modelo muda com `RADAR_LLM_<NOME>_MODEL`.
  - Pede-se JSON (`response_format`), com temperatura 0.
- **Retries:** as regras do ingest em Go.
  - Só para 429, 5xx e erros de rede, com no máximo 2 tentativas e o `Retry-After` respeitado.
  - Um `Retry-After` acima de 60 s quer dizer que a quota do dia acabou. O fornecedor sai do run e o item passa ao seguinte da cadeia (failover).
  - Uma resposta que não valida tem 1 reparação (devolve-se o erro ao modelo). Se falhar outra vez, fica `invalid`.
- **Idempotência:**
  - a LLM só é chamada se não houver uma extração `ok` ou `invalid` para o `content_hash` atual e a versão do prompt, feita por qualquer fornecedor da cadeia;
  - as extrações com `error` voltam a ser tentadas;
  - testado: o 2.º run seguido faz 0 chamadas, e um item com o bruto mudado faz 1.
- **No ranking:** só entram as extrações do modelo **adotado** (`py/radar/enrich/adopted.json`, versionado). Nesse caso:
  - `is_hackathon=false`, `open_to_portugal=false`, `partners_only=true` ou `students_ok=false` tiram o item do ranking (`reason_kind=llm`);
  - as horas citadas substituem a regra;
  - `trains_models` dá a nota "Bom para…";
  - o resumo vai para a coluna Q da Sheet.
- **Sem modelo adotado, o ranking fica igual ao da Fase 2.**

## D34. O classificador "é um hackathon?" é um campo, não um modelo à parte (8 dez 2026)

- **Escolha:** é o campo `is_hackathon` da mesma extração (uma chamada por item, não duas), com o tipo do evento (`hackathon`, `competition`, `meetup`, `workshop`…).
- **Fontes:** o plano fala do Luma, do Meetup, do Eventbrite e do Unstop.
  - O Meetup e o Eventbrite estão fora pelos termos (D20).
  - Ficam o Luma e o Unstop, e também o hackathonmaxxing, que junta eventos do Meetup.
- **Limite:** o classificador só vê o que passou o filtro por regras do Go.
  - Os itens que o filtro deita fora não são gravados, por isso a **revocação do filtro não se pode medir**.
  - Para a medir era preciso guardar os rejeitados. Isso é uma mudança em `go/internal/sources/` e fica por decidir com o Miguel.
- **Baseline provisória** (contra o pré-preenchimento, ainda sem revisão):
  - dos 150 itens que passaram o filtro, 136 são hackathons (91%), ou seja, 14 falsos positivos (9%);
  - a regra de texto das rondas regionais (D25) tem precisão de 100% e revocação de **24%** nos itens restritos a um sítio que exclui Portugal.

## D35. Labels, destilação e curva de aprendizagem (8 dez 2026)

- **Contexto:** o Miguel falou em 500 labels com um modelo grande e 5 000 com um pequeno. O plano tem outra coisa:
  - na Fase 3, o gold humano de 150;
  - na Fase 4, a destilação: os labels do modelo adotado em ~3 000 itens, para treinar uma regressão logística ou um MLP sobre embeddings.
- **Escolha:** segue-se o plano. A curva de aprendizagem mede-se na Fase 4, com este protocolo escrito agora, antes de haver dados:
  - pontos da curva: 100, 250, 500, 1 000… labels, até ao total disponível;
  - em cada ponto, F1 macro em `is_hackathon` e em `open_to_portugal`, num teste fixo com 5 sementes. O teste é o gold humano, que nunca entra no treino;
  - para quando dobrar os labels der menos de 1 ponto percentual de F1 em dois pontos seguidos, ou quando acabarem os itens.
- **Medido (8 dez):** há **173 itens com texto**. Sem o Devpost, os 3 000 do plano não existem. A curva vai parar cedo, e isso também é um resultado.

## D36. Fornecedores: o que falta para o bake-off (8 dez 2026)

- **Estado:** ainda não correu nenhum modelo. Faltam:
  - a chave do Gemini (`GEMINI_API_KEY`) e a do Groq (`GROQ_API_KEY`), que o Miguel tem de criar;
  - um token do GitHub com "Models: read" (`GITHUB_MODELS_TOKEN`). Usar o token do `gh` local foi recusado pelas permissões da sessão, e não se contorna;
  - o Ollama, que não está instalado. Descarregar um modelo de 3–4B (~2 GB) pede autorização.
- **Custo de um modelo pago** (estimativa, não medido; preços da API a 3 nov 2026):
  - uma passagem completa pelos 173 itens tem 1,78 M caracteres de entrada (medido);
  - a 4 caracteres por token, dá ~0,45 M tokens de entrada e ~0,04 M de saída;
  - com o Claude Haiku 5.5 ($0,10/$0,50 por milhão), ~$0,07 por passagem;
  - com o Claude Opus 5.5 ($4/$20 por milhão), ~$2,7 por passagem, mais os tokens de pensamento, que não se estimam;
  - não se gasta nada sem o Miguel aprovar, e o plano manda tentar primeiro as quotas grátis.

## D37. Primeiro run ao vivo: Gemini 3.5 Flash-Lite e o Ollama (8 dez 2026)

- **Ids dos modelos:** o `gemini-2.5-flash-lite` do plano já dá 404 (retirado). O Flash-Lite atual desta chave é o `gemini-3.5-flash-lite`, e fica fixo no código. Não se usa o alias `gemini-flash-lite-latest`, que muda de modelo sem aviso e estraga a reprodutibilidade.
- **Ritmo:** cada fornecedor tem um limite de pedidos por minuto abaixo do free tier (Gemini 10, GitHub 10, Groq 20; `RADAR_LLM_<NOME>_RPM` muda-o). O 429 do Gemini traz a espera no corpo (`retryDelay`) e não no cabeçalho; o cliente lê os dois.
- **Ollama:** corre o `qwen2.5:3b` com `num_ctx 8192` (`py/ollama/Modelfile.radar`), porque o contexto por omissão cortava os prompts (~3–5 mil tokens) em silêncio. Tem timeout de 600 s, porque um modelo de 3B em CPU passa dos 60 s por item.
- **Medido com o prompt x1, nos 150 itens, contra o pré-preenchimento (provisório):**

| Medida | Regras (Fases 1–2) | Gemini 3.5 Flash-Lite |
|---|---|---|
| `is_hackathon` | 91% | 82% |
| `eligibility` (os 4 subcampos certos) | 27% | 31% |
| `eligibility.open_to_portugal` | 70% | 83% |
| `eligibility.students_ok` | 29% | 97% |
| `team` | 57% | 98% |
| `hours` (±50%) | 41% | 76% |
| `how_it_works` (diz ou não diz) | 1% | 81% |
| Citações que existem no texto | — | 91% (616 de 678) |
| Restrito, exclui PT: precisão / revocação | 100% / 24% | 74% / 100% |
| p95 / 429 / inválidas | — | 13,4 s / 0 / 0% |

- **2.º run seguido:** 0 chamadas, os 150 já feitos (ao vivo).
- **Ollama, 1 item:** 87 s, 6 de 8 citações válidas. Com p95 muito acima de 15 s, falha a regra D30 seja qual for a exatidão. Os 150 itens dariam ~3h45 com o CPU a 100%, por isso mede-se a exatidão só no dev (os 50 da D38).

## D38. Divisão dev/teste do gold e prompt x2 (8 dez 2026)

- **Contexto:** a análise do x1 mostrou erros de convenção, não de compreensão:
  - `partners_only`: o Gemini dá `false` em 89 itens em que o pré-preenchimento tem `null`. Só isto deita abaixo a `eligibility` exata, com `students_ok` a 97% e `open_to_portugal` a 83%;
  - `is_hackathon`: em 20 itens o Gemini não decide (`null`); os erros a sério são 7;
  - `platform`: o Gemini põe a plataforma onde te inscreves (Devfolio, Unstop, Hack2Skill) em vez da tecnologia obrigatória.
- **O risco:** mudar o prompt depois de ver os 150 e voltar a medir nos mesmos 150 é afinar no teste. O número sairia otimista.
- **Escolha (escrita e posta no git antes do run do x2):**
  - **dev** = os 50 da amostra estratificada (`gold.split`, semente fixa). Só aqui se afina o prompt;
  - **teste** = os outros 100. Só o teste decide a adoção (D30). Cumpre o mínimo de 100 itens revistos quando o Miguel os rever;
  - **prompt x2** (`PROMPT_VERSION = "x2"`): `is_hackathon` passa a obrigatório; `partners_only` é `true` ou `null`, nunca `false`; a plataforma de inscrição não conta como `platform`; as citações têm de ser uma só frase, sem corrigir o texto;
  - a convenção nova de `partners_only` segue o guia de marcação do gold, escrito antes de haver resultados;
  - as extrações guardam em `error` os campos cuja citação não existia, para se ver onde falham.
- **O que fica:** os números do x1 nos 150 (D37) não se apagam. Ficam como o primeiro resultado, tal como saiu.

## D39. O verificador de citações ignora o Markdown; a resposta bruta fica guardada (8 dez 2026)

- **Contexto:** no x2, o dev deu só 87% de citações válidas, e `is_hackathon` perdia itens por isso. Vi as citações rejeitadas uma a uma: as que inspecionei existiam no texto, mas com formatação Markdown. O texto tinha `**MINEFESTO 2027** is a 36-hour, student-led hackathon` e o modelo citava sem os asteriscos. Não eram alucinações; era um defeito do verificador.
- **Escolha:**
  - `norm` tira os marcadores de Markdown (`*`, `_`, `` ` ``, `#`) da citação e do texto antes de comparar. Continua a exigir as mesmas palavras, pela mesma ordem;
  - a migração 0005 acrescenta a coluna `raw` a `extractions`, com a resposta do modelo tal como veio;
  - `radar-py reverify` volta a verificar as citações a partir de `raw`, sem chamar o modelo. Uma correção futura no verificador não gasta quota.
- **O que isto não muda:** a regra de adoção (D30) e os limiares ficam iguais. Os números do x1 (D37) foram medidos com o verificador antigo e ficam como estão. As 50 extrações x2 do dev, feitas antes da coluna `raw`, foram apagadas e refeitas.

## D40. Resultado do bake-off a 9 dez: nenhum modelo adotado, ainda (9 dez 2026)

- **Gemini 3.5 Flash-Lite, prompt x2, no teste (86 de 100), contra o pré-preenchimento:**
  - `is_hackathon` 94% [87–97];
  - `eligibility` 81% [72–88];
  - citações válidas 98%, p95 de 3,9 s, 0 respostas 429, 0 inválidas.
- **Pela regra D30, não passa:**
  - 0 itens revistos por um humano (o mínimo é 100);
  - cobertura de 86% (o mínimo é 95%): a quota do dia acabou;
  - `eligibility` a 81%, abaixo dos 90%.
- **O que falta para decidir:**
  - a revisão humana: 72 itens marcados com desacordos vão primeiro na página. Uma boa parte dos desacordos de `eligibility` é a ambiguidade "across India": só um humano pode dizer se o texto restringe a participação ou se só a descreve;
  - os 14 itens do teste que ficaram de fora, quando a quota renovar.
- **Ollama (`qwen2.5:3b`, CPU), prompt x1, 50 do dev:** `is_hackathon` 60%, citações válidas 71%, 16% inválidas, p95 de 73 s. Falha a regra em todos os critérios técnicos. Fica como a referência "sem depender de ninguém", como diz o plano, e não como failover.
- **Quota grátis do Gemini (medido):** acabou ao fim de ~490 pedidos num dia (411 contados nas linhas guardadas e o resto nas extrações refeitas e nos testes de modelo). O 429 trazia `retryDelay` de 27 999 s; o cliente parou limpo. Com ~100 itens novos ou mudados por semana (estimativa do plano), a quota chega e sobra; o que a gastou foi o bake-off.
- **Sem failover a funcionar ao vivo:** o único fornecedor grátis com chave é o Gemini. O Groq e o GitHub Models continuam sem chave (D36).

## D41. LLM-juiz em vez da revisão humana, a pedido do Miguel (9 dez 2026)

- **Contexto:** o Miguel prefere não rever o gold à mão e pediu um LLM-juiz (Claude Sonnet). O plano dizia "uma LLM-juiz sozinha não é ground truth", e a regra D30 pede 100 itens revistos por um humano.
- **Como se fez:**
  - só os desacordos: 109 campos em 72 itens em que o Gemini x2 e o pré-preenchimento diferem. Os campos em que concordam ficam como estão;
  - às cegas: as duas respostas aparecem como "A" e "B", por ordem sorteada (o Gemini foi A em 32 de 72). O mapeamento fica em `dados/gold/juiz/mapping.json`, que o juiz não vê;
  - o juiz pode escolher A, B, "ambos" ou "nenhum". Com "nenhum", dá o valor e a citação, e o código verifica a citação (`radar.evals.judge_check`);
  - os itens adjudicados ficam com `adjudicated_by="llm-judge:claude-sonnet"`. O campo `reviewed` continua a querer dizer "revisto por um humano";
  - 3 juízes em paralelo, 24 itens cada; 72 de 72 itens válidos.
- **Resultado (medido):** o juiz deu razão ao pré-preenchimento em 88 campos, ao Gemini em 15, "ambos" em 2 e "nenhum" em 4. Não houve enviesamento de posição forte (A 60 vezes, B 49).
- **Cuidado:** o pré-preenchimento foi feito pelo Claude Opus, e o juiz é o Claude Sonnet. Os modelos tendem a preferir respostas da própria família, mesmo às cegas, pelo estilo. Os 88 a 15 podem ser em parte isso, e não só o pré-preenchimento estar certo. Os campos em que os dois erraram da mesma maneira também não são apanhados (só se julgam os desacordos).
- **Gemini x2 contra o gold adjudicado, no teste (88 itens):** `is_hackathon` 95% [89–98], `eligibility` 84% [75–90], `hours` 85%, citações 98%.
- **O que falta decidir (Miguel):** se o LLM-juiz conta como "revisão" para a regra D30. Se contar, a regra passa a dizer "gold adjudicado por LLM-juiz", e os números públicos têm de o dizer. Mesmo assim, o Gemini ainda não passa: a `eligibility` está a 84% (o mínimo é 90%) e a cobertura a 88% (o mínimo é 95%). Uma forma barata de medir o juiz: o Miguel revê 20 decisões sorteadas (~20 min) e mede-se quantas vezes concorda com o juiz.

## D42. Prompt x3: prémios por lugar, patrocinadores, formato e local (9 dez 2026)

- **Contexto:** o Miguel pediu mais campos: os prémios do 1.º, 2.º e 3.º lugar, os patrocinadores, e se é remoto e onde. Os dados estruturados do ingest só dão o prémio total, o formato e o local nalgumas fontes, e não dão os patrocinadores.
- **Escolha (escrita e posta no git antes de correr o x3):**
  - `prizes.items`: um prémio por item (lugar como o texto diz, valor numérico, moeda ISO 4217, dinheiro ou não), cada um com a sua citação. **O total soma-o o código** (`cash_total`), não a LLM;
  - `sponsors.names`: os patrocinadores e parceiros, com uma citação; o código apaga os nomes que não aparecem no texto;
  - `format`: `remote`, `in_person` ou `hybrid`, e o local, com citação;
  - `PROMPT_VERSION = "x3"`. O x3 corre outra vez todos os campos, com as mesmas regras do x2 para os antigos.
- **Como se conta "certo" nos campos novos** (não muda a regra D30 nem os campos críticos):
  - `format`: o mesmo valor;
  - `prizes`: o mesmo conjunto de prémios em dinheiro (moeda e valor arredondado à unidade); os dois vazios conta como certo;
  - `prizes.total`: as mesmas moedas e a soma a ±1%;
  - `sponsors`: Jaccard dos nomes normalizados ≥ 0,8; os dois vazios conta como certo.
- **Referência:** os campos novos do gold são pré-preenchidos por agentes Claude Sonnet, com o mesmo verificador de citações. O dev e o teste são os da D38.
- **Comparação sem gold:** onde o ingest tem `format` ou `prize_total`, mede-se também a concordância entre a LLM e os dados estruturados.

## D43. Ollama com o JSON forçado: acaba com as inválidas, não com os erros (9 dez 2026)

- **Pergunta (T2):** o mau resultado do Qwen 3B local vinha do formato ou do tamanho do modelo?
- **Experiência:** o prompt x2 com a saída restrita ao esquema JSON (`response_format` `json_schema`, que o Ollama transforma numa gramática). Foram 20 itens do dev (amostra estratificada), comparados com o x1 nos mesmos 20.
- **Medido:**

| | x1 | x2 + JSON forçado |
|---|---|---|
| Respostas inválidas | 4 de 20 | 0 de 20 |
| Citações que existem no texto | 77% (98/128) | 78% (121/156) |
| `is_hackathon` | 69% (n=16) | 70% (n=20) |
| `eligibility` | 50% | 50% |
| `team` | 56% | 45% |
| Tempo médio / máximo por item | 62 s / 127 s | 91 s / 169 s |

- **Conclusão:** a gramática resolve o formato (0 inválidas), mas não a qualidade: os erros que ficam são de capacidade de um modelo de 3B. Também fica 50% mais lento, porque decodificar com a gramática no CPU custa e o esquema obriga a escrever todas as chaves. O `json_schema` fica ligado no Ollama (0 inválidas vale mais do que a velocidade numa referência offline), e o Qwen 3B continua fora da adoção.
- **Para o futuro:** para melhorar localmente, o próximo passo é um modelo maior com GPU, ou o LoRA (T6). O formato já não é o problema.

## D44. Camada determinística depois da LLM (pp1), escolhida no dev (9 dez 2026)

- **Pergunta:** quanto da distância à regra D30 se fecha sem mexer no prompt nem chamar a LLM? Só com código sobre a `Extraction` já verificada (citações que existem no texto), as respostas guardadas do x2 e os campos estruturados do ingest. **0 chamadas a modelos.**
- **O que vi no dev (50 itens, x2 contra o gold adjudicado):** dos 14 erros de `eligibility`, 13 eram `open_to_portugal`, e em todos o modelo deu um valor onde o gold tem `null`:
  - 7 `false` apoiados em frases que **descrevem** o público ("brings together innovators from across India", "India's Largest Student-Driven Hackathon", "national-level") ou que dizem quem pode participar **sem nomear um lugar** ("students … at recognised colleges are welcome");
  - 6 `true` apoiados numa **morada** ou numa cidade ("held at IDEA Spaces, Lisbon", "maior evento universitário … em Portugal") ou num público ("everyone interested in design can participate").
  - Os `false` certos têm sempre uma frase de elegibilidade com um lugar ("Open to … across India", "exclusively for students … across Bihar", "welcomes … from across India"); os `true` certos dizem abertura geográfica ("worldwide", "across the globe", "Outside India: Allowed").
- **Escolha: `py/radar/enrich/postprocess.py`, versão `pp1`.** Sete regras com nome, cada uma ligável à parte, aplicadas depois de `drop_unverified`. Nenhuma inventa um valor novo a partir do nada: ou normalizam uma convenção, ou abstêm-se (null), ou limitam um número com os dados do ingest.
  1. `partners_false_to_null`: `partners_only=false` → null (a convenção da D38, que o x1 não seguia);
  2. `timeboxed_hackathon`: `is_hackathon=false` com a citação "N-hour … hackathon" (sem PPT, pitch, quiz, CTF, ideathon, e com `kind` que não seja meetup/workshop/curso/conferência) → `true`;
  3. `open_pt_false_needs_place`: `false` só fica se a citação (ou um cabeçalho "Who can participate?"/"Eligibility" até 60 caracteres antes dela) tiver uma frase de elegibilidade **e** um lugar (país, estado, "national", "across/in/from <Nome>"); senão, null;
  4. `open_pt_true_needs_world`: `true` só fica com abertura geográfica explícita (global, worldwide, international, outside <país>…) ou uma frase de elegibilidade que nomeia Portugal; senão, null;
  5. `team_up_to_has_no_min`: "up to N" sem "1", "solo" ou "individual" na citação → `team.min` null (o texto não diz o mínimo);
  6. `hours_within_event_span`: num evento presencial com datas no ingest, horas ≥ 2 × a duração do evento (e sem "N-hour" explícito na citação) → a duração. "Over two days" = 48 h de calendário num evento de 24 h;
  7. `hours_calendar_cap`: horas > 72 → 48 (uma janela de dias, como "Build Phase, 10–20 March" = 240 h, não é esforço; 48 é o teto da regra das Fases 1–2 para presenciais).
- **Medido no dev (50 itens; `radar-py bakeoff --prompt-version x2 --offline --split dev --postprocess --ablation`):**

| Campo | x2 | x2 + pp1 | x1 | x1 + pp1 |
|---|---|---|---|---|
| `is_hackathon` ⭐ | 96% [87–99] | 98% [90–100] | 74% | 74% |
| `eligibility` ⭐ | 72% [58–83] | 96% [87–99] | 42% | 98% |
| `eligibility.open_to_portugal` | 74% | 100% [93–100] | 78% | 100% |
| `team` | 96% | 100% | 96% | 96% |
| `hours` (±50%) | 86% | 90% | 74% | 78% |
| `open_to_portugal`: decide · certo quando decide | 54% · 52% | 28% · 100% | 50% · 56% | 28% · 100% |
| "restrito, exclui PT": precisão / revocação | 59% / 100% | 100% / 100% | — | — |

  Cada regra sozinha, no x2 (acertos ganhos): `open_pt_false_needs_place` +6 em `eligibility` (7 itens mudados), `open_pt_true_needs_world` +6 (6), `team_up_to_has_no_min` +2 em `team`, `timeboxed_hackathon` +1 em `is_hackathon`, cada regra das horas +1. Nenhuma regra fez perder um acerto no dev. `partners_false_to_null` não muda nada no x2 (o prompt já o pede) e vale +17 em `eligibility` no x1.
- **O que não entrou (medido no dev ou sem base):**
  - `kind` decide o `value` quando este vem a null: 0 itens no dev, em x1 e em x2. Sem medição, fica de fora;
  - `students_ok=true` apoiado em "student-run/-driven" → null: corrigia 1 (GOA) e estragava 1 (Innerve, que o gold dá `true` por outra frase). Saldo 0;
  - `trains_models` null → `false` nos hackathons de construir: 7 dos 8 erros do dev são null contra `false`, mas o gold tem 37 null em 50. Estragava mais do que corrigia;
  - horas a partir das datas do ingest quando a LLM dá null: o gold tem null em vários presenciais com datas (8, 24, 31, 48 e 72 h de duração). Estragava;
  - equipa a partir do `team_min`/`team_max` do Unstop: o gold segue o texto ("Up to 4" → min null) e o ingest diz 2–4. Não ajuda contra o gold;
  - uma 1.ª versão tinha a razão 1,5 nas horas e mexia num "36-hour hackathon" com 22 h nas datas; passou a 2 e a respeitar a duração explícita. Também foi corrigido no dev: "one of our partners" contava como "1", e "national-level" contava como frase de elegibilidade.
- **Verificação fora do gold (23 itens com x2 que não estão no gold, sem gold, vistos um a um):** 7 mudanças, todas plausíveis; uma delas ("2nd, 3rd & 4th year college students … across India", debaixo de "Who can participate?") era uma abstenção errada, e daí veio o cabeçalho na regra 3. Não muda nada no dev.
- **Cuidados:**
  - as regras nasceram dos erros do próprio dev: o número do dev é **otimista por construção**. Só o teste conta;
  - o gold segue as convenções do guia de marcação (D32/D38), e o juiz (D41) é da mesma família do pré-preenchimento. A camada aproxima a LLM dessas convenções: mede concordância com a convenção, não "verdade";
  - a abstenção tem um custo: o `open_to_portugal` passa a decidir em 28% dos itens em vez de 54%. Um `null` não tira o item do ranking (D33), por isso o erro que se evita é tirar um evento elegível por uma descrição ("across India") ou deixar entrar um "aberto" sem prova;
  - li as notas de dúvidas do pré-preenchimento (`dados/gold/prefill/duvidas.md`, lotes 1–3), que falam de alguns itens que podem estar no teste. As regras vêm dos erros do dev listados acima.
- **Plano para o teste (escrito antes de o ver, e corrido uma única vez):** `radar-py bakeoff --db ../out/fase3.db --providers gemini --prompt-version x2 --offline --split test --postprocess --ablation`. Os números entram aqui tal como saírem, com ou sem ganho. Depois disso, a `pp1` não muda; uma regra nova é a `pp2`, afinada no dev.
- **No ranking:** o `adopted.json` ganha a chave `postprocess`. Se um dia o bake-off adotar `gemini+pp1`, o ranking aplica a camada às extrações do adotado. Hoje nada é adotado (D40/D41), e a regra D30 e os limiares não mudam.
- **Resultado no teste (100 itens, corrido uma vez a 9 dez, depois do commit `1171ca4` com este pré-registo; x2 contra o gold adjudicado; 0 chamadas):**

| Campo | regras (Fases 1–2) | x2 | x2 + pp1 | ganho (bootstrap pareado, IC 95%) |
|---|---|---|---|---|
| `is_hackathon` ⭐ | 94% [88–97] | 95% [89–98] | 95% [89–98] | +0 pp |
| `eligibility` ⭐ | 18% [12–27] | 84% [76–90] | **96% [90–98]** | +12 pp [+6, +19] |
| `eligibility.open_to_portugal` | 67% | 86% [78–91] | 97% [92–99] | +11 pp [+5, +18] |
| `eligibility.students_ok` | 21% | 96% | 96% | 0 |
| `team` | 58% | 100% [96–100] | 100% | 0 |
| `hours` (±50%) | 36% | 82% [73–88] | 85% [77–91] | +3 pp [0, +7] |
| `open_to_portugal`: decide · certo quando decide | 8% · 100% | 55% · 75% | 42% · 95% | |
| "restrito, exclui PT": precisão / revocação | 100% / 25% | 74% / 100% | 94% / 100% | |

  - **20 mudanças em 100 itens:** 15 corrigiram um erro, 1 estragou um acerto e 4 trocaram um erro por outro.
  - Por regra: `open_pt_false_needs_place` 9 de 9 certas; `open_pt_true_needs_world` 3 certas e 1 errada; `hours_calendar_cap` 3 certas e 4 erro por erro; as outras 4 regras não mudaram nada no teste.
  - No dev o ganho em `eligibility` foi +24 pp; no teste, +12 pp. A diferença é o otimismo do dev que estava previsto acima.
- **Pela regra D30:** `gemini+pp1` passa os critérios técnicos (`is_hackathon` 95% com Wilson inferior 89%, `eligibility` 96% com Wilson inferior 90%, citações 98%, 0 inválidas, p95 5,1 s, cobertura 100%). Falha só o critério humano: 0 itens revistos por uma pessoa (o mínimo é 100). Por isso **não se adota nada**. Fica para o Miguel decidir se o gold adjudicado conta (D41, T3).
- **O que não resultou no teste:**
  - `open_pt_true_needs_world` estragou o `unstop:1801235`: "Eligibility: Everyone can apply." O gold dá `true`, e a regra pede abertura geográfica. No dev, "everyone … can participate" tinha `null` no gold. Ou o gold não é consistente, ou a diferença está no cabeçalho "Eligibility:". Uma `pp2` teria de ser afinada no dev com mais casos;
  - `hours_calendar_cap`: em 4 janelas de vários dias o gold tem `null` (não estima), e a regra dá 48 h em vez das 240–300 h do modelo. Continua errado contra o gold. Abster-se (null) acima de 72 h acertaria nesses 4, mas falharia o único caso do dev (gold 40 h). Não se muda com base no teste;
  - `is_hackathon` não mexeu: os 5 erros que ficam são 4 competições de PPT ou rondas que o modelo deu como hackathon (só o texto todo decide) e 1 `null` do modelo;
  - `eligibility` ainda tem 4 erros: 2 de `students_ok` (o modelo não decide), 1 `false` com prova e lugar que o gold dá `null`, e o `1801235` acima.

## D45. pp2: os organizadores saem dos patrocinadores; a pp1 aplicada ao x3 (9 dez 2026)

- **Contexto:** a sessão principal mediu o x3 no dev e passou os achados: `sponsors` a 60%, porque em 15 itens o Gemini põe como patrocinador quem **organiza** (núcleos de estudantes, a própria universidade), e o gold exclui-os pela regra da D42; e `eligibility` a 66%, por `open_to_portugal` inferido. Copiei a base de novo (só leitura, pela API de backup do SQLite) para ter o x3 do dev. O x3 do teste ainda está a correr; **não o vi**.
- **A pp1 (D44), sem mudar nada, no x3 do dev:** `eligibility` 66% → 92%, `open_to_portugal` 74% → 100%, `team` 98% → 100%, `hours` 84% → 88%. As duas regras do `open_to_portugal` mudam 13 itens, todos para certo.
- **O que vi nos erros de `sponsors` no dev (x3 + pp1, 20 itens errados):**
  - 9 nomes coincidem com o organizador que o ingest já tem (`hackathons.organizers`): "Kairos Creative", "Revat Crypto Fund", "IIIT Bhubaneswar" (o ingest diz "International Institute of Information Technology (IIIT), Bhubaneswar"), "Dr. Vishwanath Karad MIT World Peace University";
  - 15 aparecem no texto logo depois de "organized by", "hosted by" ou "hackathon by", na mesma frase ("jointly organised by IEEE SSCS VIT Chennai and the AI Club");
  - 5 diferem do gold só na variante: um acrónimo entre parênteses no fim ("Major League Hacking (MLH)") ou o país depois de uma vírgula ("DeepSkyWest, USA").
  - **Um padrão pelo nome não serve:** o gold mantém "ACM Student Chapter", "IEEE FCRIT Student Branch", "Deakin University" e "Metaverse Association" quando são apresentados como parceiros. O que decide é o papel no texto, não o tipo de entidade.
- **Escolha: `pp2` = a `pp1` + 3 regras** (`PP_VERSION = "pp2"`; a `pp1` fica em `RULESETS` e reproduz-se com `--pp-version pp1`):
  1. `sponsors_drop_ingest_organizer`: sai o nome igual a um organizador do ingest, ou com ≥ 2 palavras em comum que cobrem ≥ 60% do mais curto (o nome todo ou a parte antes da 1.ª vírgula). "Google" sozinho não bate com "Google Developer Groups";
  2. `sponsors_drop_text_organizer`: sai o nome que o texto apresenta como quem organiza ("organized/hosted/presented/conducted/run by", "hackathon by", "organizer"), até 70 caracteres antes e na mesma frase, **se** em nenhuma ocorrência houver "sponsor", "partner", "powered by", "supported by" ou "in collaboration/association with" ao lado (na mesma frase). Quem organiza e também é apresentado como parceiro fica (D42);
  3. `sponsors_name_variant`: tira um acrónimo entre parênteses no fim e um país depois de uma vírgula, e tira os duplicados. O nome continua a existir no texto (a citação não deixa de ser verificável).
  - A métrica não muda: continua a ser o Jaccard ≥ 0,8 dos nomes normalizados (D42). A camada muda a previsão, não a regra de "certo".
- **Medido no dev (50 itens; `radar-py bakeoff --prompt-version x3 --offline --split dev --postprocess --ablation`):**

| Campo | x3 | x3 + pp1 | x3 + pp2 |
|---|---|---|---|
| `is_hackathon` ⭐ | 98% [90–100] | 98% | 98% |
| `eligibility` ⭐ | 66% [52–78] | 92% [81–97] | 92% [81–97] |
| `eligibility.open_to_portugal` | 74% | 100% | 100% |
| `team` | 98% | 100% | 100% |
| `hours` (±50%) | 84% | 88% | 88% |
| `format` | 84% | 84% | 84% |
| `prizes` / `prizes.total` | 90% / 90% | 90% / 90% | 90% / 90% |
| `sponsors` | 60% [46–72] | 60% | **98% [90–100]** |

  Cada regra sozinha, em `sponsors`: a do texto +14 (15 itens mudados), a do ingest +6 (9), as variantes +2 (5). Juntas, 30 → 49 de 50, e nenhum acerto perdido. Falta 1: "Microsoft Learn Student Chapter" ("the flagship hackathon of the…", sem "organized by"). No x2 a pp2 dá o mesmo que a pp1 (o x2 não extrai patrocinadores).
- **O que não entrou:**
  - `students_ok=true` só com uma palavra de estudante na citação: no x3 corrigia 3 e estragava 3; no x2, −4. A citação de `eligibility` é partilhada pelos subcampos, e o gold dá `students_ok=true` a "Open worldwide". Fica de fora;
  - tirar núcleos de estudantes pelo nome ("Student Chapter", "IEEE", "GDG", "E-Cell"): estragava os 2 que o gold mantém como parceiros.
- **Afinado no dev:** os testes apanharam um "Sponsored by" da frase seguinte a contar como contexto de patrocinador. As duas janelas passaram a parar no fim da frase. O dev não mudou.
- **Cuidados:** como na D44, as regras nasceram dos erros do dev, e o número do dev é otimista. Ainda não há x3 fora do gold, por isso a verificação à mão fora do gold que se fez na D44 aqui não foi possível.
- **Plano para o teste (escrito antes de o ver, uma única vez, quando o x3 do teste estiver completo):** `radar-py bakeoff --db ../out/fase3.db --providers gemini --prompt-version x3 --offline --split test --postprocess --ablation` (pp2 por omissão; para a pp1 sozinha, `--pp-version pp1`). Os números entram aqui tal como saírem.
- **Resultado no teste (9 dez 2026, 17:29 UTC; corrido uma única vez, com o x3 completo: 173 de 173 itens com texto, o último run deu 0 chamadas).** Comando exatamente o do plano acima. Tal como saiu (100 itens; IC de Wilson a 95%; contra o gold adjudicado pelo LLM-juiz, 0 itens revistos por um humano):

| Campo | regras (Fases 1–2) | x3 | x3 + pp2 |
|---|---|---|---|
| `is_hackathon` ⭐ | 94% [88–97] | 95% [89–98] | 95% [89–98] |
| `eligibility` ⭐ | 18% [12–27] | 80% [71–87] | **92% [85–96]** |
| `eligibility.open_to_portugal` | 67% | 83% | 95% |
| `eligibility.students_ok` | 21% | 95% | 95% |
| `team` | 58% | 100% [96–100] | 100% |
| `platform` | 97% | 94% | 94% |
| `trains_models` | 75% | 68% | 68% |
| `travel` | 97% | 99% | 99% |
| `how_it_works` | 0% | 94% | 94% |
| `hours` (±50%) | 36% | 81% | 83% |
| `format` | 21% | 82% [73–88] | 82% |
| `prizes` / `prizes.total` | 61% / 63% | 99% / 99% | 99% / 99% |
| `sponsors` | 84% [76–90] | 49% [39–59] | **87% [79–92]** |
| citações válidas / inválidas / cobertura | 100% / 0% / 100% | 98% / 0% / 100% | 98% / 0% / 100% |
| p95 / 429 | — | 10,8 s / 0 | 10,8 s / 0 |
| `open_to_portugal`: decide · certo quando decide | 8% · 100% | 56% · 71% | 40% · 95% |
| "restrito, exclui PT" P / R | 100% / 25% | 82% / 100% | 94% / 97% |

  - Ablação no teste (cada regra sozinha, itens mudados → ganho): `sponsors_drop_text_organizer` 35 → +32 em `sponsors`; `sponsors_drop_ingest_organizer` 33 → +26; `sponsors_name_variant` 3 → +0; `open_pt_true_needs_world` 10 → +8 em `eligibility`; `open_pt_false_needs_place` 6 → +4; `hours_calendar_cap` 9 → +2 em `hours`; as outras 4 não mudam nada. A pp2 mudou 72 itens no total.
  - **Leitura:** a pp2 transfere-se, mas menos do que no dev. `sponsors` sobe 38 pp (49% → 87%) contra 38 pp no dev (60% → 98%), e fica 11 pp abaixo do número do dev, a mesma lição da D44. Com a pp2, o x3 fica só 3 pp acima das regras das Fases 1–2 em `sponsors` (84%), dentro do IC: no teste, a LLM sozinha era **pior** que as regras neste campo.
  - Pela D30: `gemini+pp2` passa todos os critérios técnicos (`is_hackathon` 95% e IC inferior 89%; `eligibility` 92% e IC inferior 85%; citações 98%; 0% inválidas; p95 10,8 s; cobertura 100%). Falha só a revisão humana (0 < 100). **Nada adotado.**
  - Nenhuma regra nem limiar foi mudado depois de ver estes números. A saída completa ficou em `out/d45-teste-x3-pp2.txt` (privado).
- **Custo real do x3** (tabela `extractions`, `provider='gemini'`, `prompt_version='x3'`, 173 linhas: 172 `ok` e 1 `invalid`): **1 032 460 tokens de entrada e 130 517 de saída**, ~5 968 e ~754 por item. Neste PC (29 itens, 3 runs): 209 105 de entrada e 27 359 de saída. A chave é a gratuita, por isso o gasto foi **0 €**. Só conta o último pedido de cada item (o upsert substitui a linha), portanto os pedidos repetidos por `503` não estão somados.

## D46. O x3 contra o ingest, a quota e a fila de revisão (9 dez 2026)

- **x3 no dev (50 itens, contra o gold):** `is_hackathon` 98%, `team` 98%, `hours` 84%, `format` 84%, `prizes` 90%, `prizes.total` 90%, `sponsors` 60% (98% com a pp2, D45), `eligibility` 66% (92% com a pp1). Citações válidas 96%, p95 6,3 s.
- **O x3 contra os campos estruturados do ingest** (`radar-py structured-check`, sem gold):
  - formato igual em 88 de 113 (78%, IC 69–85%). As diferenças são quase todas a fronteira híbrido/presencial (rondas online e final presencial), nos dois sentidos;
  - prémio total igual em 20 de 26 (77%, IC 58–89%). **Discordar do ingest não quer dizer que a LLM erre.** No Unstop 1809486 o ingest soma ₹510 000, mas ₹500 000 são "in kind"; a LLM separa o dinheiro (₹10 000) dos prémios em géneros. Noutros casos é a LLM que erra (um "Track winners ₹75 000" contado uma vez para vários tracks).
- **Quota do Gemini a 9 dez:** acabou a meio do x3 do teste, com um `Retry-After` de 60 821 s (~17 h). O Gemini também esteve lento (p95 de 55 s no último run) e deu muitos `503`, que o cliente repete no run seguinte. Ficaram por fazer: 16 itens do teste e 13 dos 23 fora do gold.
- **Por isso a pp2 ainda não foi medida no teste:** o pré-registo (D45) diz "uma única vez, com o x3 completo". Gastá-la com o teste a 84% seria perder a medição.
- **Fila de revisão para o Miguel (T3):** `radar-py review-queue` sorteou 20 decisões do LLM-juiz (semente fixa) e marcou-as com ★. A página de revisão mostra-as primeiro. Com elas mede-se a concordância juiz × humano.

## D47. pp3: `trains_models`, `format` e `hours` no dev. Pouco a ganhar, e o teste não se gasta (9 dez 2026)

- **Pedido:** a pp2 no teste deixou `trains_models` a 68% (abaixo da regra trivial "tudo null", 75%), `format` a 82% e `hours` a 83% (D45). Afinar só no dev, e medir no teste no máximo uma vez nesta ronda. Seria a **3.ª utilização** dos mesmos 100 itens (depois da D44 e da D45), e cada utilização gasta a independência deles. Combinado: **se o ganho no dev for menor do que 3 itens, não se mede no teste.** 0 chamadas a modelos.
- **Base:** x3 + pp2 no dev (50 itens, todos com x3). O ramo foi atualizado com o `main` (`f27e7a8`) e a base copiada outra vez da pasta principal, só em leitura (API de backup do SQLite).
- **`trains_models` (37 de 50 certos no dev):**
  - 9 erros são `null` do modelo onde o gold tem `false`. 2 são `false` do modelo onde o gold tem `null`, e 2 trocam `true` e `false`;
  - os `false` do gold são eventos com uma tarefa concreta que não é treinar: "hack a vulnerable chatbot", "vibe-code an AI app", "Hardware-based solutions are mandatory", "redesign … the InteractUp website". Os hackathons de tema aberto têm `null`, mesmo quando falam de apps de IA (a regra do guia de marcação: "null em vez de false nos de tema aberto");
  - **testado e rejeitado:** "app ou agente de IA no texto e sem palavras de treino → `false`" (a regra 6 do próprio prompt). Corrige 5 e estraga 6: o gold separa "uma tarefa" de "tema aberto", e o código não vê essa diferença. É o mesmo resultado do "null → false" da D44;
  - **entra na pp3:** `trains_false_needs_deliverable`, em que `false` só fica se a citação disser o que se constrói ou faz (build, develop, design, solve, hack…). Uma lista de temas ("focuses on … AI, ML, Generative AI") ou de ferramentas permitidas ("AI tools are allowed") não prova que não se treina, e passa a `null`. No dev: 3 itens mudados, **+2**, nenhum estragado. O 3.º ("Use AI to screen materials databases") continua errado: o gold diz `true`.
- **`format` (42 de 50 certos): o problema é o gold, não a LLM.**
  - **Citação que é só um local:** o gold dá `in_person` a "Hovione Hall, Nova SBE, Carcavelos", "Venue: KPRIET, Coimbatore", "Local: Sede da Fidelidade, Lisboa" e "The event will be held at IDEA Spaces…", e `null` a "Kolkata, India", "Set against the backdrop of Goa, India" e "Army Institute of Technology (AIT), Pune". A LLM diz `in_person` em todos. Os 3 erros desta fronteira são do gold.
  - **Ronda online + hackathon presencial:** "Round 1 – Online screening" com o hackathon no campus é `in_person` em 2 itens do gold e `hybrid` em 4 (com "Round 1: PPT submission (online)", "Round 1 – Online proposal screening" e "Online Preliminary Round + Offline Final Round"). Uma regra "ronda online + final presencial → `hybrid`" dava +3 e −1 (com uma exceção que eu teria de escrever para um item). Isso seria afinar contra uma escolha de marcação, não contra um erro do modelo.
  - **Decisão:** nenhuma regra de `format`. O que falta é uma convenção no gold, e a decisão é do Miguel: (1) um local sem a palavra "presencial" conta como `in_person`? (2) a triagem online antes de um evento presencial é `hybrid` ou `in_person`? Com a convenção escolhida, os itens do gold corrigem-se e a métrica sobe sem tocar na LLM.
- **`hours` (44 de 50 certos): também sem regra.** Os 6 erros que ficam não têm um padrão que o código separe:
  - 2 eventos de uma noite (2,5 h nas datas) têm 3 h no gold, mas os 2 "informal meetup" de 3,5 h têm `null`. Preencher a partir das datas dá +2 e −2;
  - "Build Phase, 10–20 March" tem 40 h no gold e "Duration: 4 Dec to 13 Dec" tem `null`: o mesmo tipo de citação com convenções opostas. O teto de 48 h (pp1) acerta no primeiro, e "abster-se acima de 72 h" acertaria no segundo;
  - os outros 2 são `null` do modelo com estimativas do gold (15 h e 28 h), e 1 é "12:00–22:00" (10 h) contra "18:30 Code freeze" (6 h), que só um parser deste texto resolvia.
- **Medido no dev (50 itens; `radar-py bakeoff --prompt-version x3 --offline --split dev --postprocess --pp-version pp3 --ablation`):**

| Campo | x3 | x3 + pp2 | x3 + pp3 |
|---|---|---|---|
| `trains_models` | 74% [60–84] | 74% | **78% [65–87]** |
| `format` | 84% [71–92] | 84% | 84% |
| `hours` (±50%) | 84% | 88% | 88% |
| `is_hackathon` ⭐ / `eligibility` ⭐ | 98% / 66% | 98% / 92% | 98% / 92% |
| `sponsors` | 60% | 98% | 98% |

- **Decisão:** o ganho da pp3 no dev é de **2 itens**, abaixo do limiar de 3. **Não se mede no teste**: os 100 itens ficam com 2 utilizações (D44 e D45), não 3. A pp3 fica no código (`RULESETS["pp3"]`, `--pp-version pp3`) mas **não é a versão por omissão**: `PP_VERSION` continua `pp2`, a última medida no teste. A regra nova é pequena e pode servir de ponto de partida, mas o seu efeito fora do dev não está medido.
- **Nota sobre a base:** a `out/fase3.db` desta máquina tem o x3 em 84 dos 100 itens do teste (144 de 173 no total). O x3 completo da D45 ("173 de 173") não está nesta máquina. Para esta ronda não importa, porque o teste não se mede.

## D49. Ensemble x2 × x3 e abstenção seletiva: só no dev, quase nada a ganhar (9 dez 2026)

- **Pergunta:** as duas versões do prompt (x2 e x3) existem para os mesmos 50 itens do dev. A concordância entre elas serve de sinal de confiança? Um ensemble que se abstém (null) onde discordam melhora a pp2? Há uma curva cobertura × exatidão útil? **Só o dev.** O teste não se usa nesta ronda: mede-se depois de o Miguel rever o gold, contra os rótulos corrigidos. 0 chamadas a modelos. (A D48 pode existir noutro PC; por isso esta é a D49.)
- **Como:** `radar-py ensemble-check --db ../out/fase3.db --split dev --pp-version pp2` (e `pp3`), com o código em `py/radar/evals/ensemble.py`. A mesma camada é aplicada às duas versões antes de as comparar. "Concordar" num campo é a regra de "certo" do bake-off aplicada entre o x2 e o x3.
- **1. Concordância como sinal (x2 + pp2 × x3 + pp2, 50 itens):**

| Campo | concordam | x3 certo quando concordam | x3 certo quando discordam |
|---|---|---|---|
| `is_hackathon` | 50/50 | 49/50 | — |
| `eligibility` | 46/50 | 45/46 | 1/4 |
| `eligibility.open_to_portugal` | 50/50 | 50/50 | — |
| `eligibility.students_ok` | 46/50 | 45/46 | 1/4 |
| `hours` | 49/50 | 44/49 | 0/1 |
| `trains_models` | 45/50 | 37/45 | 0/5 |

  - O sinal funciona: onde discordam, o x3 acerta 1 em 10 (somando `eligibility`, `hours` e `trains_models`).
  - **Nos campos críticos já não há nada para decidir.** Depois da pp2, as duas versões concordam em 50 de 50 em `open_to_portugal` e em `is_hackathon`. Sem a camada, discordavam em 8 e em 1. A pp1 já tirou o desacordo que um ensemble aproveitaria.
- **2. Ensemble com abstenção** (acertos em 50: `is_hackathon` · `eligibility` · `open_to_portugal` · `trains_models`):

| Variante | pp2 | pp3 |
|---|---|---|
| x3 sozinho | 49 · 46 · 50 · 37 | 49 · 46 · 50 · 39 |
| x2 sozinho | 49 · 48 · 50 · 42 | 49 · 48 · 50 · 42 |
| x3 + null onde discordam em `open_to_portugal` ou `is_hackathon` | +0 · +0 · +0 · +0 | +0 · +0 · +0 · +0 |
| x3 + null onde discordam em `students_ok` | +0 · **+2** · +0 · +0 | +0 · **+2** · +0 · +0 |
| x3 + null onde discordam em `trains_models` | +0 · +0 · +0 · **+2** | +0 · +0 · +0 · +0 |
| x3 + null nos 4 | +0 · +2 · +0 · +2 | +0 · +2 · +0 · +0 |

  - Todos os desacordos que restam são uma versão com valor e a outra com null; nunca `true` contra `false`.
  - Os +2 de `trains_models` sobre a pp2 são os mesmos 2 itens que a regra `trains_false_needs_deliverable` da pp3 já corrige ("AI tools are allowed", "focuses on … AI, ML"). Sobre a pp3 valem 0.
  - **O ganho único do ensemble é +2 em `students_ok`** (2 `true` do x3 sobre "student-led hackathon" e "welcomes participants across different skill levels", onde o x2 e o gold dizem null), com 0 acertos perdidos.
- **3. Seleção (risco × cobertura).** Confiança de 0 a 2: concordância x2 × x3 (0/1) + citação forte (0/1). A citação é forte se tiver uma palavra de elegibilidade, ou, em `trains_models`, se disser o que se constrói.

| Campo (x3 + pp2) | confiança 2 | confiança ≥ 1 | todos |
|---|---|---|---|
| `eligibility` | 66% dos itens, **100%** [90–100] | 98%, 94% [83–98] | 100%, 92% [81–97] |
| `trains_models` | 90%, 82% [69–91] | 94%, 79% [65–88] | 100%, 74% [60–84] |

  - Em `eligibility` o sinal separa bem: os 33 itens com confiança 2 estão todos certos. Serve para marcar "confirmar" na Sheet nos itens com confiança < 2 (17 em 50), sem mudar nenhum valor.
  - Em `trains_models` o ganho de exatidão é pequeno (74% → 82% ao deixar 10% de fora), e o IC sobrepõe-se. Não vale como sinal.
- **Decisão: não entra nada no código de produção.**
  - O ensemble ganha +2 itens sobre a melhor camada que já existe (pp3), abaixo do limiar de 3 combinado. Sobre a pp2 ganha +4, mas 2 deles são da pp3.
  - O ensemble também obriga a **duas chamadas por item** (x2 e x3), ou seja, o dobro da quota, para +2 num subcampo.
  - A pp2 continua a ser a versão por omissão. O `ensemble-check` fica no repo para os números se reproduzirem.
- **Descoberta, para quem decide o prompt:** o **x2 sozinho é melhor do que o x3** nos campos antigos, no dev: `eligibility` 48 contra 46 e `trains_models` 42 contra 37 (39 com a pp3), com a mesma camada. Os ICs sobrepõem-se (n = 50), mas o sentido bate com o que já se mediu no teste, sem o usar outra vez: `eligibility` 96% com x2 + pp1 (D44) contra 92% com x3 + pp2 (D45), nos mesmos 100 itens. Uma hipótese, por testar: o x3 pede mais campos (prémios, patrocinadores, formato) e o modelo descuida os antigos. Mudar o prompt está fora do âmbito desta camada.
- **Por fazer:** medir isto no teste depois de o Miguel rever o gold (a ronda combinada). O comando é `radar-py ensemble-check --split test --pp-version pp2`, que só lê respostas guardadas. Precisa da base com o x3 completo do outro PC (D47).
- **Adenda: pp4, duas regras saídas de uma auditoria do ranking (sessão principal).** Ao pré-visualizar o ranking com x3 + pp2, 20 eventos passavam a não elegíveis, e em 2 a citação não sustenta o valor:
  1. `open_pt_false_not_exclusion`: "All people other than from NIT Trichy can participate." dá `open_to_portugal=false`, porque o `_PLACE_NAME` apanha "from NIT". Uma exclusão ("other than", "except", "excluding", "not from", "outside of", "apart from") nomeia um lugar para o deixar de fora, e isso abre o evento. A regra tira as orações de exclusão; se não sobrar nenhum lugar, fica `null`. "Open to all students across India except those from the host college" continua `false`;
  2. `competition_that_builds_abstains`: `is_hackathon=false` com `kind=competition` e uma citação que descreve construção ("The top 10 teams build their projects or prototypes…"), sem palavras de PPT, quiz, CTF ou ideathon → `null` (abster, não passar a `true`).
  - **Atenção, fuga:** os 2 itens da auditoria (`unstop:1847928` e `unstop:1821495`) **são do teste**, não de fora do gold. As regras nasceram do teste. Se a pp4 for um dia medida no teste, reporta-se com e sem estes 2 itens.
  - **Medido no dev (x3 + pp2 como base):** cada regra muda **0 itens** no dev, logo **+0**. Fica abaixo do limiar de 3: a pp4 fica em `RULESETS["pp4"]` (= pp3 + as 2), mas não é a versão por omissão.
  - **Itens de produção que cada regra muda** (sem comparar com o gold fora do dev): com o x3 (144 itens nesta base), cada regra muda 1 item, e é o item da auditoria. Com o x2 (173 itens), a regra 1 muda o mesmo 1847928 e a regra 2 não muda nenhum. Nesta base faltam ~29 extrações x3 (D47), por isso a contagem do x3 pode subir com a base completa.
  - **Verificação pedida:** a regra 2 não muda nenhuma das outras "competition" com x3: CTF CICADA, AI Hacking Lisbon, CTF Arena, IDEATHON FutureX, India AI Open, NullOrigin CTF e Skillinf App Design ficam `false`. No x2 também ficam (e ainda o VERSEHACK).
  - **Leitura:** as duas regras estão certas nos casos vistos, mas não generalizam para nada no dev nem no resto da produção. São, na prática, correções de 2 itens. Se a sessão principal as quiser para o ranking, é uma decisão de produto ("corrigir 2 erros vistos à mão"), não um ganho medido, e custa 2 itens contaminados no teste.
- **Adenda: `sponsors_drop_platform` (pedido da sessão principal: "Patrocínio: Unstop" no Snow Code e no OpenVerse '26).** Rejeitada, sem código.
  - **O gold mantém a plataforma como patrocinadora quando o texto a apresenta assim:** "Unstop" no dev (Rack It Up) e em 3 itens do teste; "Devfolio" no dev (Techacks: "Hackathon partners: MLH and Devfolio").
  - **Variante "tira sempre o nome da fonte do item"** (mesma normalização de `_name_tokens`): com x3 + pp2 muda 7 itens (dev 2, teste 3, fora do gold 2) e dá **−1 no dev** (o Techacks fica errado).
  - **Variante "tira só se não houver sponsor/partner/powered by ao lado do nome, na mesma frase":** muda **0 itens**. O Snow Code diz "Powered by: Unstop", e o OpenVerse '26 também tem a plataforma apresentada com uma dessas palavras noutra frase.
  - **Leitura:** a extração está certa segundo a convenção da D42 (regra 12 do prompt: "sponsor, partner, powered by"). Se o Miguel não quer a plataforma de publicação na coluna de patrocínio, isso é uma **decisão de apresentação** (um filtro na Sheet que esconde a fonte do próprio item), não um erro da extração. Mudar a convenção obriga a corrigir os 6 itens do gold acima.

## D50. Fecho da Fase 3 num só comando, referência = gold todo, e uma auditoria do ranking (9 dez 2026)

- **Defeito corrigido no bake-off:** a referência era "só os itens revistos por um humano, se houver algum". Com as 20 ★ da T3 revistas, o bake-off passaria a medir em 20 itens, e a própria divisão dev/teste (calculada sobre a referência) mudaria. Agora a referência é **sempre o gold todo** (os itens revistos entram com as correções humanas) e a divisão calcula-se sobre ele **[C]**. Os números da D44 reproduzem-se iguais (x2+pp1 no teste: `eligibility` 96%) **[M]**.
- **`--count-adjudicated`** (bake-off e `finalize`): os itens adjudicados pelo LLM-juiz contam para o mínimo de 100 revistos da D30. É uma decisão do Miguel (D41), por isso fica numa opção explícita e aparece no relatório e no `adopted.json`.
- **`radar-py judge-agreement`:** compara o gold antes da revisão (`dados/gold/gold.antes-revisao.jsonl`, fotografia tirada a 9 dez) com o gold depois. Dá a concordância juiz × humano nos campos ★, com o IC de Wilson, e quantas escolhas de cada lado o humano desfez.
- **Auto-preferência do juiz (Panickssery et al., 2024):** o juiz via as respostas anonimizadas (A/B por ordem aleatória), mas escolheu o pré-preenchimento (também Claude) em 88 de 109 decisões (81%) **[M]**. As 20 ★ foram sorteadas ao acaso e repetem essa proporção (16 "pre", 3 "gemini", 1 "nenhum"). Se o Miguel desfizer as escolhas "pre" mais vezes do que as "gemini", há viés, e o gold adjudicado não deve contar para a D30.
- **`radar-py finalize`:** concordância → bake-off final no teste (x3 + pp2, offline, 0 chamadas) → adoção com `--write` se a D30 passar → ranking, página e Sheet (dry-run). É o passo único depois da revisão.
- **`RADAR_ADOPTED`:** aponta para outro `adopted.json`, para pré-visualizar um modelo ainda não adotado sem mexer no ficheiro versionado.
- **Auditoria do ranking (pré-visualização com x3 + pp2 adotado, `out/preview.db`):** 20 eventos passam de abertos a não elegíveis (50 → 37 abertos no perfil pessoal) **[M]**. Revi as 20 citações à mão:
  - 12 "restrito à Índia" certos;
  - 6 "competition" certos (2 CTF, 1 ideathon, 1 concurso individual, 1 desafio de design, 1 desafio de meetup com vales de 15 $);
  - 2 meetups certos;
  - **2 erros:** um hackathon chamado "competition" (a citação descreve equipas a construir protótipos) e um `open_to_portugal=false` vindo de "All people other than from NIT Trichy can participate" (uma exclusão, que abre o evento).
  - Precisão estimada da exclusão nesta amostra: 18 de 20 **[M]**. Os 2 erros e um terceiro ("Patrocínio: Unstop", a plataforma como patrocinador) passaram ao melhorador como candidatos a pp4 (D49), com as mesmas regras do dev.
  - **Correção (D49):** os 2 itens errados (`unstop:1847928`, `unstop:1821495`) **são do teste**, não de fora do gold, como se escreveu primeiro. Olhar para eles foi uma fuga do teste: se a pp4 for medida no teste, reporta-se com e sem esses 2 itens. A pp4 deu +0 no dev e ficou fora da versão por omissão. O "Patrocínio: Unstop" está certo pela D42 ("Powered by: Unstop"); esconder a plataforma seria uma escolha de apresentação.

## D51. A revisão do Miguel (T3), as convenções do gold e a pp5 (10 dez 2026)

- **Juiz × Miguel (T3):** 13 de 20 campos ★ iguais, **65% [43–82]** **[M]**. O Miguel desfez 5 de 16 escolhas "pre" e 2 de 3 escolhas "gemini": não há sinal de auto-preferência, o juiz é só fraco nos campos subjetivos (3 de 6 em `trains_models`). **Decisão: os itens adjudicados pelo juiz não contam como revistos para a D30** (`--count-adjudicated` não se usa).
- **Convenções decididas pelo Miguel** (aplicadas a todo o gold; 69 mudanças, todas as citações verificadas à letra; cópia antes em `dados/gold/gold.depois-revisao.jsonl`):
  1. **Formato:** se a final presencial é obrigatória, é `in_person` ("Online Prelims + Offline Finale"); `hybrid` só quando se pode participar até ao fim online. Um local sozinho ("Kolkata, India") também é `in_person` (proposta; o Miguel não se opôs). 42 itens.
  2. **Portugal:** um evento online, ou híbrido em que se participa online, sem restrição **geográfica** escrita, é `open_to_portugal = true`. Uma restrição de público ("só estudantes") não exclui Portugal. 24 itens.
  3. **`trains_models`:** construir uma app ou um agente com IA continua `false` (CLAUDE.local). 3 itens da revisão voltaram a `false`.
  4. **`is_hackathon`:** o AI Hacking Lisbon e o OpenCode ficam `value=true` (entram no ranking), como o Miguel marcou. CTFs, ideathons e desafios de design com `false` passam a **"Extra"** na Sheet (fora do ranking e da página, só enquanto o prazo não passou).
  5. **`hours`:** em eventos de vários dias, as horas são de trabalho estimado (é o que o Miguel já fazia; o teto de 48 h da pp1 bate com isto).
  6. **`travel` e `platform`:** ficam como o Miguel marcou.
  7. **Prompt:** adota-se o x3 (o x2 acerta um pouco mais nos campos antigos, mas não tem prémios, patrocinadores nem formato; D49).
- **pp5 = pp2 + 2 regras** que implementam as convenções 1 e 2 na saída da LLM:
  - `format_offline_final_in_person`: `hybrid` → `in_person` quando o texto põe a final num local físico, e não diz que a final (ou parte dos participantes) é online; a citação nova é a frase do texto;
  - `open_pt_online_unrestricted`: `null` → `true` quando o evento é online (pela LLM ou pelo ingest) e a restrição, se houver, não nomeia um lugar.
  - **No dev (x3, 50 itens), contra o gold novo:** `format` 84% → **98%** (+7), `open_to_portugal` 92% → 96% (+2), `eligibility` 84% → 88% (+2), 0 itens estragados **[M]**. Passa o limiar de 3: **a pp5 é a versão por omissão** (`PP_VERSION`, `finalize`). O teste mede-se uma vez, no fecho.
- **Base do outro PC (T10):** a pen tinha só a cópia de 9 dez às 15:06 (antes da T9). As 16 extrações x3 do teste que faltam aqui fazem-se com a quota do Gemini, que estava esgotada a 10 dez às 00:20 (`Retry-After` de 7 h 24 min).
- **Falta para a D30:** ≥100 itens revistos por um humano. Há 21 (12 no teste). Para isso há a revisão rápida: `radar-py review --split test --fast` mostra só os 88 itens do teste por rever e só `is_hackathon`, `eligibility` e `format` (~30 s cada). Os outros campos guardam-se como estavam.

## D52. Pré-registo: o Opus marca os campos críticos do teste, validado pelo kappa contra o Miguel (12 dez 2026)

- **Porquê:** a D30 pede ≥100 itens revistos por um humano e há 24. O Miguel propôs que um modelo de fronteira marque o resto, desde que se meça antes o alinhamento com ele. Escrito **antes** de qualquer marcação do Opus e sem olhar para os números do teste.
- **Convenções** (respostas do Miguel a 12 dez, em `docs/GUIA_MARCACAO.md`): a palavra "hackathon" decide, salvo se o texto a negar ou se a entrega for só PPT ou ideia; "Open to students across India" é restrição (`false`); um evento presencial sem restrição escrita tem `open_to_portugal = null`; `students_ok = true` se o texto fala de estudantes ou diz "todos".
- **Marcador:** Claude Opus 5.5 (subagentes, esforço máximo pedido pelo Miguel), **às cegas**: lê só o guia, o nome e o texto limpo de cada página. Não vê o gold, as respostas do Gemini nem as do Miguel.
- **Calibração:** os 24 itens já revistos pelo Miguel (15 do teste, 9 do dev). Campos: `is_hackathon.value`, `eligibility.students_ok`, `eligibility.open_to_portugal` e `format.value`, com `null` como uma categoria. Métricas: % de acordo, kappa de Cohen e AC1 de Gwet. As marcações do Miguel comparam-se **como estão**; se alguma for corrigida depois, reportam-se os dois valores.
- **Critério, por campo:** kappa ≥ 0,8. Num campo em que uma categoria passe dos 85% nos 24 itens, o kappa é instável (o "paradoxo do kappa"), e conta o AC1 ≥ 0,8.
- **Se passar:** o Opus marca esses campos nos 85 itens do teste ainda não revistos (`adjudicated_by = "opus-5.5:guia-d52"`). Os outros campos do gold ficam como estão. A exigência da D30 passa a ser: os 100 itens do teste com os campos críticos marcados por um humano ou por um marcador validado.
- **Se um campo falhar:** o Miguel marca só esse campo nos itens que faltam.
- **Depois:** uma única medição no teste (`radar-py finalize --write`, x3 + pp5).
- **Resultado da calibração (12 dez, 24 itens, Opus 5.5 às cegas, 0 citações inválidas) [M]:**

| Campo | acordo | kappa | AC1 | categoria dominante | conta | passa |
|---|---|---|---|---|---|---|
| `is_hackathon.value` | 21/24 (88%) | 0,60 | 0,82 | 81% | kappa | **não** |
| `eligibility.students_ok` | 23/24 (96%) | 0,89 | 0,95 | 73% | kappa | sim |
| `eligibility.open_to_portugal` | 17/24 (71%) | 0,56 | 0,56 | 38% | kappa | **não** |
| `format.value` | 23/24 (96%) | 0,94 | 0,95 | 35% | kappa | sim |

  - Os 12 desacordos concentram-se em casos que o guia não decide: "national level" sem dizer quem pode entrar (2); o texto não diz "online" mas a plataforma sim (2); presencial em Portugal sem restrição (2); "online hackathon" cuja única entrega é um PPT (2); o AI Hacking Lisbon (CTF ou hackathon); uma final offline que é só uma cerimónia. Várias marcações do Miguel são anteriores ao guia.
  - Pela regra, `students_ok` e `format` passam e `is_hackathon` e `open_to_portugal` não.

## D53. Pré-registo: guia v2 e uma 2.ª calibração em itens novos (12 dez 2026)

- **Porquê:** na D52, `is_hackathon` (kappa 0,60) e `open_to_portugal` (0,56) falharam, e os desacordos eram casos que o guia não decidia. O Miguel decidiu-os (guia v2 em `docs/GUIA_MARCACAO.md`):
  - "hack" no nome conta como hackathon, e a palavra ganha a uma entrega só de PPT;
  - "national" sozinho não restringe;
  - um evento presencial em Portugal é aberto a Portugal;
  - uma cerimónia offline não muda o formato;
  - o formato da plataforma conta quando o texto não o diz.
- **Desvio da D52, decidido pelo Miguel:** em vez de ele marcar os 2 campos nos 85 itens, valida-se o guia v2 em **20 itens novos**, sorteados (semente 53) entre os 85 do teste não revistos. Não se usam os 24 da D52, porque o guia foi corrigido a olhar para eles e o kappa sairia inflacionado.
- **Protocolo:** o Miguel marca `is_hackathon` e `open_to_portugal` nos 20 (modo rápido). O Opus 5.5 com o guia v2 marca os mesmos às cegas, com o formato da plataforma no lote. O critério é o da D52 (kappa ≥ 0,8, ou AC1 se uma categoria passar dos 85%), para os dois campos.
- **Se passar:** o Opus v2 marca os 4 campos críticos nos 65 itens do teste que sobram e nos 41 do dev ainda não revistos, para o dev e o teste seguirem a mesma convenção. `students_ok` e `format` ficam validados pela D52; as mudanças da v2 nesses campos são clarificações. Nos 24 da D52, as marcações do Miguel corrigem-se pelas convenções que ele decidiu (os 2 presenciais em Portugal passam a `true`).
- **Se falhar:** o Miguel marca os 2 campos nos 65 itens que sobram.

## D54. Pré-registo: dois juízes LLM independentes, e o Miguel só decide os desacordos (12 dez 2026)

- **Mudança pedida pelo Miguel:** ele não marca mais itens à mão. A sua opinião entra por perguntas com contexto sobre os casos em que os juízes discordam. Substitui o protocolo de 20 itens da D53. Escrito antes de ver qualquer marcação v2.
- **Juízes:** Claude Opus 5.5 (esforço máximo) e Claude Sonnet 5.5, os dois às cegas, com o guia v2. Cada um vê só o guia, o nome, o texto e o formato da plataforma.
- **Itens:** os 85 do teste por rever (os 20 da D53 incluídos) e os 41 do dev por rever: 126 no total. Mais os 24 revistos pelo Miguel, para a comparação com ele.
- **Medições** (campos: `is_hackathon.value`, `students_ok`, `open_to_portugal`, `format.value`; kappa, ou AC1 se uma categoria passar dos 85%):
  1. **Opus × Sonnet nos 126:** fiabilidade do guia (dois leitores chegam à mesma marcação?). Alvo ≥ 0,8.
  2. **Cada juiz × Miguel nos 24:** validade. Ressalva: o guia v2 foi escrito a olhar para estes 24, por isso é um limite superior.
- **Rótulo final:** onde os dois juízes concordam, fica esse valor. Onde discordam, o Miguel decide por pergunta, com as citações dos dois. Se não responder, decide o Opus principal pelo guia, com `adjudicated_by` a dizer quem foi.
- **D30:** o mínimo de "100 revistos por um humano" passa a "os 100 itens do teste com os campos críticos marcados por um humano, ou por dois juízes LLM com os desacordos decididos pelo Miguel". É mais fraco do que a revisão humana total e fica escrito assim no README.
- **Depois:** uma única medição no teste (x3 + pp5).
- **Resultado (guia v2, 12 dez) [M]:**
  - **Opus × Sonnet, 126 itens:** `is_hackathon` κ 1,00; `students_ok` 0,84; `open_to_portugal` 0,91; `format` 0,85. Os 4 passam.
  - **Cada juiz × Miguel, 24 itens:** `open_to_portugal` κ 0,68 nos dois juízes. Os 4 desacordos são marcações do Miguel anteriores às regras v2 (AI Hacking Lisbon, Nova AI Night, Tauras, Adaptics).
  - 26 desacordos entre juízes, que caem em 8 padrões, decididos pelo Miguel por pergunta.

## D55. Pré-registo: guia v3 (como se entra, onde se tem de estar, o que dizem as regras) (12 dez 2026)

- **Decisões do Miguel ao decidir os desacordos da D54:**
  1. **`format` = como se entra**: "Online Prelims + Offline Finale" passa a `remote`. Isto inverte a convenção da D51 e a regra `format_offline_final_in_person` da pp5.
  2. **3 campos separados:** `format.location` passa a ser o local exato de qualquer parte presencial (final incluída); `open_to_portugal` passa a ser **só as regras**, sem deduções do formato nem do local.
  3. `students_ok = true` também quando o texto pressupõe estudantes.
  4. "From across India" só numa frase de apresentação não restringe; manda a secção de elegibilidade.
  5. Indícios soltos de local não dão formato; "Format: Online" dito no texto conta.
- **Guia v3:** `docs/GUIA_MARCACAO.md`.
- **Protocolo** (igual ao da D54): o Opus 5.5 (esforço máximo) e o Sonnet 5.5 marcam de novo os 150 itens às cegas, com o guia v3. Mede-se o kappa Opus × Sonnet. Os desacordos vão ao Miguel. O rótulo final é o dos dois juízes quando concordam, senão a decisão do Miguel. As marcações v2 de `format` e `open_to_portugal` deixam de servir, porque esses campos mudaram de significado.
- **Depois:** a camada pós-LLM segue as convenções novas. Será a pp6: sai a regra `open_pt_online_unrestricted` e a regra de formato inverte-se. Afina-se no dev contra o gold v3, e a seguir faz-se a medição única no teste.
- **Ranking e Sheet:** "pode participar" passa a ser regras não excluem **e** (formato `remote`, ou local presencial em Portugal). Um evento `remote` com a final presencial fora de Portugal entra no ranking com a nota "final presencial em X".
- **Resultado (guia v3, 12 dez) [M]:**
  - **Opus × Sonnet, 126 itens:** `is_hackathon` 99% (AC1 0,99); `students_ok` κ 0,87; `open_to_portugal` κ 1,00; `format` κ 0,88. Os 4 passam.
  - **Cada juiz × Miguel nos 24:** `format` 50–58% e `open_to_portugal` 71%. Era esperado: as marcações do Miguel são do significado antigo (a final decide; Portugal com deduções). Nesses 24, os juízes reescreveram só esses 2 campos (`--reviewed-fields`).
  - **14 desacordos:** 9 resolvidos pelas regras que o Miguel já tinha decidido (todos os níveis → `students_ok` true; triagem com modo por dizer → `format` null; "online for non-MUJ" → hybrid; "HACK" no nome). 5 decididos por ele em 2 perguntas: uma submissão feita à distância conta como `remote`; o local do evento, sozinho, conta como `in_person`. As decisões estão em `dados/gold/decisoes_miguel_d54.json`.
  - **Gold v3:** 150 itens. 536 campos com os dois juízes de acordo, 14 decididos pelo Miguel, 2 desempatados pelo Opus, 0 falhas de citação. Com a regra "o local do evento conta" aplicada pelo texto a todo o gold (sem olhar para o Gemini), só o TecStorm muda.
- **A camada no dev, contra o gold v3 (50 itens) [M]:**

| Camada | `is_hackathon` ⭐ | `eligibility` ⭐ | `open_to_portugal` | `students_ok` | `format` |
|---|---|---|---|---|---|
| pp2 | 94% | 86% | 100% | 86% | 60% |
| pp5 | 94% | 82% | 96% | 86% | 58% |
| pp6 | 94% | 86% | 100% | 86% | 90% |
| **pp7** | **98%** | **92% [81–97]** | 100% | 92% | **92%** |

  - A pp7 é a pp6 com 3 regras: `format_entry_round_remote_v2` ("Mode: Online" e uma ronda de submissão também contam como entrada online), `students_ok_implied` ("beginner", "anyone", "all skill levels", "students" → true) e `hack_in_name`. Ganha +6 itens à pp6 e não estraga nenhum. **É a versão por omissão.**

## D56. Pré-registo: a medição final no teste (12 dez 2026)

- **O quê:** `radar-py finalize --db ../out/fase3.db --write --count-validated`. São o Gemini `gemini-3.5-flash-lite`, o prompt x3 e a pp7, offline (0 chamadas), na divisão de teste (100 itens), contra o gold v3.
- **Regra:** a D30, tal como está. `is_hackathon` e `eligibility` com exatidão ≥ 90% e Wilson inferior ≥ 80%; citações válidas ≥ 95%; inválidas ≤ 5%; p95 ≤ 15 s; cobertura ≥ 95%. Para o mínimo de itens revistos, contam os 24 do Miguel mais os 126 dos juízes (D54).
- **Uso do teste:** é a 3.ª vez que se olha para estes 100 itens (D44, D45), mas a 1.ª contra o gold v3, que tem rótulos novos. As regras da pp7 saíram só de erros do dev. As convenções do guia foram decididas a olhar para textos de itens do teste (desacordos entre juízes), mas nunca para as respostas do Gemini.
- **Se passar:** o `adopted.json` fica com gemini, x3 e pp7, e o ranking, a página e a Sheet passam a usar as extrações. **Se falhar:** regista-se o número, e o teste não volta a ser usado para afinar.
- **Resultado (12 dez, 21:33 UTC; teste, 100 itens, gold v3; relatório em `out/bakeoff.md`) [M]:**

| Campo | regras (Fases 1–2) | Gemini x3 | Gemini x3 + pp7 |
|---|---|---|---|
| `is_hackathon` ⭐ | 98% | 99% | **100% [96–100]** |
| `eligibility` ⭐ | 15% | 77% [68–84] | **88% [80–93]** |
| `open_to_portugal` | 68% | 81% | 94% |
| `students_ok` | 17% | 92% | 93% |
| `format` | 7% | 50% | 89% |
| `prizes.total` | 63% | 99% | 99% |
| `sponsors` | 84% | 50% | 88% |
| citações válidas · p95 | — | 99% · 8,3 s | 99% · 8,3 s |

  - **Não passa a D30**: `eligibility` dá 88% e a regra pede ≥ 90%. Faltam 2 itens; o Wilson inferior (80%) passa à justa. `is_hackathon`, as citações, o p95 e a cobertura passam. **Nada foi adotado** (`adopted.json` ficou igual).
  - **Ganhos da camada pp7 sobre o Gemini sozinho, no teste:** `eligibility` +11 pp, `format` +39 pp, `sponsors` +38 pp, e "restrito, exclui PT" com precisão de 80% → 91%.
  - O "juiz × humano 17 de 20" que o `finalize` imprime já não mede o juiz contra o Miguel: nos itens revistos, o formato e o Portugal foram reescritos no significado v3. O número válido é o da D51 (13 de 20, 65%).
  - Como pré-registado, **estes 100 itens já não servem para afinar**. A próxima medição precisa de um conjunto de teste novo.

## D57. Prompt x4 e camada pp8: o candidato para o teste novo (12 dez 2026)

- **O quê:** o x4 (commit b1725bb) põe no próprio prompt as regras do guia v3 (D55). Foi extraído nos 150 itens do gold: 150 chamadas, 150 ok, 0 €. Mede-se contra o gold v3 nos 150 itens (`--split all`). **Não é um teste**: os 100 do teste antigo foram usados na D56 e agora servem para afinar.
- **Resultados (150 itens, offline) [M]:**

| | x3+pp7 | x4 | x4+pp2 | x4+pp7 | **x4+pp8** |
|---|---|---|---|---|---|
| `is_hackathon` ⭐ | **99%** | 93% | 93% | 94% | **99% [96–100]** |
| `eligibility` ⭐ | 89% | 84% | **92%** | 90% | **92% [87–95]** |
| `open_to_portugal` | 96% | 90% | 99% | 99% | 99% |
| `students_ok` | 93% | 93% | 93% | 91% | 93% |
| `format` | 90% | 83% | 83% | **94%** | **94%** |
| `hours` | 85% | 83% | 86% | 86% | 86% |
| `trains_models` | 71% | 77% | 77% | 77% | 77% |
| `how_it_works` | **95%** | 88% | 88% | 88% | 88% |
| `prizes.total` | 96% | 95% | 95% | 95% | 95% |
| `sponsors` | **91%** | 45% | 87% | 87% | 87% |
| citações válidas | 98% | 97% | 97% | 97% | 97% |
| p95 | 8,2 s | **3,2 s** | 3,2 s | 3,2 s | 3,2 s |

- **O que se aprendeu:**
  - **O x4 cita o nome.** A regra "o nome com hack decide" levou o modelo a citar o nome do evento em 8 itens. A regra 1 proíbe isso, o verificador deitou fora o valor e `is_hackathon` ficou null (93%). A pp8 corrige-o com `hack_in_name_fills_null`, que vai buscar a citação ao texto (+8, 99%). Um x5 com "cita a frase do texto, não o nome" fica como alternativa (custa uma re-extração).
  - **`students_ok_implied` estraga com o x4** (−3): o x4 já aplica a regra no prompt, e a regex só acrescenta falsos `true`. Sai na pp8.
  - **A camada pós-LLM continua a valer:** `open_pt_false_needs_place` (+9 em `eligibility`), `format_from_platform` (+12 em `format`), `format_entry_round_remote_v2` (+5) e as regras dos patrocinadores (+87 itens mudados).
  - **Trocas:** em relação ao x3+pp7, o x4+pp8 ganha nos campos críticos e no `trains_models`, e é 2,6× mais rápido no p95. Perde um pouco no `how_it_works` (95% → 88%) e nos `sponsors` (91% → 87%).
- **Decisão:** **x4 + pp8** é o candidato para a medição única no teste novo (T13, passo 2; `radar-py new-test`). `PP_VERSION = "pp8"`; o `finalize` passa a usar x4 e pp8 por omissão. **Nada adotado** (`adopted.json` igual): só o teste novo decide.
- **Ressalva:** estes números são do conjunto onde as regras foram afinadas (a pp8 viu estes 150 itens), por isso tendem a ser otimistas. O teste novo é que mede.

## D58. Pré-registo: o teste novo (T13) e a medição única do x4 + pp8 (12 dez 2026)

- **Escrito antes** de os juízes verem os itens, antes de extrair o x4 nesses itens e antes de qualquer número do teste novo. O commit deste texto é a prova.
- **Itens (o "teste 2"):** os 196 eventos com texto da `out/fontes-novas.db` (ingest de 12 dez) que não estão no gold: Luma 165, Unstop 30, Devfolio 1 **[M]**. A lista fica em `dados/gold/teste2.txt` (privado).
  - Entram todos, por ordem de chave, sem sorteio, e nenhum sai depois de ver respostas.
  - Só sai um item que não possa ser gravado no gold por uma razão mecânica (uma citação de um juiz que não se encontra no texto, mesmo depois de lhe pedir a correção). Conta-se e reporta-se.
- **Ressalva (distribuição):** o teste 2 é 84% Luma (eventos de todo o mundo, quase todos presenciais), e o gold de afinação é quase todo Unstop. Mede a generalização para as fontes novas, que é o que a produção passa a ler.
- **Campos marcados:**
  - `is_hackathon`: `value` e `kind`;
  - `eligibility`: `students_ok`, `open_to_portugal`, `min_age`, `partners_only` e `restricted_to`;
  - `format`: `value` e `location`.

  Os outros campos ficam vazios no teste 2 e **não se medem** nele.
- **Guia:** o v3 (D55) mais a secção v3.1 sobre `min_age` e `partners_only`, com a mesma regra que o prompt x4 já dá ao modelo, escrita antes de marcar. A D30 conta estes dois campos na `eligibility`, e no gold antigo vinham do pré-preenchimento, que aqui não existe.
- **Juízes:** Claude Opus 5.5 (esforço máximo) e Claude Sonnet 5.5, às cegas, em lotes de 25 com ids opacos (`n001`…). Cada um vê só o guia, o nome, o texto e o formato da plataforma. Não vê o gold, as respostas do Gemini nem o outro juiz. O prompt é o de `docs/PROMPT_JUIZES.md`.
- **Fiabilidade:** Opus × Sonnet nos 4 campos da D52 (kappa, ou AC1 se uma categoria passar dos 85%), com o alvo ≥ 0,8. Mede-se também o acordo em `min_age` e `partners_only`. Um campo abaixo do alvo reporta-se como "guia pouco fiável nesse campo"; os desacordos vão na mesma todos ao Miguel.
- **Rótulo final:**
  - onde os juízes concordam, fica o valor deles, com a citação do Opus;
  - onde discordam, decide o Miguel por pergunta (AskUserQuestion), com o nome do evento, o campo e a citação e a dúvida de cada juiz. Não vê o Gemini;
  - as perguntas agrupam os desacordos do mesmo padrão. Quando o guia já decide, a pergunta diz o que o guia diria, mas quem decide é o Miguel;
  - sem resposta, decide o Opus, e fica escrito em `adjudicated_by`.
- **Gold:** os itens entram em `dados/gold/gold.jsonl` com `split = "test2"` e `adjudicated_by = "juizes-d58:opus+sonnet"` (mais `+miguel` ou `+opus-desempata`). A divisão antiga (dev 50, teste 100) não muda: calcula-se só sobre os itens sem `split`, e `--split all` continua a ser os 150 de afinação.
- **Extração:** Gemini `gemini-3.5-flash-lite`, prompt x4, só nos itens do teste 2 (`radar-py extract --ids`), na `out/fontes-novas.db`. Pode correr em paralelo com os juízes, porque ninguém olha para as respostas antes da medição. Os 503 e a quota repetem-se no run seguinte (D33). A medição espera que o `extract` dê 0 chamadas.
- **A medição (uma só):** `radar-py finalize --db ../out/fontes-novas.db --split test2 --write --count-validated`, com o x4 + pp8, offline, contra o teste 2.
  - Regra: a D30, tal como está. `is_hackathon` e `eligibility` com exatidão ≥ 90% e Wilson inferior ≥ 80%; citações válidas ≥ 95%; inválidas ≤ 5%; p95 ≤ 15 s; cobertura ≥ 95%.
  - Para o mínimo de 100 itens, contam os itens do teste 2 marcados pelos juízes com os desacordos decididos pelo Miguel (como na D54).
- **Se passar:** o `adopted.json` fica com gemini, x4 e pp8, e o ranking, a página e a Sheet passam a usar as extrações.
- **Se falhar:** regista-se o número tal como sair, nada se adota, e não se afina nada a olhar para o teste 2.
- **Resultado dos juízes (12 dez, 196 itens, guia v3.1) [M]:**

| Campo | acordo | kappa | AC1 | conta | ≥ 0,8 |
|---|---|---|---|---|---|
| `is_hackathon.value` | 196/196 (100%) | 1,00 | 1,00 | AC1 | sim |
| `eligibility.students_ok` | 186/196 (95%) | 0,89 | 0,93 | kappa | sim |
| `eligibility.open_to_portugal` | 187/196 (95%) | 0,78 | 0,95 | AC1 (88% numa categoria) | sim |
| `format.value` | 180/196 (92%) | 0,87 | 0,90 | kappa | sim |
| `eligibility.min_age` | 196/196 (100%) | — | — | acordo | — |
| `eligibility.partners_only` | 196/196 (100%) | — | — | acordo | — |

  - 0 citações inválidas nas 392 marcações. Relatório em `out/juizes-d58.md` (privado).
  - **35 desacordos em 29 itens**, em 7 padrões, decididos pelo Miguel em 7 perguntas. Decisões e porquês em `dados/gold/decisoes_miguel_d58.json`.
    - `open_to_portugal` (9): uma regra de quem pode participar conta ("who this is for: Chicago creators" e "engineers at Stanford and Berkeley" → false). "Open to all UC Berkeley students" e "100 selected IIT Patna students" → null. "Online, Worldwide", "from anywhere" e "Global" no nome → true; "a multidão vem de todo o mundo" → null; a sessão de Bangalore do HackerRank → false.
    - `students_ok` (10): "todos os níveis" e eventos universitários → true (o guia).
    - `format` (16): indícios soltos sem local nem modo ("bring your laptop", "snacks provided") → null (o guia). Um sítio que é o local do evento ("in the San Francisco Bay Area", "Set in Goa") → in_person; "IIT Patna" num título e "at Northeastern" → null. Uma 1.ª ronda de submissão à distância e "Mode: Online" → remote.
  - **Gold:** 196 itens novos com `split = "test2"`; 1 141 campos com os dois juízes de acordo, 35 decididos pelo Miguel, 0 desempates do Opus, 0 falhas. Os 150 itens de afinação ficaram iguais, e o bake-off de afinação repete os números da D57 (x4+pp8: 99%, 92%, 94%). Cópia antes em `dados/gold/gold.antes-teste2.jsonl`.
  - **Extração x4 do teste 2 (1.ª corrida):** 157 chamadas, 157 ok, 0 inválidas, 0 erros, p95 3,4 s; a quota grátis acabou com 39 por fazer (`Retry-After` de 30 896 s). A medição espera pelo resto, como pré-registado.
  - **Extração (13 dez):** a espera em segundo plano para as 08:05 morreu antes de correr, e a extração correu às 13:05. Foram 39 chamadas: 38 ok, 1 erro (repetido na corrida seguinte), 0 inválidas, p95 4,6 s. A 3.ª corrida deu 0 chamadas, com os 196 extraídos **[M]**.
- **Resultado da medição única (13 dez, 13:11 UTC; `out/finalize-teste2.log`, privado) [M]:**

| Campo (196 itens) | regras | Gemini x4 | **x4 + pp8** | D30 |
|---|---|---|---|---|
| `is_hackathon` | 97% | 89% | **98%** [96%–99%] | passa |
| `eligibility` | 30% | 70% | **84%** [78%–89%] | **falha**: < 90%, Wilson 78% < 80% |
| `eligibility.open_to_portugal` | 89% | 78% | 94% | — |
| `eligibility.students_ok` | 33% | 89% | 89% | — |
| `format` | 16% | 86% | 88% | — |
| citações válidas | 100% | 97% | 97% | passa (≥ 95%) |
| inválidas | 0% | 0% | 0% | passa |
| p95 | — | 3 814 ms | 3 814 ms | passa (≤ 15 s) |
| cobertura | 100% | 100% | 100% | passa |

  - **Veredito: o x4 + pp8 não passa a D30.** Falha só na `eligibility`, que exige os 4 subcampos certos (`students_ok`, `open_to_portugal`, `min_age`, `partners_only`). Nada adotado: o `adopted.json` não mudou, e o ranking, a página e a Sheet continuam com as regras (o `finalize` correu-os assim: 481 itens no ranking, 91 eventos na página, Sheet em dry-run).
  - Como pré-registado, **não se afina nada a olhar para o teste 2**. O teste 2 está gasto: uma nova tentativa precisa de um teste 3 (eventos que entrem depois de 13 dez) e de um pré-registo novo.
  - **Nota sobre o relatório:** o cabeçalho diz "0 revistos por um humano, 196 com desacordos adjudicados por um LLM-juiz", porque o texto ainda não distingue o protocolo D58. Na verdade, os 35 desacordos foram decididos pelo Miguel. Para o mínimo de 100 contou o `--count-validated`, como pré-registado, e a regra não falhou por isso.

## D59. Termos do dev.events, do HackQuest e do Kaggle (12 dez 2026)

- **Como se leu:** robots e páginas por HTTP, com o User-Agent do projeto e ≥ 1,2 s entre pedidos. Os termos do Kaggle só têm texto com JavaScript; foram lidos no browser da app, à mão, sem automação. Citações e detalhes em `docs/TERMOS.md`.
- **dev.events:** não há termos (`/terms` e `/privacy` redirecionam para a página inicial). O FAQ convida a seguir o RSS, e o robots permite tudo menos os bots da Meta. **Publicar = cinzento, a favor**, com o crédito "via dev.events" e link. **Entrou no `PUBLISHABLE`** (`py/radar/publish/site.py`), com teste.
- **HackQuest:** termos de 13 jul 2026, com licença "solely for personal, educational, and non-commercial" e uma proibição de scraping "to artificially inflate participation metrics". **Ler = cinzento, a favor** (uso pessoal, pelo sitemap e pelas páginas, nunca pelo `/api/`); **publicar = cinzento, contra**. Fica fora da página pública. O adaptador (sitemap + RSC) está proposto, mas não se implementa sem o OK do Miguel.
- **Kaggle:** termos e AUP de 22 jun 2025: uso "internal, personal, non-commercial"; proíbem "crawls, scrapes or spiders" e publicar conteúdo sem o consentimento do dono. **Ler = cinzento, a favor**, só pela API oficial e com a chave pessoal; **publicar = proibido**. Sem chave, a API dá 401 [M].

## D60. Kaggle ligado pela API oficial (T14, 13 dez 2026)

- **Chave:** o token novo do Miguel (`KGAT_…`), num ficheiro fora do repo (`C:\Users\mapga\.kaggle\access_token`; no WSL, `KAGGLE_CONFIG_DIR=/mnt/c/Users/mapga/.kaggle`). O adaptador passou a ler esse ficheiro, além de `KAGGLE_API_TOKEN` e do `kaggle.json`, e aceita o BOM e o CRLF do Bloco de Notas. O token nunca passou pelo chat nem pelo git.
- **O pedido real (13 dez) mudou três coisas:**
  - `category=all` dá HTTP 400 ("Unrecognized HostSegment enum value: all"). Sem `category`, a API já dá todas as categorias.
  - Não há `newEntrantDeadline` na resposta, por isso `registration_deadline` fica vazio. O `mergerDeadline` é o prazo para juntar equipas, não para entrar, e não se usa.
  - O `ref` vem como URL inteiro (`https://www.kaggle.com/competitions/titanic`); o `slugOf` já o cortava. O prémio vem como "50,000 Usd" e o `extract.Money` lê-o.
- **As "Getting Started" ficam de fora.** São 11 das 22 abertas [M]: Titanic, House Prices, Digit Recognizer e afins, com "Knowledge" como prémio e prazo em 2030. São tutoriais permanentes, não competições com fim, e só enchiam a Sheet. Contam para a regra de paragem da paginação, para uma página só com elas não a parar.
- **Fixtures:** as 3 páginas reais, cortadas antes do git. Saíram as descrições (da competição e das tags), os campos da conta (`userHasEntered`, `userRank`) e a miniatura, porque os termos não deixam republicar o conteúdo (D59). O resto é o JSON tal como veio.
- **Ingest numa cópia da base (`out/kaggle-ingest.db`) [M]:**

| corrida | vistos | novos | mudados | iguais | erros | pedidos | p50 | p95 | duração |
|---|---|---|---|---|---|---|---|---|---|
| 1.ª | 11 | 11 | 0 | 0 | 0 | 4 | 241 ms | 404 ms | 3,4 s |
| 2.ª | 11 | 0 | 0 | 11 | 0 | 4 | 268 ms | 329 ms | 3,4 s |

  - Os 4 pedidos são o `robots.txt` (404, sem restrições) e 3 páginas de 20 (20, 2 e 0 itens).
  - Das 11, 8 têm prémio em dinheiro (de $50 000 a $400 000) e 3 não ("Kudos", "Swag", "3 Swag").
- **No ranking:** com o `rank-v1` tal como está, o Kaggle ocupa os 3 primeiros lugares. O 1.º é o "Physical Engineering's Last Exam" (Google, $400 000, 257 equipas), com score 71,8 contra 2,2 do 2.º [M]. O `participants` do Kaggle conta **equipas**, não pessoas, e o prémio vai só para os primeiros lugares. Afinar o ranking para `ml_competition` fica para quando o Miguel decidir; não se mudou nada.
- **Actions:** o ingest lê o segredo `KAGGLE_API_TOKEN`. Sem ele, o Kaggle é saltado com um aviso, e o resto corre.
- **Página pública:** nunca (D59). O `test_site.py` garante que o `kaggle` não está no `PUBLISHABLE`.

## D61. rank-v2: as equipas do Kaggle passam a pessoas no prazo (13 dez 2026)

- **Problema (D60):** com o `rank-v1`, o Kaggle ocupava os lugares 1, 2 e 3. O 1.º tinha score 71,8, contra 2,2 do 2.º **[M]**.
- **Duas causas, ambas de unidades e não de pesos:**
  - **Equipas, não pessoas.** O `participants` do Kaggle conta equipas; nas outras fontes conta pessoas. Com chances iguais por equipa, cada membro da nossa equipa recebe prémio ÷ (equipas × membros). Nas outras fontes recebe prémio ÷ pessoas. Para ser comparável, multiplica-se pelo tamanho da nossa equipa.
  - **Hoje, não no prazo.** Uma competição do Kaggle dura meses, e as equipas de hoje são uma fração das do fim. O mínimo de 30 inscritos só cobre os eventos curtos.
- **O que muda (só nas fontes que contam equipas, hoje só o Kaggle):**
  - As equipas projetam-se até ao prazo ao ritmo atual: equipas × (duração ÷ tempo decorrido). O tempo decorrido conta pelo menos 7 dias, para uma competição aberta ontem não multiplicar por 90.
  - Multiplica-se pelos membros: 2 com um parceiro de ML no perfil (o Miguel e o André), senão 1, e nunca mais do que o `team_max`.
  - As medianas para imputar inscritos deixam de misturar as equipas do Kaggle com as pessoas das outras fontes.
  - A Sheet mostra a conta nas notas ("Conta equipas: 257 hoje, ~435 no prazo ao ritmo atual; prémio por pessoa numa equipa de 2.").
  - `MODEL_VERSION = "rank-v2"`. As predictions antigas (`rank-v1/…`) ficam na base; a Sheet e a página calculam o ranking na hora.
- **É uma escolha, não uma medição [?].** A projeção linear não foi validada: as entradas no Kaggle concentram-se no início, por isso tende a exagerar as equipas, o que baixa o score e nunca o sobe. A Fase 4 troca-a por uma previsão treinada com os snapshots diários.
- **Rejeitado:**
  - Um "fator de dificuldade" para o Kaggle: sem dados, seria um número inventado para empurrar o Kaggle para baixo.
  - Mudar as 40 h das competições de ML: também afetaria o Zindi, e não há medição melhor.
- **Resultado na cópia da base (`out/kaggle-ingest.db`, perfil pessoal, 13 dez) [M]:**

| | rank-v1 | rank-v2 |
|---|---|---|
| Lugares do Kaggle (as 8 com prémio) | 1, 2, 3, 9, 12, 20, 24, 25 | 1, 4, 9, 27, 28, 29, 31, 32 |
| Kaggle no top 3 / top 10 | 3 / 4 | 1 / 3 |
| Score do 1.º / do 2.º | 71,8 / 2,2 | 21,2 / 1,07 |

  - Continua em 1.º o "Physical Engineering's Last Exam" (Google, $400 000): 257 equipas hoje, ~435 no prazo, ~424 € por pessoa numa equipa de 2, com o fator CV 2 da Google. A fórmula dá-o assim porque o prémio por equipa é mesmo ~20 vezes o dos outros; o que lhe falta é a probabilidade de ganhar, que depende da habilidade (Fase 4).
  - Os itens das outras fontes não mudam de score (teste `test_people_sources_unchanged_and_medians_skip_teams`).

## D62. HackQuest ligado pela lista de ativos e pela página de cada um (T15, 13 dez 2026)

- **OK do Miguel:** implementar o adaptador proposto na T15 (D59), só para uso pessoal (ranking e Sheet), nunca na página pública.
- **Medição nova (13 dez, User-Agent do projeto, ≥ 1,1 s entre pedidos) [M]:**
  - `robots.txt` (o `hackquest.io` faz 301 para `www.hackquest.io`): proíbe `/api/`, `/auth/`, `/welcome/`, `/complete-profile/` e `/survey/`, e tem um `Disallow: hackquest/*` sem `/` à frente, que não apanha nenhum caminho. `/hackathons` é permitido.
  - **O `sitemap.xml` não serve:** tem 16,5 MB e 19 331 URLs (12 369 de empregos, 5 668 de projetos). Os 115 `/hackathons/<alias>` só começam depois dos 10,8 MB, acima do limite de 10 MiB do `httpx`. E o `lastmod` não ajuda a saltar os que acabaram: 114 dos 115 tinham a data do próprio dia.
  - **A página `/hackathons` (329 KB, 1,5 s) já traz a lista no RSC.** Há duas listas: "All Hackathon" (os ativos, com `total` 2, `page` 1 e `limit` 9; `?page=N` pagina) e "Past Hackathon" (`total` 113). Como 2 + 113 = 115, os ativos são todos os que não passaram.
  - **A página `/hackathons/<alias>` (374–424 KB, 1,7–1,8 s)** traz o hackathon inteiro num estado do react-query (`findUniqueHackathon`): nome, `timeline` (`registrationOpen`/`Close`, `submissionOpen`/`Close`, `rewardTime`, `timeZone`), prémios por track (`totalRewards` e `currency`), `info.mode` (vistos `ONLINE` e `HYBRID`), `info.host` e `info.address` (a morada, que a lista não tem). Não há tamanho de equipa nem elegibilidade.
- **Escolha:** 1 pedido à lista e 1 por hackathon ainda aberto, em vez do sitemap e das 115 páginas. Hoje são 4 pedidos (com o `robots.txt`) e ~1,1 MB por corrida. A proposta da T15 seriam 116 pedidos e, pelo tamanho das 3 páginas medidas, ~60 MB [?].
- **"Aberto":** está na lista de ativos e o fim das inscrições (ou, sem ele, o das submissões) ainda não passou. Uma página que falhe tira só esse hackathon (`PartialError`); se falharem todas, o run dá erro. A estrutura do RSC é verificada: sem a lista de ativos (ou com duas candidatas) ou sem `findUniqueHackathon`, o run falha em vez de devolver 0 itens.
- **Guarda de 0 itens:** a fonte **não** implementa `EmptyOK`. Com 0 abertos, o run fica `guard_failed` (regra 5). Testado de ponta a ponta com as fixtures (`TestIngestIdempotentAndEmptyGuard`).
- **Mapeamento (BLUEPRINT):** `starts_at` é a abertura das submissões (no Arbitrum São Paulo as inscrições abrem a 2 nov e as submissões a 8 fev); `ends_at` e `submission_deadline` são o fecho das submissões, como no Kaggle; `registration_deadline` é o `registrationClose`. O `source_id` é o `id` (UUID), mais estável do que o alias do URL.
- **Prémio: só dinheiro fiat, como no Devfolio.** Somam-se os tracks por moeda ISO 4217. As stablecoins (USDC, USDG…), os tokens e o "Other" (créditos AWS, viagens, mentorias) ficam de fora. Com duas moedas fiat, não se soma. O `total_rewards` do site soma tudo isto, por isso não se usa (o BNB Bangkok mostra 172 000, mas só 42 000 são USD).
- **Body:** só factos (ids, nome, host, modo, morada, ecossistemas, stack, estado sem os `USER_*`, as datas e os prémios por moeda). Ficam de fora as descrições, as regras dos prémios, os nomes dos tracks, o júri, os membros e os links de contacto. Os inscritos vão no `Volatile`.
- **Fixtures:** a lista e as páginas dos 2 ativos e do BNB Bangkok (o único com `HYBRID` e morada), reais e cortadas antes do git. Ficam só as linhas do RSC que o adaptador lê, com o texto das linhas `T` trocado por `<p>[cortado]</p>`, e sem descrições, membros, emails nem imagens (2–12 KB cada). A paginação, que as fixtures reais não têm (só 2 ativos), é testada com uma página montada no teste.
- **Ingest numa cópia da base (`out/hq-ingest.db`, a partir da `kaggle-ingest.db`) [M]:**

| corrida | vistos | novos | mudados | iguais | erros | pedidos | p50 | p95 | duração |
|---|---|---|---|---|---|---|---|---|---|
| 1.ª | 2 | 2 | 0 | 0 | 0 | 4 | 1 070 ms | 1 138 ms | 4,5 s |
| 2.ª | 2 | 0 | 0 | 2 | 0 | 4 | 817 ms | 1 229 ms | 4,4 s |

  - Os 2 abertos: "2026 Bittensor Global Hackathon" (online, 17 000 USD, 405 inscritos, inscrições até 12 jan) e "Arbitrum Open House São Paulo: Online Buildathon" (online, 100 000 em USDG, 257 inscritos, até 1 mar).
  - **No ranking** (`rank-v2`, perfil pessoal, na mesma cópia): o Bittensor fica em **2.º** (score 1,55; ~15 700 €). O Arbitrum fica em 109.º com score 0, porque o prémio é só em USDG e o `prize_total` fica vazio.
- **Página pública:** nunca (D59). O `test_site.py` garante que o `hackquest` não está no `PUBLISHABLE`.
- **Decidido pelo Miguel (13 dez, depois desta medição):**
  - **As stablecoins de dólar contam como USD 1:1:** USDC, USDT, USDG, DAI, PYUSD e FDUSD, no HackQuest, no Devfolio e no câmbio do Python (as extrações da LLM). Somam-se aos USD da mesma fonte. A lista está em `extract.CurrencyCode` (Go) e em `fx.USD_STABLECOINS` (Python). Os outros tokens (ETH, SOL…) e o "Other" continuam de fora. Com isto, o Arbitrum São Paulo passa a ter 100 000 USD (55 000 + 15 000 + 30 000 USDG, na fixture).
  - **O HackQuest aceita 0 abertos** (`EmptyOK`): um dia sem nenhum não falha o run. Uma página com a estrutura mudada continua a falhar com erro no parser, por isso o 0 não esconde uma página partida.
  - As linhas acima sobre "só fiat" e "não implementa `EmptyOK`" descrevem a primeira versão; o código já segue estas decisões (testes `TestPrizeTotal` e `TestIngestIdempotentAndEmpty`).

## D63. T7: o Go guarda o que o filtro "é um hackathon?" rejeita (13 dez 2026)

- **Porquê:** o classificador só vê o que passou o filtro por regras do Go, e o Luma e o Unstop deitavam fora o resto sem o gravar. Por isso a revocação do filtro não se podia medir (D34). O Miguel deu o OK à T7 a 13 dez.
- **O que muda:**
  - **Migração 0006:** a tabela `rejected`. Só o Go escreve; o Python só lê, e o *authorizer* recusa escritas nela (com teste). Tem só factos (nome, link, formato, datas), a regra que rejeitou, um excerto do texto e quando foi visto. As colunas estão no BLUEPRINT.
  - **`sources.Rejecter`**, uma interface opcional como a `EmptyOK` e a `Configured`. O Luma e o Unstop guardam no `List` os itens que o filtro deita fora, com a regra: `no_hack_term` (nem o nome nem o texto têm um termo de `extract.LooksLikeHackathon`) ou `not_hackathon_type` (Unstop, `type` diferente de `hackathons`). A interface `Source` e as outras 13 fontes não mudam.
  - **O ingest** normaliza cada rejeitado com o `Normalize` da fonte, para o nome, o link, o formato e as datas serem os mesmos que teria em `hackathons`, e grava-o na transação do run. Os rejeitados não contam nos itens nem nos erros do run. Se a guarda falhar, não se grava nada.
  - **O que entra em `hackathons` não muda:** os testes de `List` dão os mesmos ids que antes, e o Body e o Volatile dos aceites são os mesmos bytes.
- **O excerto (escolha):** até 2 000 caracteres do texto que o filtro leu (Luma: a `description` do JSON-LD; Unstop: o `details` sem HTML), sem cortar uma palavra a meio.
  - **Porquê guardar texto:** os juízes precisam dele para a regra 3 do guia ("sem a palavra, decide o que se faz").
  - **Porquê 2 000:** cobre a descrição inteira de metade dos eventos do Luma (mediana de 1 819 caracteres nos 175 da `kaggle-ingest.db` **[M]**) e é 1/6 dos 12 000 que a LLM lê.
  - Fica só na base, que é privada: **nunca vai para o git, a Sheet nem a página**. Se a Fase 5 guardar snapshots da base no git, a tabela `rejected` fica de fora, ou vai sem o `excerpt`.
- **Rejeitado:**
  - Mudar a assinatura do `List` para devolver aceites e rejeitados: obrigava a mexer nos 15 adaptadores.
  - Devolver os rejeitados no `List` com uma marca no `Raw`: um consumidor que esquecesse a marca gravava-os em `hackathons`.
  - Guardar o Body inteiro dos rejeitados em `raw_snapshots`: a descrição inteira não é precisa para medir.
  - Contar os rejeitados na tabela `runs`: obrigava a mexer em `runs`. Contam-se por `run_id` em `rejected`, e o log do ingest dá-os por run ("rejeitados pelo filtro").
- **Ingest numa cópia (`out/rej-ingest.db`, copiada de `out/kaggle-ingest.db`), 13 dez [M]:**

| corrida | fonte | aceites: novos / mudados / iguais | rejeitados: novos / mudados / iguais | erros | pedidos | p50 | p95 | duração |
|---|---|---|---|---|---|---|---|---|
| 1.ª | Luma | 170: 10 / 6 / 154 | 86: 86 / 0 / 0 | 0 | 266 | 460 ms | 732 ms | 261,5 s |
| 1.ª | Unstop | 148: 22 / 49 / 77 | 53: 53 / 0 / 0 | 0 | 8 | 1 061 ms | 1 473 ms | 10,5 s |
| 2.ª | Luma | 170: 0 / 0 / 170 | 86: 0 / 0 / 86 | 0 | 265 | 485 ms | 818 ms | 261,3 s |
| 2.ª | Unstop | 148: 0 / 0 / 148 | 53: 0 / 0 / 53 | 0 | 8 | 120 ms | 198 ms | 7,8 s |

  - **As contas batem:** no Luma, 323 vistos − 67 repetidos − 0 passados = 256 = 170 aceites + 86 rejeitados. No Unstop, 201 vistas = 148 + 53 + 0 fechadas.
  - **Os "mudados" da 1.ª corrida são mudanças reais** desde o último run na base (Luma a 12 dez, Unstop a 9 dez): todos têm um snapshot novo, com a `description` ou as datas mudadas no Luma e as `workfunction`, o `details` ou o prazo no Unstop. Nenhum mudou só pela normalização.
  - **2.ª corrida: 0 mudanças nas duas tabelas.** O `content_hash` e o `norm_hash` são iguais nas 185 linhas do Luma e nas 174 do Unstop em `hackathons`, e as 139 de `rejected` ficaram iguais.
- **Os rejeitados [M]:** 139, todos pela regra `no_hack_term`.
  - Luma 86, ou seja 34% dos 256 que chegaram ao filtro; Unstop 53, ou seja 26% das 201.
  - A `not_hackathon_type` não disparou: a pesquisa do Unstop só devolve `type = hackathons`, como o adaptador já dizia.
  - Formato: os 86 do Luma são presenciais; no Unstop, 25 presenciais, 22 online e 6 híbridos.
  - Excerto: 1 vazio (Luma), com média de 1 241 caracteres no Luma e de 1 492 no Unstop. Até 38 foram cortados (os que têm ≥ 1 900 caracteres: 15 do Luma e 23 do Unstop).
  - **9 dos 86 do Luma têm "hack" no nome numa forma que a lista de termos não tem**, como "Hack Michigan", "Cove Hacks", "Mango Hacks", "Open Hack…" e "Physical AI Hack". Pelo guia v3, "hack" no nome decide, mas há também nomes como "Hacks/Hackers … Summit" e "Everybody's Getting Hacked". Quem decide são os juízes, não esta contagem. O filtro não muda antes da medição.
- **A medição da revocação (preparada, não feita):** como 139 ≤ 200, entram todos, sem amostra. São 6 lotes de 25 (o último com 14), com ids opacos `r001`–`r139` baralhados com a semente 63, em `dados/gold/juizes/rejeitados/` (privado; o mapa está em `mapa.json`).
  - Os juízes são o Opus 5.5 e o Sonnet 5.5, às cegas, com o prompt de `docs/PROMPT_JUIZES_REJEITADOS.md`. Marcam só `is_hackathon` (`value`, `kind` e `quote`), pelo guia v3.
  - `radar-py rejected-eval` dá o acordo Opus × Sonnet (kappa, ou AC1 se uma categoria passar dos 85%, como na D52) e a fração de rejeitados que afinal são hackathons, com o IC de Wilson, no total, por fonte e por regra.
  - Os desacordos vão ao Miguel por pergunta (`desacordos.json`), como na D58. Até ele decidir, ficam fora da fração e entram só nos limites (todos "não" a todos "sim").
- **Da fração à revocação:** revocação ≈ A·p / (A·p + R·f).
  - A são os aceites e R os rejeitados de uma corrida (Luma 170 e 86; Unstop 148 e 53).
  - f é a fração medida pelos juízes.
  - p é a precisão do filtro nos aceites. No gold v3 **[M]**, é de 162/165 no Luma e 28/30 no Unstop (teste 2), e de 118/122 no Unstop (afinação). São itens com ≥ 200 caracteres de texto, de 12 dez; usá-los nesta corrida é uma aproximação **[?]**.
- **Ressalvas:**
  - Mede-se a revocação do filtro sobre o que as pesquisas trazem. Os hackathons que as 7 pesquisas do Luma não devolvem, e o que o Unstop tem fora de `opportunity=hackathons`, são outra revocação, que isto não mede.
  - Os juízes veem até 2 000 caracteres e a LLM vê até 12 000. Numa descrição longa, a prova para a regra 3 pode ficar de fora **[?]**.
  - A pasta chama-se `rejeitados`, e o juiz vê o caminho: a ocultação da origem é parcial.
  - Os 139 são a população desta corrida, não uma amostra. O IC de Wilson diz quanto a fração pode variar de uma corrida para outra, com outros eventos.

- **Resultado (13 dez, depois dos juízes) [M]:**
  - **Acordo Opus × Sonnet:** 138/139 (99%), κ 0,97, AC1 0,99 (categoria dominante 86%, conta o AC1). O `kind` é igual em 128/139. O único desacordo (r093, "AWS Winter League 2026": Opus hackathon pela regra 3, Sonnet competição) foi decidido pelo Miguel: **hackathon** (`decisoes_miguel.json`, privado).
  - **Rejeitados que afinal são hackathons:** **20/139 = 14% [10%–21%]**: Luma 13/86 (15% [9%–24%]), Unstop 7/53 (13% [7%–25%]). Todos pela regra `no_hack_term`.
  - **Revocação do filtro** (A·p / (A·p + R·f), com o p do gold v3; aproximação [?] porque o p é de outra corrida): Luma 170·162/165 = 166,9 contra 13 → **93%**; Unstop 148·146/152 = 142,2 contra 7 → **95%**; no total, **94%**. O filtro deita fora ~20 hackathons por corrida.
  - **Onde falha:** 7 dos 20 têm "hack" no nome numa forma que a lista de termos não apanha (Mango Hacks, Cove Hacks, Hack Michigan, Open Hack, Physical AI Hack, Hack the Human Tour, Hack West Chester); 6 têm um sufixo "-athon"/"-thon" (Scetathon, IP-A-THON, Rabinjathon, Shipathon, Ralphthon, Build-a-Thon); os outros 7 são desafios de construir e submeter sem a palavra (regra 3), como o AWS Winter League. Alargar a lista de termos muda o que entra em `hackathons`: é uma decisão nova do Miguel, e esta medição serve de referência para a comparar.
  - Relatório: `out/rejeitados-d63.md` (privado).

## D64. Fase 5: cron diário, base guardada na cache do Actions (cifrada) e página de saúde (T8, 13 dez 2026)

- **Problema (D29):** no Actions, a base é nova em cada run. As guardas de 0 itens e do triplo (D14) nunca disparam, o 2.º run não prova a idempotência, e o histórico de `runs` e de `decisions` perde-se. Um cron diário só faz sentido com a base guardada entre runs.
- **Cron:** o `daily.yml` corre todos os dias às 05:23 UTC (`schedule`) e continua a correr à mão (`workflow_dispatch`). O minuto fica longe da hora certa porque, segundo a documentação do GitHub, é no início de cada hora que os crons mais se atrasam. O `concurrency: daily` sem cancelar já existia e agora é obrigatório: dois runs a partir da mesma base guardavam um por cima do outro. O job tem `timeout-minutes: 30`; o ingest todo leva ~7 min.
- **Uma fonte com falha já não pára tudo.** O `radar ingest` sai com o código 1 quando uma fonte falha. Com o cron, um 403 numa só fonte deixava a Sheet e a página paradas. Agora o passo do ingest tem `continue-on-error` e os passos seguintes correm na mesma. Um job `alertas`, que corre depois do deploy, põe o workflow a vermelho, e assim o GitHub manda o email.

**Onde guardar a base: as opções**

| Opção | Quem a consegue ler | Fontes que não se publicam | Veredicto |
|---|---|---|---|
| Commit da base no git | toda a gente | ficavam expostas | fora (termos, D59) |
| "Git scraping" (JSON só com os factos das fontes publicáveis) | toda a gente | não se guardam | fora como base (ver abaixo) |
| Artefacto do Actions | quem tem acesso de leitura, ou seja, qualquer pessoa num repo público; ficam 90 dias por omissão | só cifradas | só para exportar à mão |
| **`actions/cache`, cifrada** | só os workflows do repo, **mas** uma PR de um fork consegue restaurar as caches do ramo base (documentação do GitHub) | cifradas com um segredo que os forks não recebem | **escolhida** |

- **Porque não o git scraping:** na cópia, 5 das 13 fontes com runs (kaggle, mlh, zindi, topcoder, watch) e 77 dos 497 itens não se podem publicar **[M]**. As guardas e a idempotência dessas fontes continuariam sem funcionar, e reconstruir a base a partir de JSON pedia um comando de importação novo no Go. Além disso, dava ao workflow permissão de escrita no repo e um commit por dia no `main`. Continua a ser uma boa ideia para um histórico público dos factos (por exemplo, para os dados da Fase 4), mas não substitui a base.
- **Medido numa cópia da `kaggle-ingest.db`** (`out/f5-saude.db`, 13 dez) **[M]:**
  - a base tem 6 258 688 B (497 itens, 516 snapshots, 38 runs, 559 extrações);
  - com gzip -9 e depois AES-256, fica com 1 080 384 B (17 %);
  - o `pack`, com a verificação, leva 2,2 s no Git Bash e 1,1 s no WSL; o `unpack` leva 0,9 s e 0,8 s;
  - cifrada no Git Bash (OpenSSL 3.5.7) e decifrada no WSL (OpenSSL 3.5.5), sai igual byte a byte;
  - com a chave errada, o `unpack` falha e não escreve nada.
- **Crescimento:** o run de 9 dez (o dia seguinte ao primeiro, 11 fontes) criou 27 snapshots novos, com 260 KB em bruto **[M, uma só amostra]**. A esse ritmo, são ~95 MB por ano em bruto e ~16 MB cifrados **[?]**, muito abaixo dos 10 GB de cache por repo.

**Como funciona** (no `daily.yml` e em `scripts/base-cifrada.sh`)
- **Restaurar:** `actions/cache/restore@v6` com a chave `radar-db-v1-<run_id>-<tentativa>` e `restore-keys: radar-db-v1-`, que traz a cache mais recente. As caches não se reescrevem, por isso cada run guarda uma nova. As que ficam 7 dias sem uso são apagadas pelo GitHub e servem de cópias dos últimos dias.
- **Decifrar:** `base-cifrada.sh unpack` (`openssl enc -aes-256-cbc -pbkdf2`; a chave vem do ambiente com `-pass env:`, nunca da linha de comando). Se a base não decifra, o run falha com instruções em vez de recomeçar em silêncio, porque perder o histórico sem ninguém saber é pior do que um dia sem página. Para recomeçar do zero: `gh cache delete --all`.
- **Guardar no fim:** também quando a Sheet ou a extração falham, porque os runs com erro são histórico. Nunca num run cancelado (a base podia estar a meio de uma transação) nem quando a base não decifrou. Primeiro corre um `PRAGMA quick_check`, que também desfaz um journal pendurado; depois o `pack`, que confirma que o ficheiro cifrado decifra para a mesma base (sha256); por fim, `actions/cache/save@v6`.
- **Sem o segredo `RADAR_DB_KEY`:** a base é nova e não se guarda, como na D29, e o run deixa um aviso. A base nunca vai em claro para a cache.
- **Exportar à mão:** o `workflow_dispatch` com `export_db` sobe a base cifrada como artefacto, por 1 dia. No PC: `gh run download <id> -n radar-db-cifrada` e depois `RADAR_DB_KEY=... bash scripts/base-cifrada.sh unpack radar.db.gz.enc out/radar.db`. É a forma de abrir a base do Actions localmente (o problema da T10).
- **Num ramo que não seja o `main`:** o run restaura a base do `main` e guarda a sua no âmbito do ramo. O `main` nunca a vê.

**Custos e riscos**
- **A cache perde-se ao fim de 7 dias sem uso.** Com o cron diário, isto só acontece se o cron parar. Num repo público, o GitHub desliga os crons ao fim de 60 dias sem atividade no repo (documentação). Ou seja, 2 meses sem um push param o cron, e uma semana depois a base perde-se. Volta-se então à D29: o run avisa, e a página de saúde mostra o histórico a recomeçar ("desde <data>").
- **A cifra não autentica.** O `openssl enc` não tem AEAD; a integridade vem do CRC do gzip, do sha256 no `pack` e do `quick_check`. Chega, porque uma PR de um fork não consegue escrever na cache do `main`: as caches das PRs ficam no âmbito do merge ref (documentação).
- **Nunca usar `pull_request_target` neste repo:** dava segredos a código vindo de forks.
- **A chave tem de ficar guardada fora do GitHub** (por exemplo, no gestor de palavras-passe). Um segredo do GitHub não se consegue ler de volta, e sem a chave uma base exportada não se abre.

**Risco do plano: o GitHub pode ser bloqueado pelas fontes**
- Algumas fontes podem bloquear os IPs do GitHub (Cloudflare, WAF). A FONTES.md já mostra o padrão noutras fontes: o DoraHacks dava 405 com captcha e o ETHGlobal dava 403 com `cf-mitigated`. **Não está medido para as nossas [?]:** só se sabe depois do primeiro cron, e isso precisa do push.
- **Como medir:** comparar a página de saúde do primeiro cron com os runs locais. Uma fonte com `HTTP 403`/`429`, ou com 0 itens só no Actions, está bloqueada.
- **Plano B:** o Agendador de Tarefas do Windows no PC do Miguel. O `scripts/plano-b.ps1` corre o mesmo pipeline com a base local (o ingest no WSL, a extração, a Sheet, a página e a saúde). Com `-Publish`, põe `out/site` no ramo `gh-pages` e faz push. Antes disso, é preciso mudar a fonte do Pages para o ramo `gh-pages` e desligar o cron do Actions (`gh workflow disable daily.yml`), para não haver duas bases donas.
  - Testado sem rede na cópia (`-SkipIngest -SkipExtract -SkipSheet`): 91 eventos e a página de saúde **[M]**.
  - O `-Publish` e o agendamento não foram experimentados **[?]**. As instruções do `Register-ScheduledTask` estão no cabeçalho do script.
- **Plano intermédio (por fazer):** se só uma ou duas fontes forem bloqueadas, o ingest do Actions passa a correr só as outras (`--source a,b,…`), e as bloqueadas ficam sem dados até haver outra solução.

**Página de saúde** (`py/radar/publish/health.py`)
- O `radar-py site` escreve `out/site/saude.html` ao lado da página principal, que passa a ter o link no rodapé. Também se pode gerar sozinha com `radar-py health`.
- **O que mostra:**
  - por fonte, o último run: estado, vistos, novos, mudados, erros, pedidos e retries, p50/p95 e duração, mais as falhas nos últimos 30 dias;
  - as últimas 10 execuções;
  - as chamadas à LLM dos últimos 7 dias, por modelo e prompt: ok/inválidas/erro, tentativas, 429, p50/p95 e tokens.
- **Alerta** (uma linha por fonte) quando a fonte:
  - falhou;
  - foi parada pela guarda;
  - tem o último run em `running` há mais de 2 h (o processo morreu a meio);
  - devolveu 0 itens;
  - não corre há mais de 36 h, contadas até à última execução.
- **Aviso:** as falhas parciais (D21). Os alertas e os avisos também vão para o log, e no Actions aparecem como anotações `::error`/`::warning`, escapadas.
- **Só dados do pipeline.** As mensagens de erro são as nossas, cortadas a 200 caracteres e sem a query string dos URLs, porque uma fonte futura pode pôr uma chave na query. Um teste confirma que o nome e o URL de um item do Kaggle não aparecem na página.
- **As fontes que não se publicam também aparecem**, mas só com o que o nosso ingest fez (quantos itens viu, quanto tempo levou). Isto não é conteúdo da fonte. É uma escolha **[?]**: se o Miguel preferir, filtra-se pela `PUBLISHABLE`.
- **Na cópia (`out/f5-saude.db`, gerada a 13 dez) [M]:**
  - 13 fontes, 11 alertas e 0 avisos:
    - 10 fontes "sem runs há 4 dias", porque a cópia só tem o Kaggle a 13 dez e o resto correu a 9 dez;
    - o Luma, com o run de 12 dez às 22:09 interrompido (ficou em `running` na base);
    - o Topcoder, com 0 itens;
    - o watch, que além de não correr há 4 dias tem a falha parcial do NASA Space Apps (TLS).
  - 7 execuções e 38 runs desde 8 dez.
  - LLM: 5 grupos e 559 chamadas, sem nenhum 429. As tentativas a mais (por exemplo, 309 para 166 chamadas no x3) são 503 do Gemini: 22 extrações do x3 acabaram em "Error code: 503".
  - `collect` mais `render`: p50 de 9,1 ms em 20 repetições. A página tem 15,6 KB.
  - Print: [img/fase5-saude-desktop.jpg](img/fase5-saude-desktop.jpg).
- **Testes:** 15 em `py/tests/test_health.py`, todos sem rede.

**O que falta, e é do Miguel**
1. Criar o segredo `RADAR_DB_KEY` (`openssl rand -base64 32`) e guardar uma cópia fora do GitHub.
2. Fazer push. O cron só liga com o `daily.yml` no `main` remoto.
3. Ver o primeiro run do cron e a `saude.html`, para medir o risco dos IPs. Para ter a 2.ª prova da persistência, correr outra vez à mão no mesmo dia: o 2.º run tem de restaurar a cache e dar 0 itens novos nas fontes estáveis.

## D65. Pré-registo: deduplicação entre fontes com embeddings, julgada por dois juízes LLM (Fase 4, 13 dez 2026)

- **Porquê:** a D26 deixou para a Fase 4 a deduplicação com embeddings, "com precisão e revocação em pares marcados à mão". O Miguel não marca à mão: como no gold (D54, D58), os pares vão a dois juízes LLM às cegas. Escrito e posto no git **antes** de os juízes verem os pares.
- **Universo:** os pares de itens de **fontes diferentes** numa cópia da base de 13 dez (`out/ml-dedup.db`, da `kaggle-ingest.db`): 492 itens de 11 fontes, **91 315 pares** [M]. Os duplicados dentro da mesma fonte ficam de fora.
- **Embeddings:** só o nome do evento, em CPU, com dois modelos fixados por revisão (`py/radar/ml/embed.py`; os pesos ficam na cache do Hugging Face, fora do repo):
  - **principal: `intfloat/multilingual-e5-small`**. Há nomes noutras línguas (15 de 492 itens, 3%, por uma contagem de palavras portuguesas e inglesas [M]: "Maratona Tecnológica TecStorm'27", "Hackatón GovTech", "Hackathon São Paulo"), e os eventos de Lisboa, os que mais interessam, têm muitas vezes nome em português;
  - **comparação: `BAAI/bge-small-en-v1.5`**, só inglês, mais pequeno (33 M contra 118 M de parâmetros) e mais rápido a carregar (0,7 s contra 8,2 s) [M];
  - os cossenos do e5 são comprimidos (mediana 0,82 entre fontes diferentes, contra 0,59 no bge) [M], por isso cada modelo tem os seus limiares.
- **Três métodos.** Os limiares foram fixados sem rótulos, só pela distribuição dos cossenos entre fontes diferentes (`THRESHOLDS` em `py/radar/ml/dedup_ml.py`):
  1. **regras:** a regra da D26 (o mesmo URL, ou o mesmo dia de início e um nome igual ou que começa pelo outro);
  2. **só embeddings:** cosseno ≥ 0,95 (e5) ou ≥ 0,90 (bge): os ~30 pares mais parecidos em cada modelo, o percentil 99,97;
  3. **combinado:** as regras, **ou** cosseno ≥ 0,89 (e5) / ≥ 0,81 (bge), o percentil 99, **com as datas compatíveis**: o mesmo dia de fim (±1) e, se as duas fontes dão o dia de início, também o mesmo (±1). O fim existe em todas as fontes; o Unstop não dá o início [M].
  - Pares marcados no universo [M]: regras 7; só embeddings 30 (e5) e 32 (bge); combinado 52 (e5) e 50 (bge).
- **Amostra para os juízes** (estratificada pela similaridade, semente 20261213, `radar-py dedup-pairs`):

| estrato | o que é | população | para os juízes | peso |
|---|---|---|---|---|
| `censo` | algum método (de algum modelo) diz "duplicado" | 116 | 116 (todos) | 1 |
| `datas` | datas compatíveis, nomes pouco parecidos (difíceis: o mesmo evento com outro nome?) | 3 111 | 40 | 77,8 |
| `perto` | nomes parecidos, datas que não batem (outra edição?) | 1 601 | 25 | 64,0 |
| `resto` | os outros (fáceis: quase de certeza diferentes) | 86 487 | 16 | 5 405 |

  - Como o censo tem todos os positivos de todos os métodos, a **precisão** de cada método mede-se sobre todos os pares que ele marca. A **revocação** estima-se para o universo, com cada par a pesar N/n do seu estrato (Horvitz-Thompson); um só duplicado no `resto` baixa-a muito, e é isso que deve fazer. O IC é o de Wilson no n efetivo de Kish ((Σw)²/Σw²), que é o Wilson de sempre quando os pesos são todos 1. Reporta-se também P e R na amostra, sem pesos.
- **Lotes** (`dados/gold/juizes/dedup/`, privado): 197 pares em 8 lotes de 25 (o último com 22), ids opacos `d001`…, pares baralhados e lados A/B sorteados. Cada lado tem o nome, a fonte, as datas, o local, os organizadores, o URL e os primeiros 300 caracteres do texto. Os juízes não veem o estrato, os cossenos nem os métodos; isso fica em `mapa.json`.
- **Juízes:** Claude Opus 5.5 (esforço máximo) e Claude Sonnet 5.5, às cegas, com o prompt de [PROMPT_JUIZES_DEDUP.md](PROMPT_JUIZES_DEDUP.md): "o mesmo evento?" `sim` / `não` / `incerto`, e porquê. Saídas `<lote>.out.jsonl` (Opus) e `<lote>.son.jsonl` (Sonnet), verificadas com `radar-py dedup-check`.
- **Fiabilidade:** o acordo Opus × Sonnet nas 3 categorias, com o kappa, ou o AC1 se uma categoria passar dos 85% (D52). Alvo ≥ 0,8.
- **Referência:** onde os dois dizem o mesmo `sim` ou `não`, fica esse valor. Os desacordos e os `incerto` vão ao Miguel por pergunta (`decisoes_miguel.json`); os que ficarem por resolver saem do cálculo e reporta-se a sensibilidade (todos `sim` / todos `não`).
- **Avaliação:** `radar-py dedup-eval` (lê só os JSON e não precisa do torch). Os limiares não mudam depois dos rótulos; a tabela de limiares do relatório é exploratória e não conta como medição.
- **Regra de adoção** (pré-registada): o ranking passa do `radar/dedup.py` (as regras) para o **combinado com o e5** se, nas estimativas ponderadas, a precisão do combinado for ≥ 90% com o Wilson inferior ≥ 80%, **e** a revocação for maior do que a das regras. Um falso "duplicado" esconde um evento do ranking; um duplicado que fica só repete uma linha. Por isso a precisão vem primeiro. Se não passar, fica a regra da D26.
- **Resultado (13 dez, depois dos juízes) [M]:**
  - **Acordo Opus × Sonnet:** 197/197 (100%), κ 1,00, AC1 1,00. São 14 duplicados e 183 não; nenhum "incerto", por isso nada foi ao Miguel.
  - Os 14 estão todos no estrato `censo`. Nos 81 pares de `datas`, `perto` e `resto` não apareceu nenhum.

| método | pares marcados | precisão [Wilson] | revocação estimada [Wilson] |
|---|---|---|---|
| regras (D26) | 7 | **100%** [65%–100%] | 50% [27%–73%] |
| só embeddings, e5 | 30 | 40% [25%–58%] | 86% [60%–96%] |
| **combinado, e5 (o candidato)** | 52 | **21%** [12%–34%] | 79% [52%–92%] |
| só embeddings, bge | 32 | 38% [23%–55%] | 86% [60%–96%] |
| combinado, bge | 50 | 20% [11%–33%] | 71% [45%–88%] |

  - **Veredito:** o combinado com o e5 **não passa** a regra pré-registada (precisão ≥ 90% com Wilson ≥ 80%). O ranking continua com as regras (`radar/dedup.py`), que não erram mas só apanham metade dos duplicados.
  - **O que falhou:** os limiares fixados sem rótulos (percentil 99) eram baixos. A tabela exploratória do relatório mostra que, com o e5 a ≥ 0,96 e as datas compatíveis, a precisão seria 100% e a revocação 71%, mas esse limiar foi escolhido depois de ver os rótulos e **não conta como medição**. Para o usar, é preciso um pré-registo novo e pares novos (por exemplo, os de um ingest de outro dia), julgados pelos mesmos dois juízes.
  - Relatório: `out/ml-dedup-eval.md` (privado).

## D66. Pré-registo: classificador destilado por cross-fitting no gold, porque não há labels fora dele (T5, 13 dez 2026)

- **Contexto:** a D35 escreveu o protocolo antes de haver dados: os labels do modelo **adotado** em itens fora do gold, e o teste no gold, que nunca entra no treino. Não há modelo adotado (D58). O professor é o candidato, **Gemini x4 + pp8**, que falhou a D30 (`eligibility` 84% no teste 2). Isto mede a destilação de um professor imperfeito.
- **Medido antes de escrever isto [M]:** os 346 itens com texto das duas bases (`fase3.db` e `fontes-novas.db`) estão **todos** no gold, e as extrações do Gemini (x1 a x4) só existem para itens do gold, em todas as bases de `out/`. **Fora do gold há 0 labels do professor:** o protocolo da D35, tal como está, dá uma curva com 0 pontos. Sem chamar a LLM (a quota está reservada para outro trabalho), não há mais.
- **Desvio da D35, escrito antes de qualquer número do aluno: cross-fitting** (`py/radar/ml/distill.py`).
  - 5 partes. Os duplicados (a regra da D26 junta 4 pares no gold) ficam na mesma parte. As partes equilibram-se por fonte e pelo label **do professor** em `is_hackathon`, nunca pelo gold.
  - Para cada parte, o aluno treina com os labels **do professor** nas outras 4 e prevê a que ficou de fora, que se compara com o gold. Os rótulos do gold nunca entram no treino, e nenhum item é previsto por um modelo que tenha visto o seu texto.
  - **Ressalva:** nos 150 de afinação, a pp8 foi escolhida a olhar para os erros contra o gold, e o x4 + pp8 acerta lá 99% nos dois campos [M]. Os labels do professor nesses itens são quase o gold, e isso favorece o aluno.
- **Aluno:** embeddings do nome e do texto que o Gemini lê (até 12 000 caracteres), em pedaços de 300 palavras (os dois modelos leem 512 tokens), com a média dos pedaços; regressão logística do scikit-learn com a regularização por omissão e pesos equilibrados (o professor só dá 12 `is_hackathon = false` em 346 [M]). Sem afinação de hiperparâmetros: não há dados para a validar.
- **Campos:** `is_hackathon` (true/false; o null do professor, 1 item, não treina) e `open_to_portugal` (true/false/null; o null é uma classe, "o texto não diz").
- **Curva (D35):** 100, 250… e "todos" (~277 por parte), com 5 sementes (mudam as partes e as subamostras). Por ponto: o F1 macro nas classes do gold, a média das sementes, o IC de 95% por bootstrap dos itens (2 000 reamostragens), a exatidão e o F1 contra o professor (fidelidade). A regra de paragem da D35 não chega a atuar: acabam os itens.
- **Modelo de embeddings:** o e5-small contra o bge-small; escolhe-se o de maior F1 contra o **professor** no ponto "todos" (média dos dois campos), sem olhar para o gold. O outro reporta-se como comparação.
- **Comparações, nos mesmos 346 itens:** as regras das Fases 1–2, o professor (x4 e x4 + pp8) e o aluno treinado com o x4 sem camada. E uma secundária: treino com o professor nos 150 de afinação (quase todos do Unstop) e teste nos 196 do teste 2 (quase todos do Luma), para ver o que acontece quando as fontes mudam.
- **Latência:** ms por item, um de cada vez (embeddings + 2 regressões), p50 e p95, em CPU (Intel Core Ultra 7 155H), mais o tempo de carregar o modelo.
- **Decisão pré-registada:** o aluno **não se adota** nesta medição, seja qual for o número: o professor não foi adotado e o desenho não é o da D35. O número decide outra coisa:
  - se o aluno ficar a ≤ 0,05 do F1 macro do x4 + pp8 nos dois campos, vale a pena rotular com o x4 os itens que entrarem depois de 13 dez (fora do gold), quando houver quota, e refazer a curva pela D35;
  - senão, a destilação fica parada até haver mais dados ou um professor adotado.
- **Resultado (13 dez, uma corrida, `out/ml-distill.md`, privado) [M]:**
  - **Modelo de embeddings:** o bge-small foi o escolhido, pela fidelidade ao professor (F1 macro contra o professor, média dos dois campos: 0,58 contra 0,56 do e5-small). No gold também fica à frente, mas a escolha não olhou para ele.
  - **Curva** (bge-small, F1 macro contra o gold, média das 5 sementes, IC de bootstrap):

| labels do professor | `is_hackathon` | `open_to_portugal` |
|---|---|---|
| 100 | 0,56 [0,49–0,65] | 0,47 [0,43–0,51] |
| 250 | 0,63 [0,52–0,74] | 0,49 [0,44–0,54] |
| todos (~276) | 0,65 [0,54–0,75] | 0,51 [0,45–0,56] |

  - A curva ainda sobe (`is_hackathon` +7 pontos de 100 para 250, +2 de 250 para 276). A regra de paragem da D35 não chega a atuar: **acabam os itens**.
  - **Comparação nos mesmos 346 itens** (F1 macro [IC] · exatidão):

| | `is_hackathon` | `open_to_portugal` |
|---|---|---|
| regras (Fases 1–2) | 0,49 [0,49–0,49] · 96% | 0,42 [0,36–0,47] · 81% |
| professor x4 | 0,84 [0,73–0,92] · 91% | 0,76 [0,69–0,82] · 83% |
| professor x4 + pp8 | **0,94** [0,85–1,00] · 99% | **0,92** [0,86–0,97] · 97% |
| aluno bge-small (todos) | 0,65 [0,54–0,75] · 95% | 0,51 [0,45–0,56] · 72% |
| aluno treinado com o x4 sem camada | 0,58 [0,50–0,67] · 90% | 0,42 [0,37–0,46] · 55% |

  - **O aluno fica muito longe do professor:** −0,29 em `is_hackathon` e −0,41 em `open_to_portugal`. Em `is_hackathon` acerta menos (95%) do que a regra "tudo é hackathon" (96%), mas apanha parte dos 13 que não são, e por isso o F1 macro sobe de 0,49 para 0,65. Em `open_to_portugal` a exatidão (72%) fica abaixo da das regras (81%).
  - **Quando as fontes mudam, piora muito:** treinado com o professor nos 150 de afinação (quase todos do Unstop) e testado nos 196 do teste 2 (quase todos do Luma), dá `is_hackathon` 0,45 · 76% e `open_to_portugal` 0,33 · 52%. O professor, nos mesmos 196, dá 0,90 · 98% e 0,75 · 94%.
  - **Um professor pior dá um aluno pior:** com o x4 sem a camada, o aluno perde 0,07 e 0,09.
  - Porquê, em hipótese [?]: há muito poucos exemplos das classes que interessam (12 "não é hackathon" e 16 "aberto a Portugal" no professor), e a elegibilidade está numa frase de um texto longo; a média dos embeddings dos pedaços dilui-a. Os embeddings captam o tema do evento, não as regras de quem pode entrar.
- **Latência (CPU, os dois campos, um item de cada vez) [M]:** bge-small p50 214 ms e p95 1 023 ms na corrida; numa 2.ª medição, com a máquina mais livre, p50 261 ms e p95 961 ms (`out/ml-distill-latencia.json`). O e5-small dá p50 271 ms e p95 818 ms. Quase tudo são os embeddings dos textos longos (até 8 pedaços); a regressão logística é desprezável. Em lote não ganha (195–293 ms por item no bge). É ~4 vezes menos do que o p95 do Gemini (3,8 s, D58), grátis e sem rede, mas **não são milissegundos**, que era o objetivo da T5. Carregar o modelo: 0,4–0,7 s (bge) e 4,9–8,2 s (e5).
- **Decisão (a pré-registada):** o aluno fica a mais de 0,05 do professor nos dois campos, por isso **a destilação fica parada** até haver mais dados ou um professor adotado. Não se adota nada; o ranking não muda.
- **O que mudaria isto:** a D35 só pode correr com labels fora do gold. Os itens novos que entram todos os dias (Fase 5) podem ser rotulados com o x4 quando houver quota, mas, ao ritmo atual, chegar aos 1 000 labels leva semanas [?]. Uma alternativa mais barata é dar ao aluno só as frases com palavras de elegibilidade, em vez do texto todo.

## D67. Concorrência prevista: histórico de eventos terminados e pré-registo do modelo (Fase 4, ponto 1; 13 dez 2026)

- **Pergunta:** o ranking (`rank-v2`) divide o prémio pelos inscritos, com chances iguais. Muitos inscritos nunca submetem. A Fase 4 quer prever as **submissões** a partir dos inscritos, com eventos já terminados, e daí tirar P(ganhar) ≈ nº de prémios ÷ submissões previstas.
- **O plano original não serve:** o backfill de ~4 000 hackathons do Devpost está fora, porque os termos do Devpost proíbem a recolha automática (TERMOS.md). Procurou-se nas fontes com ler = "permitido" ou "cinzento, a favor".

**O que cada fonte dá para eventos terminados (13 dez, pedidos HTTP com o User-Agent do projeto e ≥ 1,2 s entre pedidos) [M]:**

| Fonte | Ler (TERMOS) | Inscritos | Submissões | Eventos terminados | Usada |
|---|---|---|---|---|---|
| **Topcoder** | cinzento, a favor | `numOfRegistrants` | `numOfSubmitters` (pessoas) e `numOfSubmissions` | **34 017** `COMPLETED` (`X-Total`); 100 por página, 1,3–1,8 MB cada | **sim** |
| **Hackster** | cinzento, a favor | separador "Participants" | separador "Submissions" (projetos) | a lista só mostra 3 julgados e não há sitemap (404); `/contests/{id}` redireciona para a página, ids até ~554 | **sim** |
| Kaggle (API oficial) | cinzento, a favor | **não dá** | `teamCount` (equipas) | a lista tem as terminadas, mas só com uma contagem | não: falta o denominador |
| Zindi | **cinzento, contra** | `participations_count` | `leaderboard_participations_count` (no detalhe) | 519 fechadas (fixture gravada a 8 dez) | **não**: os termos apontam contra ("replicar"); é a melhor fonte de ML, decide o Miguel |
| Devfolio | cinzento, a favor | `participants_count` | ? | — | não: **HTTP 403 da Cloudflare** a 13 dez, também no endpoint do ingest (`filter=application_open`), com o cliente Go e com curl |
| DrivenData | **proibido** | — | — | — | nunca |
| Unstop, Luma | cinzento, a favor | Unstop: `registerCount` | ? | Unstop: 7 167 no total (8 dez) | não medidas hoje (outro agente usa esses hosts); o Luma não tem submissões |
| MLH, Hack Club, hackathonmaxxing, Técnico, dev.events | — | não | não | — | não: sem contagens |
| HackQuest | cinzento, a favor (uso pessoal) | ? | ? | 115 no sitemap | não: a fonte espera pelo OK do Miguel (T15) |
| Devpost | **proibido** | — | — | — | nunca (repo privado) |

- **Kaggle:** as chaves da resposta (`list_p1.json`, 13 dez) não têm inscritos ("entrants"); o `teamCount` deve contar as equipas que submeteram **[?]**, e nesse caso o `rank-v2` já divide pelos que competem.
- **Correção no cliente HTTP (`httpx`):** um redirect seguia logo, sem esperar pela vez do host, e sem passar pelo robots.txt. No Hackster, cada `/contests/{id}` dava 2 pedidos no mesmo instante. Agora o salto do redirect é um pedido como os outros (espera, robots, conta nas estatísticas), e um redirect para um caminho proibido não se repete. Com teste (`TestRedirectWaitsAndChecksRobots`).

**O backfill (Go):** a migração `0007_past_events.sql` cria a tabela `past_events` (só factos; ver BLUEPRINT), escrita por `radar backfill --source topcoder,hackster [--pages N] [--ids de-até]`. Upsert por `(source, source_id)` com `content_hash`; 0 eventos = erro, sem escrever (regra 5). Não escreve em `runs`. Fixtures reais cortadas (sem descrições nem nomes de vencedores) e testes em tabela sem rede.

**Pré-registo (escrito e posto no git antes de treinar e de ver qualquer resultado):**
- **Dados:** a tabela `past_events` da cópia `out/hist-d67.db`. Alvo = `submitters` se existir, senão `submissions`. Só eventos com `ends_at`.
- **Divisão temporal:** o corte é o quantil 80% do `ends_at` de todos os eventos. Teste = os que acabam depois do corte; treino = os outros. Dentro do treino, os últimos 20% (pelo `ends_at`) são a validação, para afinar e parar o treino; depois o modelo volta a treinar no treino todo.
- **Métrica:** MAE em submissões no teste, e o MAE relativo = Σ|erro| ÷ Σ submissões reais. Também por fonte.
- **Baselines (só com o treino):** **B1** = mediana da razão submissões ÷ inscritos, por fonte (a do plano); B2 = a mesma mediana por fonte e categoria (mais forte, informativa).
- **Candidato:** um LightGBM que prevê a razão com perda L1 e peso = inscritos (assim minimiza o MAE em submissões), com os atributos: log dos inscritos, fonte, categoria, `kind`, duração em dias, log do prémio em USD e nº de prémios. Um MLP pequeno em PyTorch com os mesmos atributos é **só informativo** (não pode ser escolhido depois de ver o teste).
- **Regra de ganho:** o LightGBM só conta como ganho se o MAE no teste for menor do que o da B1 **e** o IC 95% do bootstrap emparelhado (2 000 reamostragens, semente 67) da diferença MAE(LightGBM) − MAE(B1) ficar todo abaixo de 0. O teste usa-se uma vez.
- **Ranking:** só com ganho se propõe um `rank-v3`, num commit à parte. Sem ganho, regista-se o resultado e o ranking não muda.

**O backfill (13 dez, na cópia `out/hist-d67.db`, feita da `out/kaggle-ingest.db`) [M]:**

| Corrida | Pedidos | Duração | p50 / p95 | Eventos | Novos / mudados / iguais | Fora | Falhas |
|---|---|---|---|---|---|---|---|
| Topcoder, 20 páginas | 21 | 34 s | 1,5 s / 2,6 s | 1 991 (jul 2021 – dez 2026) | 1 991 / 0 / 0 | 7 nomes de teste, 2 sem inscritos | 0 |
| Topcoder, 2.ª corrida | 21 | 35 s | 1,5 s / 2,5 s | 1 991 | **0 / 0 / 1 991** | igual | 0 |
| Hackster, ids 1–560, 1 pedido/s | 968 | 25 min 26 s | 0,2 s / 1,5 s | 109 | 109 / 0 / 0 | 281 ids com 404, 23 rascunhos, 11 sem inscritos, 6 sem o separador Submissions, 5 por acabar | **121 ids com 429** depois dos 2 retries, 4 páginas sem o `ContestBriefPage` |
| Hackster, os 121 ids, 1 min depois | 3 | — | — | 0 | — | — | o próprio robots.txt deu 429, por isso tudo ficou proibido (RFC 9309) e a guarda de 0 eventos não escreveu nada |
| Hackster, os 121 ids, 10 min depois, 1 pedido a cada 3 s | 168 | 8 min 21 s | 0,3 s / 3,6 s | 30 | 30 / 0 / 0 | 75 com 404, 7 rascunhos, 6 sem Submissions | **0 × 429**, 3 sem o `ContestBriefPage` |
| Hackster, 2.ª corrida nos ids 500–554 (3 s) | 76 | 3 min 45 s | 0,3 s / 3,4 s | 6 | **0 / 0 / 6** | 35 com 404, 5 rascunhos, 5 por acabar, 4 sem Submissions | 0 |

- **No total: 2 130 eventos** (Topcoder 1 991, Hackster 139 de dez 2015 a dez 2026). As 7 páginas sem `ContestBriefPage` (ids 99, 373, 412, 415, 461, 468 e 556) contam como falhas e ficaram de fora; não se abriram para ver porquê **[?]**.

**A medição única (pré-registada acima; código no commit `553a372`, corrida a 13 dez) [M]:**
- Corte `2023-06-30T08:55:53Z`. Treino 1 704 (Hackster 119, Topcoder 1 585); teste 426 (Hackster 20, Topcoder 406).

| Modelo | MAE | MAE relativo | Hackster (n = 20) | Topcoder (n = 406) |
|---|---|---|---|---|
| B1: mediana da razão por fonte | 11,26 | 72,4% | 67,70 (87%) | 8,48 (68%) |
| B2: mediana por fonte e categoria | 11,83 | 76,1% | 67,70 (87%) | 9,08 (73%) |
| **LightGBM (candidato)** | **8,60** | **55,3%** | 35,69 (46%) | 7,27 (58%) |
| MLP (informativo) | 8,44 | 54,3% | 33,09 (42%) | 7,22 (58%) |

- **LightGBM − B1 = −2,66 submissões, IC 95% [−5,25; −0,72]: passa a regra de ganho.** Contra a B2: −3,23 [−6,46; −0,49].
- B2 − B1 = +0,57 [−0,87; +2,24]: a mediana por categoria **não** é melhor do que a por fonte fora do tempo do treino.
- Escolhido na validação: 31 folhas e 39 árvores (MAE de validação 2,86). O MLP parou às 78 épocas; fica só como informação, como o pré-registo dizia.
- Razões da B1 no treino: Hackster 0,107, Topcoder 0,188.

**Como ler:**
- O ganho é real, mas o modelo continua a errar muito: o MAE relativo de 55% quer dizer que erra, em média, metade das submissões reais. É melhor do que a mediana, não é uma previsão precisa.
- O Hackster tem só 20 eventos no teste. A melhoria lá (87% → 46%) é grande, mas com esse n não se separa por fonte com confiança **[?]**.
- **O que o modelo aprendeu:** o modelo final volta a treinar com os 2 130 eventos (o mesmo procedimento: validação nos últimos 20%): 15 folhas, 72 árvores. Importância por ganho: log dos inscritos 0,69, duração 0,19, categoria 0,05, prémio 0,05, nº de prémios 0,02, `kind` 0,01, **fonte 0,00**. A razão prevista desce com o tamanho: ~0,26 com 30–100 inscritos, ~0,18 com 300, ~0,11 com 1 000 e ~0,06 com 10 000 (de 2 a 30 dias). Bate com o exemplo do Devpost medido a 8 dez (~8% com 29 839 participantes, FONTES.md).
- **Competições de ML:** as 103 do histórico (Topcoder Data Science) têm a razão mediana 0,336, com 17 a 1 709 inscritos (mediana 109). O Zindi, nas fixtures de 8 dez (9 competições abertas com submissões), tem 0,13–0,58, mediana 0,38, e ~0,5 nas que acabavam a 13–14 dez. As árvores dariam ~0,12 a esses tamanhos: o efeito do tamanho aprendido nos hackathons **não passa** para as competições de ML com leaderboard.
- **Exportação:** as árvores vão para `py/radar/ml/concurrency_model.json` (181 KB, só estatísticas: nenhum nome, URL nem contagem de um evento) e avaliam-se em Python puro, sem o LightGBM. Diferença máxima para o LightGBM nos 2 130 eventos: 1,7 × 10⁻¹⁶.

**rank-v3, proposto num commit à parte e adotado pelo Miguel a 13 dez [C]:** só porque o LightGBM passou a regra de ganho. O Miguel aceitou também o modelo (`concurrency_model.json`, só agregados) no repo público.
- **Fórmula:** score = prémio em EUR ÷ **submissões previstas** ÷ horas × fator CV × fator prazo. Submissões previstas = razão × inscritos (com o mínimo de 30, como antes) e nunca menos de 1. P(ganhar algum prémio) ≈ nº de prémios ÷ submissões previstas (`p_win`), ao lado do `p_any` antigo.
- **De onde vem a razão:**
  - hackathons de fontes que contam pessoas: as árvores exportadas, avaliadas em Python puro (o daily e o CI não instalam o grupo `ml`);
  - competições de ML dessas fontes (hoje, o Zindi): a mediana das 103 competições de ML do histórico, 0,336, porque as árvores dariam ~0,12 e o Zindi mostra ~0,38;
  - fontes que contam equipas (o Kaggle): não muda. Assume-se que o `teamCount` conta só as equipas no leaderboard, ou seja, quem submeteu **[?]**.
- **Sem o modelo no `Context`, o ranking é o rank-v2** (é assim que correm os testes antigos). O CLI carrega `py/radar/ml/concurrency_model.json`; o nome do modelo nas `predictions` passa a `rank-v3/…`.
- **Efeito na cópia da base (`out/hist-d67.db`, perfil pessoal, 13 dez 15:00) [M]:**

| | rank-v2 | rank-v3 |
|---|---|---|
| Abertos com posição | 111 | 111 |
| Lugares do Kaggle (as 8 com prémio) | 1, 4, 9, 27, 28, 29, 31, 32 | 1, 18, 22, 38, 40, 41, 42, 43 |
| Lugares do Zindi (10) | 2, 5, 8, 10, 14, 16, 22, 23, 30, 33 | 8, 10, 13, 15, 17, 20, 27, 28, 32, 34 |
| Top 10 / top 3 em comum | — | 6 de 10 / 2 de 3 |
| Razão prevista nos 90 itens com o modelo | — | 0,047 a 0,279 (mediana 0,148) |

  - Sobem os concursos do Hackster e os hackathons grandes do Unstop (ex.: 629 inscritos → ~41 submissões previstas). O 1.º continua a ser o "Physical Engineering's Last Exam" do Kaggle ($400 000), que já dividia por equipas.
- **Limites [?]:**
  - o histórico só tem concursos online do Topcoder e do Hackster; nos presenciais (Luma, Devfolio, Unstop offline) a razão real pode ser outra;
  - os inscritos dos eventos abertos são os de hoje, não os do fim (o mesmo problema do rank-v2);
  - o Kaggle muda muito de lugar só por causa da hipótese sobre o `teamCount`; se as equipas contarem também quem não submeteu, o rank-v3 castiga o Kaggle de mais;
  - o README ainda descreve a fórmula do rank-v2 (não se mexeu nele nesta tarefa).
- **Decide o Miguel:** adotar o rank-v3 (merge do commit) ou ficar no rank-v2.

## D68. T11: prompt x5 com trilhas e a camada pp9, o candidato para o teste 3 (13 dez 2026)

- **Contexto:** o x4 + pp8 falhou a D30 no teste 2 (`eligibility` 84%, Wilson 78%; D58). O teste 2 está gasto e passa a ser afinação: são **346 itens de afinação** (os 150 antigos e os 196 do teste 2). O x5 afina-se só nesses; a medição de adoção precisa de um teste 3 novo e de um pré-registo (abaixo, em rascunho).
- **Os erros do x4 + pp8 nos 346 (vistos um a um) [M]:** 43 itens com a `eligibility` errada (12 nos 150, 31 nos 196), com 44 subcampos errados. **32 são `students_ok` e 12 são `open_to_portugal`**; `min_age` e `partners_only`, 0.
  - `students_ok = true` onde o gold tem `null` (21): listas de profissões ou papéis sem estudantes ("Robotics researchers, engineers and builders with real experience", "AI engineers, backend and data engineers…", "best builders + founders in Europe", 3 vezes), frases do processo ("Spots are limited, and all builder applications are subject to approval") e frases de outro subcampo ("Online, Worldwide | Solo or Teams", "across India").
  - `students_ok = null` onde o gold tem `true` (10): "Anyone building with AI", "Anyone curious about…", "Whether you're a newbie or a pro", "No prior coding experience required", "inter-college teams allowed", "colleges outside Pune", "student organizations". E 1 `null` contra `false` ("1–5 years of professional software development experience").
  - **A causa comum:** a `eligibility` tem uma só citação. O modelo cita a frase do Portugal (o valor mais restritivo, pela regra do guia) e decide o estudante por outra frase, ou por nenhuma; a camada não tem como verificar o `students_ok`. Dos 239 `students_ok = true` certos, 48 têm uma citação sem estudantes nem "todos" (22 deles com "What happens when curious minds… from across India"). Por isso uma regra sobre a citação partilhada estraga mais do que corrige (medido abaixo, x4 + pp9).
  - `open_to_portugal = null` onde o gold tem `false` (7): 6 restrições por **instituição ou cidade** que a `open_pt_false_needs_place` da pp8 apaga porque não têm país nem estado ("open to all Stanford community", "The event is open to everyone at ETH", "Open to all Jimma University students", "Any high school student in the Bay Area", "engineers at Stanford and Berkeley", "active chicago creator"), e 1 citação da frase errada.
  - `open_to_portugal = null` onde o gold tem `true` (4): "from anywhere" ou "worldwide" numa frase que não é a citada, e "the 8th Global AI Hackathon". E 1 `true` contra `false`: "developers from around the world" ganhou a "This session is for developers based in Bangalore".
  - **Rótulos que se contradizem** (não se corrigem; ficam como ruído): a mesma frase "Whether you're a seasoned pro, aspiring entrepreneur, or a passionate hobbyist" tem `students_ok` `true` num item e `null` noutro; "Open to all UC Berkeley students" é `null` (decisão do Miguel na D58) e "open to all Stanford community" é `false`; "first-timers are very welcome" (Nova AI Night) e "rookie … or a seasoned player" (Diversion) são `null` nos 150, marcados antes de o Miguel decidir "todos os níveis → `true`" na D58.
- **O que muda no x5** (`py/radar/enrich/llm.py`, `PROMPT_VERSION = "x5"`; o x4 fica em `SYSTEM_PROMPT_X4`):
  1. **`eligibility.students_quote`** (esquema): a prova própria de `students_ok`. A `quote` passa a ser só a frase do `open_to_portugal` (ou, se este for `null`, a do `partners_only` ou do `min_age`). O verificador vê as duas à parte: uma `students_quote` inventada só apaga o `students_ok`; uma `quote` inventada apaga o resto. Sem `students_quote` (x1–x4 e o gold), tudo fica como antes **[C]**.
  2. **Regra 5 (`students_ok`):** os exemplos de "todos os níveis" da D58 ("whether you're a newbie or a pro", "no experience needed") e, como `null`, as listas de profissões sem estudantes nem "todos" e as frases sobre o processo.
  3. **Regra 4 (`open_to_portugal`):** `false` também por instituição ou cidade numa regra de quem pode participar (os exemplos são as decisões do Miguel na D58: Stanford, ETH, Bangalore, Chicago); a regra manda sobre uma frase de apresentação; `true` com "join online from anywhere", "from any country" e "the 8th Global AI Hackathon"; `null` com o público que costuma vir.
  4. **Regra 3 (`is_hackathon`):** a citação vem sempre do texto, nunca do nome (o x4 citava o nome em 8 itens; D57).
  5. **Regra 14 (trilhas):** `tracks.items[]`, cada uma com `name`, `team_min`, `team_max`, `hours`, `format`, `what` e `quote` (a linha que apresenta a trilha). Só com ≥ 2 modos de participar com regras próprias; temas, rondas e o público não contam. O verificador exige a citação e o nome no texto.
  - Tudo o resto (regras 1, 2, 6–13) é igual ao x4. O esquema que vai no pedido cresceu de 8 213 para 10 455 caracteres e o prompt de sistema de 4 797 para 7 162.
- **pp9 = pp8 com 3 regras trocadas e 3 novas** (`RULESETS["pp9"]`, `py/radar/enrich/postprocess.py`):
  - `open_pt_false_needs_place_v2` (em vez da v1): o lugar também pode ser uma instituição ou uma cidade com nome próprio ("at ETH", "based in Bangalore", "Jimma University students", "Stanford community"; "All students" e "Undergraduate students" não contam), e há mais formas de dizer quem pode participar ("This session is for", "Who this is for", "any … student"). Continua a pedir frase de elegibilidade **e** lugar: "Telos Hacks is a hackathon for high school students across the Bay Area" (apresentação) fica `null`;
  - `hack_in_name_v2` e `hack_in_name_fills_null_v2` (em vez das v1): buildathon, datathon, makeathon e game jam no nome contam como "hack", como diz a regra 1 do guia (a v1 só via "hack");
  - `students_true_needs_cue`: `students_ok = true` só fica se a `students_quote` (ou, sem ela, a `quote`) tiver estudantes (em várias línguas), "todos" ("anyone", "everyone", "open to all", "herkes", "todos"…) ou todos os níveis; senão, `null`;
  - `open_pt_true_finds_world_quote`: um `true` cuja citação não prova a abertura ao mundo (o modelo citou a frase do estudante) vai buscar a prova à 1.ª frase do texto que diz quem pode participar e é aberta ao mundo ("open to hackers, students and professionals worldwide", "build along with us from anywhere"). Sem essa frase, a `open_pt_true_needs_world` apaga o `true`, como antes;
  - `tracks_need_distinct_rules`: tira o público e quem não compete ("Audience", "Spectator", "Volunteer", mentores, júri) e deixa as trilhas só se sobrarem ≥ 2 com regras diferentes (equipa, horas ou formato). Temas com as mesmas regras ("Track 1/2/3", 1–3 pessoas, 24 h) e uma trilha sozinha ficam vazios.
- **Extração x5 nos 346 [M]:** 346 de 346 itens, 0 inválidas, 2 erros de rede ou do servidor (um deles um timeout de 60 s), repetidos na corrida seguinte, e uma 2.ª corrida com **0 chamadas** nas duas bases. A quota grátis não acabou: foram 348 chamadas hoje, além das 40 de manhã. **Faltam 0 itens.** Custo: 2 338 407 tokens de entrada e 225 529 de saída, 6 758 e 652 por item (o x4 nos mesmos itens: 5 300 e 594), 0 €. Citações válidas 98,2% (2 557 de 2 604; x4: 96,8%), p95 3 971 ms (x4: 3 577 ms). Bases: `out/x5-fase3.db` e `out/x5-novas.db` (cópias; privadas). Os 11 primeiros itens foram um piloto, escolhido sobretudo entre os erros do x4 (o Nova AI Night incluído), com o mesmo prompt: o x5 não mudou depois do piloto.
- **Medição de afinação: x5 + pp9 contra x4 + pp8, nos mesmos 346 itens [M]** (`out/x5-medicao-afinacao.md`, `out/x5-bakeoff-150.md`, `out/x5-bakeoff-teste2.md`; 0 chamadas). **Não é uma medição de adoção:** as regras e os exemplos do x5 saíram destes itens, por isso os números são otimistas por construção.

| Campo (346 itens) | x4 + pp8 | x5 | x5 + pp8 | **x5 + pp9** | x4 + pp9 |
|---|---|---|---|---|---|
| `is_hackathon` ⭐ | 99% [97–100] | 93% | 99% | **99% [97–100]** | 99% |
| `eligibility` ⭐ | 88% [84–91] | 70% | 90% | **94% [91–96]** | 82% |
| `open_to_portugal` | 97% | 74% | 96% | **98%** | 97% |
| `students_ok` | 91% | 94% | 94% | **96%** | 84% |
| `format` | 91% | 85% | 92% | **92%** | 91% |

  - Por conjunto, `eligibility`: nos 150, 92% → **95% [90–97]**; nos 196 do teste 2, 84% → **93% [88–96]** (o número que falhou a D58, agora em itens de afinação). `is_hackathon`: 99% e 99%.
  - **Ganho pareado** na `eligibility` (bootstrap, 2 000 reamostragens): **+6,1 pp [+2,6; +9,5]**, 31 itens ganhos e 10 perdidos. Em `is_hackathon`: +0,3 pp [−0,6; +1,4], 2 ganhos e 1 perdido ("DATAFORGE … AI/ML innovation challenge", que o x5 deu como competição).
  - **O que deu o ganho:** o x5 sozinho é pior (70%) porque segue o prompt e decide mais (`open_to_portugal` decide em 55% dos itens dos 150, contra 46% do x4). As regras da camada sobre a citação do Portugal (`open_pt_false_needs_place_v2` +36 e `open_pt_true_needs_world` +39, cada uma sozinha) funcionam melhor no x5, porque a `quote` passou a ser só a do Portugal. A `students_true_needs_cue` dá **+5** no `students_ok` e +2 na `eligibility` no x5 (11 itens certos, 6 errados; 17 mudados), e **estraga no x4** (x4 + pp9: `students_ok` 91% → 84%, `eligibility` 88% → 82%), porque no x4 a citação é partilhada. É a prova de que a `students_quote` é que permite a regra.
  - **Ablação da pp9 no x5** (cada regra sozinha; itens mudados → ganho): `hack_in_name_fills_null_v2` 15 → +15 em `is_hackathon`; `hack_in_name_v2` 5 → +5; `format_from_platform` 18 → +18 em `format`; `format_entry_round_remote_v2` 7 → +7; `open_pt_true_finds_world_quote` 2 itens (só troca a citação; junta com a `open_pt_true_needs_world` dá +2: "NullOrigin … worldwide" e "Mission Control … from anywhere"); `tracks_need_distinct_rules` 27; as regras dos patrocinadores e das horas como na pp8.
  - **Trocas (só medíveis nos 150, que têm os outros campos):** o x5 + pp9 ganha em `how_it_works` (88% → 99%), `sponsors` (87% → 90%) e `team` (99% → 100%), e perde em `format` (94% → 90%), `hours` (86% → 82%), `trains_models` (77% → 73%), `platform` (95% → 92%) e `prizes` (95% → 93%). Nos 196, o `format` sobe (88% → 94%). As perdas de `format` nos 150 são o x5 a dar "hybrid" a "Online screening + offline final" (o guia diz remote) em 2–3 itens; não se mexeu.
  - **O que sobra (23 itens errados na `eligibility`, 24 subcampos):** `students_ok` 16 (13 `null` contra `true` do gold, quase todos "todos os níveis" ou "evento universitário" que o Miguel marcou `true` na D58 com frases sem estudantes: "open to all Stanford community", "young creators aged 10–18", "All guests must be 18+"; 3 `true` contra `null`: Diversion e Nova AI Night, os rótulos antigos acima, e 1 Innovashtra); `open_to_portugal` 7 (2 citações da frase errada que a camada apaga, "Open to all UC Berkeley students", "active chicago creator" e "engineers at Stanford and Berkeley" sem frase de elegibilidade, "Galuxium … the global arena" e 1 `false` a mais); `min_age` 1 ("Mezunlar ve 18 yaş üzerindeki herkes", que também aceita alunos do secundário).
- **Testado e rejeitado:**
  - `open_pt_false_finds_rule_quote` (um `false` com a citação errada vai buscar a prova a uma frase do texto): **−5 no x5 e −25 no x4**. Corrige o Skill Hackathon e o Bitathon, mas "Welcome to Innovashtra 2027, a national-level … hackathon" passa como frase de elegibilidade com lugar ("welcome" + "national"), e os 23 Innovashtra passavam a `false`. Saiu do código.
  - A `students_true_needs_cue` sem a `students_quote` (o x4 com a pp8 e esta regra): **−22** na `eligibility` e −23 no `students_ok`.
  - A 1.ª versão da `students_true_needs_cue` estragava mais do que corrigia nos 202 itens já extraídos nessa altura (6 certos, 8 errados). A lista de pistas cresceu com "first-time", "your (very) first", "first hackathon", "budding", "not technical", "for all" e "high schoolers", vistas nesses erros: são frases de "todos os níveis" do guia, mas foram acrescentadas a olhar para estes itens. Com a lista final, 11 certos e 6 errados nos 346.
- **Trilhas [M]:** o x5 deu trilhas em 28 dos 346 itens (2 com uma só, 8 com duas, 18 com três ou mais). Depois da pp9 fica **1**: o Nova AI Night, com Builder (1–4 pessoas, 10 h, presencial) e Hacker (1–3, 3 h). Li as outras 27 uma a uma: 22 são temas ou desafios com as mesmas regras ("Healthcare & MedTech", "Track 1: Foundational", "Web2/Web3"), 1 é "Hacker + Spectator + Volunteer", e 4 são casos de fronteira que a camada também tira por não terem regras diferentes no texto: "Novice/Expert", "write a short research paper / build an open-science project", "Main Track / VR Track" (2–4 pessoas nas duas) e o "remote track" do Mission Control, onde o modelo só deu a trilha remota (devia ter dado também a presencial). **Precisão das trilhas que ficam: 1 de 1; a revocação não se mede sem gold [?]** (pelo menos o Mission Control falha).
  - **Sheet [M]:** um dry-run numa cópia da base com o x5 + pp9 pré-adotado (`RADAR_ADOPTED`, sem mexer no `adopted.json`) e o perfil pessoal deu duas linhas para o Nova AI Night: "Nova AI Night: Build & Break — Builder" (~10 h, 1–4) e "— Hacker" (~3 h, 1–3, link `…/w3g9utv9#trilha-hacker`), ambas "Não vais (MAP 14 dez)". Os testes cobrem a atualização no sítio (a linha que já existia fica com a 1.ª trilha e com U/V), as linhas órfãs e a decisão juntada por evento **[C]**.
- **Decisão:** o candidato para o teste 3 é **x5 + pp9**. `PROMPT_VERSION = "x5"`, `PP_VERSION = "pp9"`, e o `finalize` usa-os por omissão. **Nada adotado:** o `adopted.json` não mudou e não se correu `finalize --write`. **Ressalva:** 94% em itens de afinação não garante 90% num teste novo (o x4 + pp8 deu 92% nos 150 de afinação e 84% no teste 2). O Wilson inferior de 91% nos 346 é otimista; a margem real é pequena.
- **Pré-registo do teste 3 (rascunho; o agente principal faz o commit antes de construir o teste 3):**
  - **Candidato:** Gemini `gemini-3.5-flash-lite`, prompt **x5** (`SYSTEM_PROMPT` e o esquema com `PROMPT_VERSION = "x5"`) e camada **pp9** (`RULESETS["pp9"]`), tal como estão no commit deste pré-registo, offline (0 chamadas na medição). As extrações x5 dos 346 itens de afinação já existem; as do teste 3 fazem-se com o mesmo código. Nada muda no prompt, no esquema nem na camada depois deste commit.
  - **Itens (o teste 3):** todos os eventos com texto de um ingest feito depois de 13 dez que não estão no gold (os 346), por ordem de chave, sem sorteio (`radar-py new-test`). Mínimo de 100. Só sai um item por uma razão mecânica (uma citação de um juiz que não se encontra no texto, mesmo depois de lhe pedir a correção), e conta-se.
  - **Guia:** o v3.1 mais a secção v3.2 (D68), se o Miguel a aprovar antes de os juízes começarem; senão, o v3.1, e regista-se que o x5 tem exemplos que o guia não tem.
  - **Juízes e rótulo final:** como na D58 (Opus 5.5 com esforço máximo e Sonnet 5.5, às cegas, lotes com ids opacos, o mesmo `docs/PROMPT_JUIZES.md` com a pasta do teste 3; desacordos decididos pelo Miguel por pergunta; sem resposta, decide o Opus). Os mesmos campos da D58 (`is_hackathon`, `eligibility` com os 4 subcampos e `restricted_to`, `format`). As trilhas não se marcam no teste 3 e não contam para a D30.
  - **Extração:** x5 só nos itens do teste 3 (`radar-py extract --ids`), repetida até 0 chamadas, antes da medição.
  - **A medição (uma só):** `finalize --split test3 --write --count-validated` com o x5 + pp9, contra o teste 3. Regra: **a D30 tal como está** (`is_hackathon` e `eligibility` com exatidão ≥ 90% e Wilson inferior ≥ 80%; citações válidas ≥ 95%; inválidas ≤ 5%; p95 ≤ 15 s; cobertura ≥ 95%; para o mínimo de 100, contam os itens marcados pelos dois juízes com os desacordos decididos pelo Miguel, como na D54/D58). A `eligibility` continua a exigir os 4 subcampos certos.
  - **Se passar:** o `adopted.json` fica com gemini, x5 e pp9, e o ranking, a página e a Sheet (com as trilhas) passam a usar as extrações. **Se falhar:** regista-se o número tal como sair, nada se adota e o teste 3 fica gasto.
  - **Falta no código para isto** (não feito aqui, para não chocar com o agente principal): o `--split test3` no `bakeoff`, no `finalize`, no `review` e no `judges-merge` (hoje só há `test2`), e o `--split all` tem de passar a excluir também o `test3`.

## D69. O filtro "é um hackathon?" passa a ver "hack"/"hacks" e "-thon" no nome (13 dez 2026)

- **Decisão do Miguel (13 dez), depois da D63:** alargar o filtro do Go (`extract.LooksLikeHackathon`), que perdia ~6% dos hackathons (20 dos 139 rejeitados).
- **O que muda:** no **nome** do evento (o 1.º texto que cada fonte passa ao filtro) contam também:
  - "hack" ou "hacks" como palavra ("Mango Hacks", "Open Hack", "Hack Michigan"), mas não "hacker", "hacked" nem "hackney";
  - as palavras acabadas em "-thon"/"-thons", com os hífens ("Scetathon", "IP-A-THON", "Build-a-Thon", "Ralphthon"), exceto "python", "marathon" e "telethon".
  - A lista de termos antiga continua a valer no nome e na descrição. As fontes que usam o filtro são o Luma, o Unstop, o dev.events, o hackathonmaxxing e o Técnico.
- **Porquê só no nome (medido nos 139 rejeitados da D63, com os rótulos dos juízes) [M]:**

| variante | entram | hackathons recuperados (de 20) | falsos |
|---|---|---|---|
| "hack(s)" no nome | 8 | 7 | 1 |
| "hack(s)" no nome e no texto | 14 | 7 | 7 |
| "-thon" no nome | 8 | 6 | 2 |
| "-thon" no nome e no texto | 9 | 6 | 3 |
| **as duas, só no nome (escolhida)** | **16** | **13** | **3** |
| as duas, no nome e no texto | 23 | 13 | 10 |

  - Na descrição, as regras novas não recuperam nenhum hackathon a mais e trazem falsos ("Everybody's Getting Hacked", "life hacks", workshops com "hack" no texto). Os 3 falsos da escolhida são o "Hacks/Hackers AI x Journalism Summit", o "Breakathon" e o "Codathon".
  - **Ressalva:** a regra foi escolhida a olhar para estes 139, por isso os 13/20 são otimistas. A revocação nova mede-se com os rejeitados de corridas futuras (a tabela `rejected` continua a guardá-los).
- **Efeito esperado:** os aceites crescem ~16 itens por corrida no Luma e no Unstop, dos quais ~13 são hackathons; os outros 7 de 20 continuam a escapar (desafios de construir sem a palavra, regra 3). Os testes do Go (fixtures) não mudaram de resultado.

## D70. Pré-registo: o teste 3 e a medição única do x5 + pp9 (13 dez 2026)

- **Escrito e posto no git antes** do ingest de onde saem os itens, antes de os juízes os verem e antes de extrair o x5 neles. Fecha o rascunho do fim da D68, com as decisões que o Miguel tomou a 13 dez.
- **Candidato:** Gemini `gemini-3.5-flash-lite`, prompt **x5** e camada **pp9**, tal como estão neste commit (`py/radar/enrich/`: `PROMPT_VERSION = "x5"`, `PP_VERSION = "pp9"`). Depois deste commit, nada muda no prompt, no esquema nem na camada até à medição. O código que falta para o `--split test3` (D68) é só canalização: não pode tocar em `py/radar/enrich/`, e confirma-se pelo diff antes do merge.
- **Itens (o teste 3):** todos os eventos com texto da base `out/teste3.db`, cópia da `out/rej-ingest.db` com um ingest de todas as fontes feito a 13 dez à noite, já com o filtro da D69, que **não estão no gold** (os 346). Entram por ordem de chave, sem sorteio (`radar-py new-test`). Mínimo de 100; se houver menos, junta-se o ingest do dia seguinte, sem tirar nenhum. Só sai um item por razão mecânica (uma citação de um juiz que não se encontra no texto, mesmo depois de lhe pedir a correção), e conta-se.
- **Guia:** o v3.1 **mais a v3.2, aprovada pelo Miguel a 13 dez** (exemplos das decisões da D58 e a regra das trilhas). Decidido também: uma instituição na regra de quem pode participar dá `open_to_portugal = false` (o UC Berkeley e o IIT Patna mudaram no gold de afinação, de `null` para `false`).
- **Juízes e rótulo final:** como na D58: o Opus 5.5 com esforço máximo e o Sonnet 5.5, às cegas, com lotes de ids opacos. Marcam os mesmos campos (`is_hackathon` value e kind; `eligibility` com os 4 subcampos e `restricted_to`; `format` value e location). As trilhas não se marcam e não contam. Os desacordos decide-os o Miguel por pergunta; sem resposta, decide o Opus. O gold recebe os itens com `split = "test3"` e `adjudicated_by = "juizes-d70:opus+sonnet"` (mais `+miguel` ou `+opus-desempata`).
- **Fiabilidade:** Opus × Sonnet nos 4 campos da D52 (kappa, ou AC1 se uma categoria passar dos 85%), alvo ≥ 0,8; um campo abaixo do alvo reporta-se como "guia pouco fiável nesse campo".
- **Extração:** x5 só nos itens do teste 3 (`radar-py extract --ids`), repetida até 0 chamadas, antes da medição. Se a quota grátis acabar, continua no dia seguinte.
- **A medição (uma só):** `radar-py finalize --split test3 --write --count-validated`, com o x5 + pp9, offline, contra o teste 3. Regra: **a D30 tal como está** (`is_hackathon` e `eligibility` com exatidão ≥ 90% e Wilson inferior ≥ 80%; citações válidas ≥ 95%; inválidas ≤ 5%; p95 ≤ 15 s; cobertura ≥ 95%; para o mínimo de 100, contam os itens marcados pelos dois juízes com os desacordos decididos pelo Miguel). A `eligibility` só conta certa com os 4 subcampos certos.
- **Se passar:** o `adopted.json` fica com gemini, x5 e pp9, e o ranking, a página e a Sheet (com as trilhas) passam a usar as extrações. **Se falhar:** regista-se o número tal como sair, nada se adota e o teste 3 fica gasto; não se afina nada a olhar para ele.
- **Construído a 16 dez [M]:** com os ingests de 13, 15 e 16 dez na `out/teste3.db`, há **136 eventos com texto fora do gold** (Luma 70, Unstop 66); entram todos, sem sorteio, em 6 lotes de ids opacos (`t001`…`t136`), e a lista está em `dados/gold/teste3.txt`. O candidato não mudou desde este pré-registo: o `schema.py` e o `postprocess.py` estão iguais, e o prompt de sistema e a mensagem do x5 em `llm.py` têm o mesmo hash. Mantém-se o Flash-Lite com o x5 + pp9 (D76: fica no grátis; D77: o x6 e o x6b ficam parados). Os juízes começaram a marcar a 16 dez; a extração do x5 nos 136 espera pela quota de 17 dez.
- **Juízes do teste 3 (16 dez, 136 itens, guia v3 + v3.1 + v3.2) [M]:**

| Campo | acordo | kappa | AC1 | conta | ≥ 0,8 |
|---|---|---|---|---|---|
| `is_hackathon.value` | 135/136 (99%) | 0,97 | 0,99 | kappa | sim |
| `eligibility.students_ok` | 128/136 (94%) | 0,87 | 0,92 | kappa | sim |
| `eligibility.open_to_portugal` | 135/136 (99%) | 0,97 | 0,99 | kappa | sim |
| `format.value` | 127/136 (93%) | 0,89 | 0,92 | kappa | sim |
| `eligibility.min_age` / `partners_only` | 136/136 | — | — | acordo | — |

  - 0 citações inválidas. **19 desacordos em 18 itens**, decididos pelo Miguel em 7 perguntas (`dados/gold/decisoes_miguel_d70.json`, com o porquê de cada um):
    - `students_ok` (10): "todos os níveis" ("whether you're a seasoned hacker or someone ready to build their first big idea"), "pode participar sem saber programar", "não precisas de ser especialista", uma lista de papéis que acaba em "someone with an ambitious idea", e um workshop de um coletivo de estudantes numa universidade dão **true**.
    - `format` (8): uma seleção por resumo ou ideia na inscrição, antes de um hackathon presencial, é **triagem, não 1.ª ronda: in_person** (5 itens). "One night in Seattle" dá in_person; sem local nem modo, null (3).
    - `open_to_portugal` (1): "international-level hackathon" é apresentação; a elegibilidade não fala de países: null.
    - `is_hackathon` (1): o "Innov-AI-thon" ("coding challenge" em que se constrói e submete uma aplicação) é hackathon (regra 3).
  - **Gold:** 136 itens novos com `split = "test3"`; 797 campos com os juízes de acordo, 19 do Miguel, 0 desempates do Opus, 0 falhas. Cópia antes em `dados/gold/gold.antes-teste3.jsonl`.
  - **Ressalvas:** os dois juízes partilharam a pasta temporária da sessão (o Sonnet viu um script do outro a substituir o seu e mudou de pasta). As marcações ficaram em ficheiros separados, mas a ocultação foi parcial nesse ponto. Numa das perguntas, o texto dizia que o "Hack the Human" e o "Hack & Chill" não eram hackathons, o que não é verdade (os juízes marcaram-nos hackathon pela palavra); a pergunta era só sobre o formato, e a resposta não depende disso.

- **Resultado da medição única (17 dez, 11:41 UTC; `out/finalize-teste3.log`, privado) [M]:** extração x5 a 17 dez: 135 de 136 (um item do Unstop deu sempre 503, em mais de 20 tentativas; conta na cobertura).

| Campo (136 itens) | regras | Gemini x5 | **x5 + pp9** | D30 |
|---|---|---|---|---|
| `is_hackathon` | 85% | 88% | **92%** [86%–95%] | passa |
| `eligibility` | 33% | 73% | **85%** [78%–90%] | **falha**: < 90%, Wilson 78% < 80% |
| `open_to_portugal` | 84% | 78% | 96% | — |
| `students_ok` | 33% | 93% | 89% | — |
| `format` | 12% | 86% | 93% | — |
| citações válidas / inválidas | — | 98% / 0% | 98% / 0% | passa |
| p95 / cobertura | — | 6,3 s / 99% | 6,3 s / 99% | passa |

  - **Veredito: o x5 + pp9 não passa a D30.** Nada adotado; o teste 3 está gasto (`SPENT_TESTS`) e não se afina nada a olhar para ele.
  - **O padrão:** é a 2.ª vez que o mesmo acontece. Na afinação a `eligibility` dá 92–94%, e nos testes novos 84% (teste 2) e 85% (teste 3). A diferença de ~9 pp entre a afinação e os testes é o custo de afinar regras e prompts em poucas centenas de itens. A pp9 sobe a `eligibility` de 73% para 85% e o `open_to_portugal` de 78% para 96%, mas desce o `students_ok` de 93% para 89%.

## D71. Pré-registo: o histórico do Zindi no modelo de concorrência (13 dez 2026)

- **Contexto:** o modelo da D67 treinou só com o Topcoder e o Hackster, porque os termos do Zindi para ler são "cinzento, contra". O rank-v3 usa, nas competições de ML das fontes que contam pessoas (hoje, só o Zindi), a mediana 0,336 das 103 competições de ML do histórico (Topcoder Data Science), porque as árvores davam ~0,12.
- **Decisão do Miguel (13 dez):** "Usa, por minha conta." O Zindi entra no histórico **só para o modelo**. Nunca vai para a página pública (publicar continua "cinzento, contra").
- **Escrito e posto no git antes** do backfill do Zindi, antes de treinar e antes de ver qualquer resultado.

**O que se junta:**
- `radar backfill --source zindi`: a lista `api.zindi.world/v1/competitions?page=N&per_page=50` (todas as páginas) e, para cada competição terminada que passa os filtros, o detalhe `/v1/competitions/{id}`. O cliente `httpx` do projeto: no máximo 1 pedido/s, robots.txt, User-Agent do projeto, sem login nem cookies. Antes do backfill, mede-se a API com poucos pedidos.
- **Cada competição:**
  - `kind` = `ml_competition`;
  - `registrants` ← `participations_count`;
  - `submitters` ← `leaderboard_participations_count` (quem está no leaderboard, ou seja, quem submeteu; a medição da API confirma se conta pessoas ou equipas); `submissions` fica vazio;
  - prémio ← `reward` com `reward_type = prize`, com o mesmo parser do ingest; `prize_count` vazio (o ingest também não o tem);
  - datas ← `start_time` e `end_time`;
  - `category` vazio: o ranking não sabe o tipo das competições abertas, e o modelo tem de ver o mesmo grupo no treino e no ranking (`zindi/-`).
- **Ficam de fora:** as abertas, sem fim ou com o fim no futuro; as privadas (`is_access_restricted` ou `secret_code_required`); sem inscritos; sem `leaderboard_participations_count`.
- **Base:** `out/hist-d71.db`, cópia da `out/hist-d67.db` (Topcoder 1 991 e Hackster 139, sem mudanças). A 2.ª corrida do backfill tem de dar 0 mudanças.

**Divisão temporal:**
- O corte é o **mesmo da D67, `2023-06-30T08:55:53Z`**, fixo (não se recalcula o quantil com o Zindi). Treino = `ends_at` antes do corte; teste = a partir dele. A validação, dentro do treino, são os últimos 20% pelo `ends_at`, como na D67.
- **Porquê:** com o mesmo corte, o treino e o teste do Topcoder e do Hackster são os da D67. O modelo da D67 volta a treinar igual (o LightGBM é determinista), e a única diferença entre os dois modelos é o Zindi. Recalcular o quantil com o Zindi mudava o corte e, com ele, o modelo da D67.
- **Ressalva:** a parte Topcoder + Hackster do teste já foi usada uma vez (D67). O que é novo no teste é a parte do Zindi.
- Com menos de 30 competições do Zindi no treino ou no teste, não se mede e regista-se porquê.

**Os preditores (todos treinados só com o treino):**
- **R67 (o de hoje):** o rank-v3 tal como decide hoje. Nos hackathons, o LightGBM da D67, treinado de novo com o procedimento da D67 no treino **sem o Zindi**. Nas competições de ML, a mediana da razão das competições de ML do treino sem o Zindi (o equivalente dos 0,336 à data do corte).
- **R71 (candidato):** o LightGBM com o mesmo procedimento da D67 (atributos, perda L1, peso = inscritos, 7/15/31 folhas, paragem na validação, volta a treinar no treino todo), treinado no treino **com o Zindi** e usado em todos os eventos, também nas competições de ML.
- **B1 (baseline):** a mediana da razão por fonte, no treino com o Zindi. No Zindi, é a mediana do Zindi.
- **Informativo:** as árvores da D67 em tudo, incluindo as competições de ML. No Topcoder e no Hackster, serve também para confirmar que a D67 se reproduz: MAE 8,60 nos 426 eventos da D67, com 31 folhas e 39 árvores. Se não se reproduzir, para-se e regista-se.
- **Atributos:** os da D67. Muda uma coisa no `load_events`, antes de treinar: os prémios noutras moedas passam a USD com as taxas do BCE do `fx_rates.json`, as mesmas que o ranking usa. No Topcoder e no Hackster nada muda (só USD ou vazio).

**Métrica:**
- MAE em submissões (no Zindi, pessoas no leaderboard) e MAE relativo (Σ|erro| ÷ Σ real), no teste todo e por fonte.
- **Nota:** o Zindi tem centenas a milhares de inscritos por competição, por isso o MAE do teste todo pesa sobretudo o Zindi. É por isso que há a guarda dos hackathons (regra A).

**As regras** (bootstrap emparelhado, 2 000 reamostragens, semente 71, IC 95%):
- **A, o modelo:** a R71 substitui o modelo da D67 (`concurrency_model.json`) só se cumprir as duas condições:
  - MAE(R71) < MAE(R67) no teste todo, com o IC de MAE(R71) − MAE(R67) todo abaixo de 0;
  - na parte Topcoder + Hackster do teste, o IC da mesma diferença **não** fica todo acima de 0 (juntar o Zindi não pode piorar os hackathons).
- **B, a mediana das competições de ML (se a R71 não substituir):** nos eventos do Zindi do teste, compara-se a mediana do Zindi (B1) com a mediana de hoje (R67). Se MAE(B1) < MAE(R67), com o IC todo abaixo de 0, o rank-v3 passa a usar no Zindi a mediana do Zindi em todo o histórico, em vez dos 0,336. Senão, ficam os 0,336.
- **C, o Zindi (se a R71 substituir):** nos eventos do Zindi do teste, se a mediana do Zindi (B1) bater a R71 com o IC todo abaixo de 0, o rank-v3 usa no Zindi a mediana do Zindi e as árvores no resto. Senão, usa as árvores também no Zindi.

**O que muda no rank-v3 em cada caso:**

| Caso | `concurrency_model.json` | Zindi no rank-v3 |
|---|---|---|
| A, sem C | o modelo final da R71, treinado com o histórico todo (Zindi incluído), com o procedimento da D67 | as árvores, como os hackathons |
| A e C | o modelo final da R71 | a mediana do Zindi em todo o histórico |
| B, sem A | as árvores da D67 ficam iguais; o JSON ganha a mediana do Zindi por fonte | a mediana do Zindi em todo o histórico |
| nem A nem B | nada muda | os 0,336, como hoje |

- **Nos casos com A**, a mediana das competições de ML do JSON (`ml_ratio`) passa a contar também com o Zindi. Só se usa nas competições de ML de fontes que o modelo não conhece, e hoje não há nenhuma.
- O Kaggle não muda em nenhum caso: conta equipas.
- **Efeito no ranking:** mede-se numa cópia (`out/teste3.db` → `out/z-rank.db`, perfil pessoal), contra o rank-v3 de hoje.
- **Uma medição só:** `radar-py concurrency --d71` na `out/hist-d71.db`, uma vez, depois do backfill e da 2.ª corrida com 0 mudanças. Não se afina nada depois de ver o teste.

**A API do Zindi (13 dez, antes do backfill; 7 pedidos com o User-Agent do projeto e ≥ 1,5 s entre eles) [M]:**
- O robots.txt de `api.zindi.world` só tem um comentário (sem regras).
- A lista põe as 10 abertas primeiro e depois as 519 fechadas, pelo fim, da mais recente para trás (`meta`: `total_count` 529, `open_count` 10, `closed_count` 519). Tem `participations_count`, mas não quem submeteu.
- O detalhe de uma fechada tem `leaderboard_participations_count` e `max_rank`. Ex.: 515 e 500 numa competição com equipas até 4. A primeira conta **pessoas** no leaderboard (numa equipa, todos os membros), e a segunda conta as linhas. É o que o pré-registo assumia: o alvo são pessoas, como os inscritos. Cada detalhe tem ~90 KB (regras, páginas, ficheiros); só se leem os factos.

**O backfill (13 dez, na cópia `out/hist-d71.db`; código no commit `60de92d`) [M]:**

| Corrida | Pedidos | Duração | p50 / p95 | Competições | Novas / mudadas / iguais | Fora | Falhas |
|---|---|---|---|---|---|---|---|
| Zindi, 1.ª | 245 | 4 min 4 s | 135 ms / 321 ms | 233 (nov 2018 – out 2026) | 233 / 0 / 0 | 286 privadas, 10 abertas | 0 |
| Zindi, 2.ª | 245 | 4 min 4 s | 134 ms / 299 ms | 233 | **0 / 0 / 233** | igual | 0 |

- **Mais de metade das fechadas são privadas** (286 de 519: universidades, recrutamento, bootcamps). Nenhuma das 233 públicas ficou sem a contagem do leaderboard. 11 têm 0 pessoas no leaderboard (entram: também é um resultado), e nenhuma tem a razão acima de 1. Prémio em dinheiro em 191 (USD 163, CHF 15, EUR 12, ZAR 1; todas com câmbio no `fx_rates.json`); as outras 42 não têm um prémio em dinheiro que o parser leia (`reward_type` que não é `prize`, ou sem valor e moeda).
- Com o Topcoder (1 991) e o Hackster (139), o histórico passa a ter **2 363 eventos**.

**A medição única (pré-registada acima; código no commit `60de92d`, corrida a 13 dez; saída em `out/z-d71-medicao.txt`) [M]:**
- Corte `2023-06-30T08:55:53Z`. Treino: Hackster 119, Topcoder 1 585, Zindi 125. Teste: Hackster 20, Topcoder 406, Zindi 108 (534 no total).
- **A D67 reproduz-se:** as árvores treinadas sem o Zindi têm 31 folhas e 39 árvores (validação 2,857) e dão MAE 8,60 nos 426 eventos da D67, como na D67.
- **R71:** a validação escolheu 7 folhas e 41 árvores (MAE de validação 4,04).
- A mediana das competições de ML no treino sem o Zindi (a da R67 à data do corte) é 0,305.

| Preditor | MAE | MAE relativo | Hackster (n = 20) | Topcoder (n = 406) | Zindi (n = 108) |
|---|---|---|---|---|---|
| B1: mediana por fonte (treino com o Zindi) | 25,96 | 47,5% | 67,70 (87%) | 8,48 (68%) | 83,96 (40%) |
| **R67: o rank-v3 de hoje** | **23,37** | **42,7%** | 35,69 (46%) | 9,00 (72%) | **75,10 (36%)** |
| R71: LightGBM com o Zindi (candidato) | 26,00 | 47,6% | 47,43 (61%) | 7,69 (62%) | 90,86 (43%) |
| Árvores da D67 em tudo (informativo) | 36,57 | 66,9% | 35,69 (46%) | 7,27 (58%) | 146,88 (70%) |

- **Regra A:** R71 − R67 no teste todo = **+2,64**, IC 95% [−0,90; +6,28]. A R71 é pior em média e o IC cruza o 0, por isso **não substitui**. A guarda nos hackathons nem chegou a contar: −0,69 [−2,73; +0,93].
- **Regra B:** no Zindi, mediana do Zindi (B1) − R67 = +8,86, IC [−3,91; +21,41]. A mediana do Zindi não mede melhor do que a de hoje, por isso **ficam os 0,336**.
- **Regra C** (só valia com A): B1 − R71 no Zindi = −6,90, IC [−12,27; −1,26]. No Zindi, as árvores com o Zindi são piores do que a própria mediana do Zindi.
- **Caso: "nem A nem B".** O `concurrency_model.json` e o rank-v3 não mudam.

**Como ler:**
- **Juntar o Zindi não ajudou as árvores.** As árvores aprendem sobretudo o tamanho, e no Zindi a razão quase não segue o tamanho. Medianas nas 233: 0,317 com menos de 300 inscritos, 0,211 com 300–999 e 0,277 com 1 000–2 227. Com peso = inscritos, os eventos grandes do Zindi devem mandar no treino [?]: a validação escolheu árvores mais pequenas (7 folhas), e o Hackster piorou (35,69 → 47,43). No Topcoder, a R71 é melhor do que a R67 (7,69 contra 9,00), mas só porque a R67 usa a mediana nas competições de ML do Topcoder. As árvores da D67 em tudo dão 7,27.
- **Porque é que os 0,305 batem a mediana do próprio Zindi:** a razão do Zindi subiu com o tempo. A mediana é 0,219 no treino (até jun 2023, 125 competições) e 0,279 no teste (depois, 108). A mediana do treino fica abaixo do que veio depois, e os 0,305 do Topcoder ficaram mais perto por acaso [?]. Em todo o histórico, a mediana do Zindi é 0,252 (quartis 0,158 e 0,372; inscritos: mediana 469, de 16 a 2 227).
- **O que isto diz dos 0,336 de hoje [?]:** nas competições do Zindi depois de jun 2023, a mediana real (0,279) fica um pouco abaixo dos 0,336. Assim, o rank-v3 tende a prever ~20% de submissões a mais no Zindi, o que o põe um pouco mais abaixo no ranking. É uma observação depois do teste, não uma regra pré-registada, por isso **não se muda nada** por causa dela. Se o Miguel quiser rever a mediana, é uma decisão nova, com um pré-registo e um teste temporal futuro (as competições do Zindi que acabarem depois de 13 dez).
- Ressalvas: o teste do Topcoder e do Hackster é o da D67 (já usado uma vez). O Zindi tem 108 competições no teste, com erros grandes em números absolutos (centenas de inscritos), por isso os IC são largos.

**Efeito no ranking [M]:** nenhum, por construção: o modelo e o código do rank-v3 ficam iguais.
- Na cópia `out/z-rank.db` (da `out/teste3.db`, perfil pessoal, 13 dez à noite), o `radar-py rank` escreveu as 554 predictions `rank-v3/pessoal`, com 125 abertos com posição.
- Os 10 do Zindi ficam nos lugares 8, 12, 16, 18, 22, 28, 35, 36, 39 e 40, todos com a "mediana das competições de ML do histórico" (0,336).

**O que fica do trabalho:** o backfill do Zindi (`radar backfill --source zindi`), a tabela `past_events` com 2 363 eventos na cópia, a medição `radar-py concurrency --d71` e a conversão dos prémios para USD no `load_events` (que não muda nada no Topcoder nem no Hackster). O Zindi continua fora da página pública.

## D72. O site público passa a Vue, a ler um JSON com allowlist; só em inglês (15 dez 2026)

- **Contexto:** a página da Fase 2 (D28) era uma tabela HTML sem JavaScript, gerada pelo Python. O Miguel quer mostrar o projeto a recrutadores (o ranking, o que cada campo quer dizer e como foi medido) e escolheu, a 13 dez: site em **Vue 3 + Vite + Tailwind** (estilo da skill `design-jose`) e **só em inglês**. O "conversar com o Claude sobre o ranking" ficou para um servidor MCP local (D73), não para um chat no site.
- **Escolha:**
  - **A fronteira é um JSON.** O `radar-py site` deixa de escrever HTML e escreve `data/ranking.json` e `data/health.json` (`py/radar/publish/site.py`). As regras dos termos continuam no Python, onde estão testadas: a allowlist de fontes (`PUBLISHABLE`) e uma allowlist de chaves por evento (`EVENT_KEYS`, `PRIZE_KEYS`, `WHY_KEYS`). Um teste falha se aparecer uma chave ou uma fonte a mais. O Vue só desenha.
  - **O que o JSON leva:** os factos da lista do TERMOS ("O que a página pública mostra": nome, datas, formato e local, prémio total, prazo, link) e os números nossos do score (prémio em EUR, submissões previstas, horas, fatores), para o "Why #N" de cada linha. **Os inscritos ficam de fora**, porque não estão nessa lista; mostra-se a previsão de submissões, que é nossa. Nada de descrições, resumo da LLM, temas, elegibilidade, decisões ou notas.
  - **Os motivos saem como códigos** (`rule_online`, `model`…), porque o `rank.py` os escreve em português e o site é em inglês; o texto está em `web/src/content/fields.ts`.
  - **Quatro páginas reais** (Home, Ranking, Method, Health), com o build multi-página do Vite, em vez de um router: URLs limpos no GitHub Pages (que não reescreve rotas) e título e descrição próprios em cada página. O `vue-router` foi instalado e retirado.
  - **O tipo do contrato está em `web/src/lib/data.ts`**, e o CI corre o `vue-tsc`: uma chave que mude no Python e não no site parte o build.
  - A `saude.html` deixa de ser publicada (o site tem a página Health, a ler o `health.json`); o `radar-py health` continua a gerá-la para ver no PC. O `index.html` antigo sai.
  - **Publicação:** o `daily.yml` faz o build do site (Node 24, `npm ci`) depois do `radar-py site`, copia `out/site/data` para `web/dist/data` e publica `web/dist`. O `upload-pages-artifact` e o `deploy-pages` passam a v5 (corriam em Node 20, que o Actions já forçava para 24).
- **Medido (15 dez, ingest fresco numa cópia, `out/web.db`) [M]:** 105 eventos publicáveis (Unstop 70, dev.events 26, Hackster 5, Luma 2, Técnico 1, hackathonmaxxing 1); 20 abertos ficam de fora pelos termos; os dois JSON têm 62 KB. O build tem 4 páginas; o JavaScript partilhado tem 256 KB (92,7 KB com gzip), a página do ranking mais 15,7 KB e o popover 14,2 KB. A letra (Inter) é servida pelo próprio site, sem pedidos ao Google.
- **Custo:**
  - o site precisa de JavaScript para mostrar o ranking (há um `<noscript>` com o link para o repo);
  - mais uma toolchain (Node) no CI e no daily;
  - o motion-v é a maior parte dos 92,7 KB. Fica por ser a stack escolhida; se o Lighthouse móvel ficar abaixo de 90, troca-se por CSS.
- **Substitui** da D28 só o "HTML estático, sem JavaScript". A allowlist de fontes, os créditos e o perfil genérico ficam iguais.

## D73. Conversar com o Claude sobre o ranking: um servidor MCP local, só de leitura (15 dez 2026)

- **Contexto:** o Miguel queria uma UI de chat para "falar comigo, com o ranking e os dados do modelo". Um chat no site público precisava de um backend com uma chave de API (custo por pergunta e proteção contra abuso), e só podia usar as fontes publicáveis.
- **Escolha (aceite pelo Miguel a 13 dez):** um servidor MCP local, `radar-py mcp`, por stdio, com o SDK oficial `mcp` (FastMCP), num grupo opcional do `pyproject` (`uv sync --group mcp`), para o daily e o CI não o instalarem. Liga-se ao Claude Code ou ao Claude Desktop que o Miguel já usa.
  - **Só leitura, duas vezes:** a base abre em `mode=ro`, com `PRAGMA query_only` e um authorizer que só deixa passar leituras (`db.connect_readonly`). O ranking é calculado em memória (`ranking_context` + `rank_items`, sem o `save`), com o perfil pessoal.
  - **Ferramentas:** `top`, `event`, `explain` (a fórmula preenchida), `search`, `deadlines`, `compare`, `stats`, `health` e `sql` (só SELECT/WITH, até 1 000 linhas). Recursos: o BLUEPRINT, a fórmula do ranking e o perfil. Cada resposta traz `computed_at` e um aviso se o último ingest ok tiver mais de 24 h.
  - **Dados privados:** usa todas as fontes, incluindo as que não se publicam (Kaggle, MLH, Zindi, HackQuest), porque a conversa é só do Miguel. O que entra na conversa vai para o fornecedor do modelo, como em qualquer sessão do Claude.
- **Medido [M]:** numa cópia da `out/teste3.db` e com o `perfil.yaml`, o `top(5)` do MCP e o `radar-py rank --top 5` dão os mesmos 5, pela mesma ordem e com os mesmos scores. O 1.º cálculo demora ~2 s; o seguinte, com cache, 1,4 ms. Por stdio, `initialize` e `tools/list` respondem com as 9 ferramentas; um `DELETE` e um `WITH … DELETE` são recusados e o hash da base fica igual. 24 testes em `py/tests/test_mcp.py`.
- **Fica de fora:** o ChatGPT, que precisaria de um servidor MCP remoto em HTTPS, a expor os dados privados.
- **Custo:** a base local tem de estar fresca (um ingest local, o `scripts/plano-b.ps1` ou a base cifrada exportada do Actions); o servidor avisa quando não está.

## D74. Pré-registo: x6, a mesma extração com menos tokens (custo e velocidade) (15 dez 2026)

- **Pedido do Miguel (15 dez):** otimizar o custo, a velocidade e a saída do modelo. Escrito e posto no git **antes** de extrair o x6 em qualquer item.
- **Medido antes, no x5 (346 itens de afinação) [M]:**
  - entrada média de **6 760 tokens** por chamada, saída de ~650, latência p50 1,6–1,7 s e p95 3,8–4,3 s;
  - pela regressão dos tokens contra o tamanho do texto, **~5 100 tokens de cada chamada são fixos** (as instruções, com 7 162 caracteres, e o esquema JSON no prompt, com 10 455); o texto do evento são ~580 tokens em média;
  - a cache implícita do Gemini funciona (2 010 de 5 480 tokens em cache numa 2.ª chamada igual), e não há tokens de "pensamento" reportados;
  - a saída estruturada nativa (`response_format: json_schema`) recusa o esquema completo ("too many states"), mas **aceita o esquema só com a estrutura** (tipos e campos; 3 832 caracteres), e esse esquema **não conta como tokens de entrada** (uma chamada de teste custou 46 tokens de entrada).
- **A variante x6** (o mesmo modelo, `gemini-3.5-flash-lite`, `temperature=0`, e a mesma camada pp9):
  - o prompt de sistema é o do x5, palavra por palavra, mais uma secção "Regras por campo" gerada das **mesmas descrições** do esquema (as que hoje vão dentro do JSON);
  - a mensagem do utilizador leva só o nome e o texto, sem o esquema;
  - a saída vem pela saída estruturada nativa, com o esquema só com a estrutura (sem descrições nem limites). A validação do Pydantic continua igual (com 1 reparação).
- **Itens:** os mesmos 346 de afinação onde o x5 + pp9 foi afinado (o que favorece o x5; o teste é conservador para o x6). O x5 + pp9 de referência é o que já está extraído; o x6 extrai-se numa cópia das bases.
- **Regra (o x6 + pp9 substitui o x5 + pp9 como candidato do teste 3 se tudo isto se cumprir):**
  1. `eligibility`: diferença pareada x6 − x5 ≥ −1 pp, com o limite inferior do IC 95% (bootstrap pareado, 10 000 reamostras, semente 72) ≥ −3 pp;
  2. `is_hackathon` ≥ 98%; `format`, `open_to_portugal` e `students_ok`, cada um ≥ ao do x5 − 2 pp;
  3. citações válidas ≥ 95% e respostas inválidas ≤ 1%;
  4. **tokens de entrada médios ≤ 70% dos do x5** (a poupança é o objetivo).
  - A latência (p50, p95), os 429/503 e os tokens de saída reportam-se, mas não decidem.
- **Se passar:** o x6 + pp9 passa a ser o candidato do teste 3 (altera a D70, antes de o teste 3 ser construído; o resto da D70 fica igual). **Se falhar:** fica o x5 + pp9, e regista-se o porquê.
- **Exploratório, não decide nada:** o `gemini-3.8-flash` (o Flash mais novo na chave) com o x6, em 80 dos 346 (40 dos 150 e 40 dos 196, semente 72), para saber quanto a qualidade sobe com um modelo maior. Trocar de modelo exige outra decisão (outro preço pago e outras quotas).
- **Velocidade do run (à parte):** o extract espera 6 s entre chamadas (`rpm=10`), embora cada chamada demore ~1,7 s; o ritmo mede-se depois, numa corrida própria, a contar os 429.
- **Intercalar (15 dez, 124 de 346 itens; não é a decisão) [M]:** a quota grátis acabou às ~17:30 (`Retry-After` de ~14 h), depois de 247 chamadas, das quais 122 deram 503 do lado do Google (49%).
  - Nos 124: tokens de entrada **4 423 contra 6 758 (65%)**, que cumpre o ponto 4; `eligibility` **90,3% contra 96,0%**, −5,6 pp, IC [−10,5; −1,6], o que falharia o ponto 1. A perda está no `students_ok` (91,9% contra 97,6%): em 7 itens o x6 responde `null` onde o x5 e o gold dizem `true`, já antes da pp9. O `format` sobe (94,4% contra 91,9%), e as citações ficam iguais (98,6%).
  - A decisão continua a ser tomada com os 346, como pré-registado: faltam 222 itens.

## D75. Pré-registo: x6b, o esquema compacto dentro do prompt (15 dez 2026)

- **Porquê:** no intercalar da D74, o x6 poupa 35% dos tokens mas perde no `students_ok` (responde `null` onde devia dizer `true`). O x6 mudou duas coisas ao mesmo tempo: tirou o esquema do prompt (as regras ficaram longe da estrutura) e passou para a saída restrita. O x6b separa as duas: **volta ao modo JSON do x5, com o esquema no prompt**, mas num esqueleto compacto. Cada campo leva o tipo e, ao lado, a regra do campo, com as mesmas descrições. A regra das `quote`, igual em todos os campos, diz-se uma vez.
- **Tamanho:** o prompt de sistema do x6b tem 10 846 caracteres, contra 17 617 do x5 (sistema + esquema): −38% [M]. Os tokens medem-se na extração.
- **Escrito antes** de extrair o x6b em qualquer item. O desenho do x6b veio dos erros do x6 nos itens de afinação, o que é permitido: o teste é o teste 3, que ainda não foi construído.
- **Regra:** a mesma da D74, nos mesmos 346 itens, contra o x5 + pp9: `eligibility` com diferença pareada ≥ −1 pp e IC inferior ≥ −3 pp (10 000 reamostras, semente 72); `is_hackathon` ≥ 98%; `format`, `open_to_portugal` e `students_ok` ≥ x5 − 2 pp; citações ≥ 95%; inválidas ≤ 1%; tokens de entrada ≤ 70% dos do x5.
- **Escolha:** dos que passarem (x6 e x6b), fica o que tem menos tokens de entrada, e passa a ser o candidato do teste 3. Se nenhum passar, fica o x5 + pp9.
- **Ordem:** com a quota grátis (~250 chamadas úteis num dia de 503), o x6b corre primeiro (346 chamadas) e os 222 itens que faltam ao x6 correm a seguir.
- **Intercalar (16 dez) [M]:** o dia teve 72% de 503 no Flash-Lite. Das respostas ok, as que vieram à 1.ª tentativa gastam ~3 200–3 500 tokens de entrada (−40% do x5), mas muitas precisaram de uma 2.ª chamada de reparação, que duplica os tokens. A causa, vista numa sonda: o modelo preenche um valor sem citação (por exemplo, `trains_models: false` com `quote: null`), e a validação recusa-o. A regra já está no prompt de sistema, mas no esqueleto as `quote` aparecem só como `string|null`. A medição pré-registada continua com o x6b tal como está.

## D76. Pré-registo: o melhor modelo para a extração (16 dez 2026)

- **Pedido do Miguel (16 dez):** "quero o melhor modelo possível". Até aqui só se mediu o `gemini-3.5-flash-lite`. A chave tem modelos maiores: o `gemini-3.5-flash`, o `gemini-3.8-flash` (o Flash mais novo) e o `gemini-3.1-pro-preview` (lista de 15 dez [M]). Escrito e posto no git **antes** de os correr.
- **O que se compara:** cada modelo com o **prompt x5** (o de referência, medido no teste 2) e a camada **pp9**, `temperature=0`, contra o `gemini-3.5-flash-lite` x5 + pp9, que já está extraído. O x6 e o x6b (D74, D75) são outra pergunta (os tokens) e medem-se à parte.
- **1.ª fase, triagem:** os 80 itens da D74 (40 dos 150 e 40 dos 196, semente 72). Cada modelo corre numa cópia das bases. Avança o modelo com a maior `eligibility` nos 80 (desempate: `is_hackathon`, `format` e, por fim, menos tokens), **só se** bater o Flash-Lite em ≥ +3 pp nos mesmos 80. Senão, fica o Flash-Lite.
- **2.ª fase, os 346 de afinação:** o modelo que avançar corre nos 346. Passa a ser o modelo do candidato do teste 3 (com o x5 + pp9) se:
  - a `eligibility` for **melhor** do que a do Flash-Lite: diferença pareada > 0, com o limite inferior do IC 95% > 0 (bootstrap pareado, 10 000 reamostras, semente 76);
  - o `is_hackathon` e o `format` não descerem mais de 2 pp;
  - cumprir o resto da D30: citações válidas ≥ 95%, inválidas ≤ 5%, p95 ≤ 15 s.
- **Ressalva:** a pp9 foi afinada sobre as respostas do Flash-Lite. Isso favorece o Flash-Lite, por isso a comparação é conservadora para os modelos maiores. Reporta-se também cada modelo sem a camada.
- **Custo e quotas (reportam-se, não decidem):** os tokens por chamada, a latência e o limite diário de cada modelo na quota grátis (o `Retry-After` quando acaba). O volume diário de produção (~30–60 itens novos ou mudados) tem de caber na quota do modelo escolhido; se não couber, diz-se.
- **Se um modelo maior ganhar:** altera a D70 (o teste 3 ainda não foi construído: 74 de 100 eventos a 15 dez) e a pergunta dos tokens (D74, D75) passa a fazer-se nesse modelo.
- **Resultado da triagem (16 dez) [M]:** nenhum modelo maior chegou a ser medido, porque a quota grátis não chega.
  - `gemini-3.1-pro-preview`: 429 à 1.ª chamada (`Retry-After` ~17 h): **quota grátis zero**.
  - `gemini-3.5-flash`: 11 chamadas, 2 ok, 9 timeouts (60 s); a quota acabou ao fim de ~20 pedidos.
  - `gemini-3.8-flash`: 10 chamadas, todas em timeout (60 s; o modelo "pensa" antes de responder); a quota acabou ao fim de ~20 pedidos. Juntou-se `RADAR_LLM_<NOME>_TIMEOUT` para dar mais tempo a estes modelos.
  - **Preços pagos** (página oficial, lida a 16 dez; por 1 M de tokens, entrada / saída): 3.5 Flash-Lite $0,30 / $2,50; 3.8 Flash $0,75 / $3,75 até 31 dez e **$1,50 / $7,50 a partir de 1 jan 2027** (o pensamento paga-se como saída); 3.1 Pro ~$2 / $12. Com os tokens medidos do x5, dá ~$0,015–0,03 por evento no 3.8 Flash (o pensamento não está medido) [C].
- **Decisão do Miguel (16 dez): fica na quota grátis.** O modelo continua a ser o `gemini-3.5-flash-lite`. O 3.8 Flash mede-se devagar, com os ~20 pedidos grátis por dia, nos mesmos 80 itens, e a regra desta decisão continua a valer quando houver números. Sem custo, os tokens passam a contar só para a velocidade e os limites; o que mais pesa é a qualidade e a fiabilidade (os 503).

## D77. A quota grátis vai primeiro para o teste 3; o x6 e o x6b ficam parados (16 dez 2026)

- **Medido (13–16 dez) [M]:** nos dias com muitos 503 do Google (15 dez à tarde 49%, 16 dez à tarde 72%), a quota do `gemini-3.5-flash-lite` acabou ao fim de ~370–400 tentativas, contando as que falharam. A 13 dez, com 388 respostas ok, ainda não tinha acabado. **Inferência [?]:** a quota diária ronda as 400 tentativas e conta os 503. Num dia de 70% de 503, sobram ~60 respostas úteis.
- **Decisão:** com a quota grátis (D76), os tokens não custam dinheiro, e a poupança do x6 e do x6b vale menos do que a quota que gastam a medir-se (346 + 222 itens). A quota vai **primeiro para o teste 3** (a extração do x5 nos itens dele), que decide a adoção. O x6 e o x6b ficam **parados com os números intercalares** (D74, D75), sem veredito; retomam-se se sobrar quota depois do teste 3, ou se um dia se passar para a quota paga.
- **Para gastar menos quota com os 503:** depois de um 5xx, o extract espera 15 s e depois 45 s (eram 2 s e 4 s), e o ritmo abranda para o dobro a cada 5xx seguido (até 8 vezes), voltando ao normal a cada resposta ok. O efeito mede-se na próxima corrida (a fração de 503 por tentativa).
- O 3.8 Flash continua a medir-se devagar, nos ~20 pedidos grátis por dia dele (quota própria; não compete com o Flash-Lite), com `RADAR_LLM_GEMINI_TIMEOUT=300`.

## D78. O Devfolio fica de fora por omissão (403 da Cloudflare) (20 dez 2026)

- **Medido:** desde 13 dez, todos os pedidos à API do Devfolio dão 403 da Cloudflare, no PC e no GitHub Actions; o run diário ficou vermelho todos os dias de 14 a 20 dez só por isso (os outros passos, incluindo o deploy da página, correram bem) [M].
- **Regra 3 do projeto:** sem contornar anti-bots; a fonte fica de fora. O `devfolio` implementa `sources.Configured` e o ingest de todas as fontes salta-a com um aviso. Com `RADAR_DEVFOLIO=1` (ou `radar ingest -source devfolio`) tenta-se outra vez, para ver se o bloqueio acabou. Os itens que já estão na base ficam; a página e o ranking deixam de os ver atualizados.

## D79. O que a regra D30 mede e o que o ranking usa (análise exploratória, 20 dez 2026)

- **Não é uma medição de adoção:** usa os testes 2 e 3, já gastos, e foi feita depois de ver os resultados. Não adota nada; serve para decidir a próxima regra.
- **A diferença:** a D30 conta a `eligibility` certa só com os 4 subcampos iguais ao gold. O ranking (`rank._ineligible_by_extraction`) só usa a extração para **tirar** um item, e só com valores explícitos: `is_hackathon=false`, `open_to_portugal=false`, `partners_only=true` ou `students_ok=false`. Um `students_ok` `true` contra `null` é um erro na D30 e não muda nada no ranking.
- **Medido nas decisões do ranking (fica / sai / extra), contra o gold [M]:**

| | regras (produção hoje) | LLM x5 + pp9 |
|---|---|---|
| teste 2 (196): decisões certas | 175 (89,3%) | **192 (98,0%)** |
| teste 3 (135): decisões certas | 100 (74,1%) | **121 (89,6%)** |
| tirou um que devia ficar (os dois testes) | 0 | 1 (de 331) |
| deixou ficar um que devia sair | 21 + 35 | 4 + 11 |

  - A LLM erra quase só "para o lado seguro": deixa ficar eventos que deviam sair (sobretudo meetups, conferências e workshops com "hack" no nome, e restrições a uma universidade ou cidade). Só tirou indevidamente um evento (um "não aceita estudantes" que o gold não diz).
- **Proposta, para o Miguel decidir:** uma regra de adoção orientada à decisão (D80), pré-registada antes de um teste 4: por exemplo, decisões certas ≥ 90% com Wilson ≥ 80%, "tirou indevidamente" ≤ 2%, e melhor do que as regras com IC pareado acima de 0 — mais as condições técnicas da D30 (citações, inválidas, p95, cobertura). O teste 4 precisa de ≥ 100 eventos novos, que o ingest junta em ~3–5 dias.

## D80. Pré-registo: a regra orientada à decisão e o teste 4 (20 dez 2026)

- **Decisão do Miguel (20 dez):** pré-registar uma regra que mede o que o ranking usa (D79) e medi-la num teste novo. Escrito e posto no git **antes** de o teste 4 existir.
- **Candidato:** Gemini `gemini-3.5-flash-lite`, prompt **x5** e camada **pp9**, tal como estão neste commit (os mesmos da D70; nada muda até à medição).
- **Itens (o teste 4, `split = "test4"`, ids `u001`…):** todos os eventos com texto que não estão no gold (482 itens), de ingests feitos **depois deste commit** na `out/teste4.db` (cópia da `out/teste3.db`), por ordem de chave, sem sorteio. Mínimo de 100. Só sai um item por razão mecânica, e conta-se.
- **Rótulos:** como na D70 — Opus 5.5 (esforço máximo) e Sonnet 5.5, às cegas, guia v3 + v3.1 + v3.2, os mesmos campos; os desacordos decide-os o Miguel; sem resposta, o Opus. Cada juiz numa pasta temporária própria (ressalva da D70).
- **A medição (uma só):** `radar-py finalize --db ../out/teste4.db --split test4 --write --count-validated`. **Regra D80** (`py/radar/evals/decisions.py`): para cada item, a decisão do ranking (fica / sai / extra), tirada com `rank._ineligible_by_extraction` da extração do modelo e da do gold. Passa se:
  1. decisões certas ≥ 90%, com o limite inferior de Wilson ≥ 80%;
  2. "tirou indevidamente" (itens que pelo gold ficam e o modelo tira) ≤ 2% dos que ficam;
  3. melhor do que as regras das Fases 1–2 nos mesmos itens: diferença pareada com o limite inferior do IC 95% > 0 (bootstrap, 10 000 reamostras, semente 80);
  4. as condições técnicas da D30: ≥ 100 itens marcados, cobertura ≥ 95%, citações válidas ≥ 95%, inválidas ≤ 5%, p95 ≤ 15 s.
  - A exatidão por campo (a D30) reporta-se na mesma, mas não decide.
- **Se passar:** o `adopted.json` fica com gemini, x5 e pp9, e o ranking, a página e a Sheet passam a usar as extrações. **Se falhar:** regista-se tal como sair; o teste 4 fica gasto.
- **Ressalva:** a D80 nasceu de olhar para os resultados dos testes 2 e 3 (D79). É por isso que só vale num teste novo.
- **Teste 4 construído e marcado (23 dez) [M]:** 112 eventos novos (Luma 60, Unstop 52), dos ingests de 20 e 23 dez, em 4 lotes. Opus × Sonnet: `is_hackathon` 112/112, `students_ok` κ 0,98, `open_to_portugal` κ 0,91, `format` κ 0,94; 0 citações inválidas. 10 desacordos em 10 itens, decididos pelo Miguel (`decisoes_miguel_d80.json`). O gold tem 594 itens.
- **Desvios do pré-registo:** os juízes correram nas versões 5.6 do Opus e do Sonnet (o texto dizia 5.5). O contexto do Opus trazia decisões do Miguel do teste 3, e ele avisou que as viu; não viu as respostas do Gemini nem as do Sonnet.
- **Resultado da medição única (23 dez, 16:49 UTC; `out/finalize-teste4.log`, privado) [M]:** 111 respostas ok e 1 inválida em 112.

| | decisões certas [Wilson] | tirou indevidamente | deixou ficar | contra as regras (IC 95%) |
|---|---|---|---|---|
| regras (produção) | 75/112 (67,0%) | 0/73 | 37 | — |
| x5 sem camada | 103/111 (92,8%) [86–96%] | 6/72 (8,3%) | 2 | +26,1 pp [+16,2; +36,0] |
| **x5 + pp9 (candidato)** | **98/111 (88,3%)** [81–93%] | 0/72 | 13 | +21,6 pp [+14,4; +29,7] |

  - **Veredito: não passa.** Falha em dois pontos: decisões certas 88,3% (pedia ≥ 90%) e p95 16,6 s (pedia ≤ 15 s). Passa nos outros: Wilson, exclusões indevidas, melhor do que as regras, citações (98%), inválidas (1%) e cobertura (99%). Nada adotado; o teste 4 está gasto.
  - **Análise depois da medição (exploratória):**
    - em 11 dos 13 erros, o Gemini tinha tirado o evento, com razão, e foi a pp9 que desfez a exclusão. A pp9 continua a ser precisa: sem ela, os três testes dão 60 exclusões indevidas em 344; com ela, 1;
    - 5 dos 13 são o mesmo texto (InnovAshtra, "Participation: Across India"), em que os juízes discordaram e o Miguel decidiu `false`. Com `null`, daria 103/111 (92,8%), e a regra falharia na mesma pelo p95;
    - o p95 é das repetições depois de um 503: nas 64 respostas à 1.ª tentativa é 13,6 s.
  - **Os três testes juntos:** a LLM + pp9 acerta 98%, 90% e 88% das decisões do ranking; as regras, 89%, 74% e 67%.

## D81. A deduplicação agrupa em vez de comparar todos os pares (23 dez 2026)

- **Medido:** o `radar-py rank` passou de ~4 s (639 itens) para 37–112 s (780 itens), com o PC carregado por outros processos (parte da diferença é essa carga). O `find_duplicates` comparava os 303 810 pares e voltava a calcular o URL e as datas em cada um. Com a base a persistir (D64), piorava todos os dias.
- **Escolha:** calcular as chaves uma vez por item e comparar só os que têm o mesmo URL ou o mesmo dia de início. As regras não mudam.
- **Resultado [M]:** 10,5 s → 35 ms com 780 itens, e os mesmos duplicados que o código antigo em três bases (18, 10 e 10). Um teste compara o agrupamento com a regra par a par.

## D82. A extração com LLM entra no ranking por decisão do Miguel, sem ter passado a regra (23 dez 2026)

- **O facto:** o Gemini 3.5 Flash-Lite com o x5 + pp9 **falhou** as duas regras pré-registadas: a D30 (testes 2 e 3) e a D80 (teste 4: 88,3% < 90% de decisões certas, p95 16,6 s > 15 s). Isto não muda, e o `finalize` continua a dizer "Adotado: None".
- **A decisão do Miguel:** usá-la na mesma, porque a alternativa em produção (só as regras) é pior nos três testes [M]: decisões certas 98/90/88% contra 89/74/67%, com 1 exclusão indevida em 344. O p95 não pesa num processo que corre uma vez por dia. O `adopted.json` diz que é uma decisão e não uma aprovação, e o site também.
- **O que não foi medido nos testes 2 a 4:** as horas e o tamanho da equipa. Só têm números de afinação (D68: horas 82%).
- **No cron:**
  - a extração segue a ordem do ranking (perfil genérico): primeiro os eventos abertos, do melhor lugar para o pior;
  - tem um teto de 12 min (`--max-minutes`), porque o job tem 30. O que falta fica para o dia seguinte;
  - uma falha do Gemini não pára a página (`continue-on-error`). Um item sem extração fica com as regras.
- **Efeito na `out/teste4.db` (perfil genérico, 213 extrações usadas) [M]:**
  - saem 11 eventos do ranking, entre eles o "Build Your Bharat", que estava em 2.º lugar e só aceita certas universidades indianas;
  - entram 18, todos do 23.º lugar para baixo: a plataforma dizia presencial ou híbrido fora de Lisboa, e a LLM lê uma 1.ª ronda online (o "como se entra" do guia v3, D55). A final de muitos é na Índia.
  - **Limite da D80:** media quem sai pela elegibilidade, não este efeito do formato. Nos testes 2 a 4, o `format` acertou 88%, 93% e 86%.
- **Precisa** do segredo `GEMINI_API_KEY` no GitHub (criado a 23 dez com o OK do Miguel).
- **1.º run em produção (23 dez, run 51396474883) [M]:** 48 chamadas em 12 min, 46 ok, 2 erros, p95 15,4 s, para uma fila de 396. Com ~40 itens novos ou mudados por dia, a fila quase não descia. O teto passa a 35 min e o job a 60 (~140 chamadas por dia [?], abaixo da quota de ~400 tentativas da D77).
- **Para voltar atrás:** `"adopted": null` no `adopted.json`.

