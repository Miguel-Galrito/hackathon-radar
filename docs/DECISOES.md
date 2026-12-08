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
