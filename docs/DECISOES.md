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
