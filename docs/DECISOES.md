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
