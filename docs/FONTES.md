# Medição das fontes (8 dez 2026)

Feita com pedidos GET reais (`curl`):
- User-Agent `hackathon-research/0.1`;
- no máximo 1 pedido por segundo por site;
- sem login nem cookies.

Serve para quem escrever os adaptadores (Fase 1) não ter de medir tudo outra vez. **[M]** = medido; **[I]** = inferido.

## Plataformas globais

### Devpost [M]

**Lista:** `GET https://devpost.com/api/hackathons?status[]=upcoming&status[]=open&page=N`
- Com curl dá 200: o CORS só existe no browser.
- 9 por página por omissão. Com `per_page=100` devolve 40, que é o teto.
- Havia 152 abertos ou futuros, 56 deles com `challenge_type[]=in-person`.

**Chaves de cada hackathon:**
- `id`, `title`, `url`, `organization_name`;
- `displayed_location{icon,location}`, `open_state`, `thumbnail_url`, `analytics_identifier`;
- `time_left_to_submission`, `submission_period_dates` (texto, por exemplo "Oct 27 - Dec 22, 2026");
- `themes[{id,name}]`, `prize_amount` (string HTML com o símbolo, $ ou ₹), `prizes_counts{cash,other}`, `registrations_count`;
- `featured`, `winners_announced`, `submission_gallery_url`, `start_a_submission_url`;
- `invite_only`, `eligibility_requirement_invite_only_description`, `managed_by_devpost_badge`.

**Não tem** o tamanho da equipa nem o prazo de inscrição.

**Histórico:** `status[]=ended` tem `total_count` 14 338. A página 1500 já tem eventos de 2013–2014. A ordem por omissão não é por data.

**Submissões:**
- Não há nenhum campo JSON com elas.
- Calcula-se pela galeria: a última página × 24, mais os que estão nela. É uma inferência: 24 por página [I].
- Exemplo: o Nebius x NVIDIA tem a galeria com a última página 102 e 15 projetos nela, ou seja, ~2 439 submissões. A página principal diz "Participants (29839)", o que dá ~8%.
- A galeria só existe depois de o organizador a publicar.

**Regras:** `<sub>.devpost.com/rules` dá 200, com ~169 KB de HTML e ~5 700 palavras. Tem uma secção "Eligibility".

**robots.txt:** permite tudo.

### Devfolio [M]

- `GET https://api.devfolio.co/api/hackathons?filter=application_open&page=1&limit=50` dá 23 abertos.
- Devolve `count` e `pages`.
- **Campos:** `reg_ends_at`, `is_online`, `is_hybrid`, cidade e país, lat/lon, `participants_count`, `team_min`, `team_size`, temas e a URL (`<slug>.devfolio.co`).
- **Prémios:**
  - `/hackathons/<slug>/prizesAggregate` devolve, por exemplo, `{"USD":1620}`;
  - `?field=prizes` dá o valor, a moeda e a quantidade.
- **Não testado [I]:** `/hackathons/<slug>/organizers/public` e um `POST api.devfolio.co/api/search/hackathons`.

### Unstop [M]

- `GET https://unstop.com/api/public/opportunity/search-result?opportunity=hackathons&oppstatus=open&per_page=30&page=1`
- Paginação ao estilo Laravel (`total`, `last_page`): 202 abertos, 7 167 no total.
- O `/api/public/*` está permitido explicitamente no robots.
- **Campos:** `end_regn_dt`, `region` (online/offline/hybrid), `prizes[]` (dinheiro, código da moeda e tipo), `registerCount`, o tamanho mínimo e máximo da equipa, etiquetas de elegibilidade, `tags`, competências e `seo_url`.
- **Ruído:** traz coisas que não são hackathons (apareceu um "Java training Re-Exam") e é quase tudo na Índia.

### MLH [M]

- `https://www.mlh.com/seasons/2027/events` (o `mlh.io` e o `mlh.com` redirecionam para aqui).
- O JSON vem dentro do HTML, no Inertia: `<script data-page="app">`.
- 24 por página, com `upcoming_page=N`. Com `?region=EMEA` aparecem 2.
- **Campos:** datas ISO, cidade, estado e país, `formatType`, `region`, `hackathon_focus` e a URL.
- **Sem** organizador, prémio, inscritos nem tamanho de equipa.

### Hack Club [M]

- `GET https://hackathons.hackclub.com/api/events/upcoming`: 14 eventos, sem paginação.
- **Campos:** datas, cidade e país, lat/lon, `virtual`, `hybrid`, a URL e `mlhAssociated`.

### Taikai [M]

- **A lista em HTML** só mostra eventos terminados.
- **A página de detalhe** (`taikai.network/en/<org>/hackathons/<slug>`) tem `__NEXT_DATA__` → `challengeBySlug`. Traz:
  - as etapas do calendário e o `endParticipantRegistrationDate`;
  - o `prize` e a `prizeCurrency`, o `participantsCount`;
  - o `maxMembersPerProject` e os `allowedParticipants`;
  - as `tags` e as `categories`, e o `isClosed`.
- **O GraphQL** (`api.taikai.network/api/graphql?query=...`, por GET) responde, mas não devolveu eventos recentes. O site deve usar outra query.
- O robots tem `ai-train=no`.

### Starfield Labs (ex-lablab.ai) [M]

- `https://starfieldlabs.ai/ai-hackathons`: HTML + JSON-LD, 24 cartões, 2 abertos.
- O detalhe tem JSON-LD do tipo Event.
- A `/api/` está proibida no robots.

### De fora [M]

| Fonte | Porquê |
|---|---|
| DoraHacks | 405 com `x-amzn-waf-action: captcha` em tudo, incluindo o robots.txt |
| ETHGlobal | 403 com `cf-mitigated: challenge` |
| HackerEarth | A lista só aparece com JS; o `/chrome-extension/events/` só tinha 1 item |
| Hackathon.com | Responde, mas tinha 0 eventos online e 0 em Lisboa |

## Lisboa e Portugal

### Luma [M]

- `GET https://api.lu.ma/discover/get-paginated-events?discover_place_api_id=discplace-mgGFFo5EDdyekyE&pagination_limit=100&query=hackathon`
  - Devolveu 34 resultados, só 1 deles um hackathon.
  - O `/search/get-results` pede login (401).
- **Página do evento:** JSON-LD Event e `__NEXT_DATA__`, com a data, o local com geo, o organizador e a descrição.

### Os outros [M]

| Fonte | Como ler | Notas |
|---|---|---|
| **hackathonmaxxing** | API JSON oficial `https://www.hackathonmaxxing.com/lisbon.json?limit=100` (ver `/dev`); a página `/lisbon` tem JSON-LD com 40 eventos | Deixa de fora os eventos pagos e os só online. **Correção (Fase 1):** o robots só proíbe `/admin`, `/api/admin` e `/auth/` |
| **Meetup** | `https://www.meetup.com/find/?keywords=hackathon&location=pt--Lisbon&source=EVENTS`: estado Apollo em `__NEXT_DATA__` (13) e JSON-LD (12) | O RSS e o atom estão proibidos. O GraphQL precisa de OAuth. **Correção (Fase 1):** o robots proíbe este URL (`/*?keywords=*`), por isso a fonte ficou de fora |
| **Eventbrite** | `https://www.eventbrite.pt/d/portugal--lisboa/hackathon/`: JSON-LD ItemList (20) e `__SERVER_DATA__` | A `/api/v3/destination/events/` está **proibida** no robots |
| **Técnico** | `https://tecnico.ulisboa.pt/pt/eventos/feed/` (RSS do WordPress) | O `pubDate` é a data do evento. Foi a única fonte com o TecStorm'27 |
| **hackathonhub.eu** | `/hackathons/lisbon` (HTML pré-renderizado) e `sitemap-events.xml` (1 991 URLs, com `lastmod`) | — |
| **HackathonRadar** | Páginas de detalhe com JSON-LD; sitemap com 4 746 URLs | Não pede login. A `/api/` está proibida |
| **GDG Lisbon** | `https://gdg.community.dev/gdg-lisbon/` (`__NEXT_DATA__`) | A `/api/` está proibida para todos |

**Bloqueados ou inúteis:**
- Nova SBE: bloqueio da Incapsula.
- NOVA IMS: os eventos vêm de `/api/events/pt-PT/2183/1`, que só aceita POST (405 por GET).
- colabcomps: só com JS.
- Startup Lisboa: 404, e o robots bloqueia bots de IA.
- Portugal Tech Week: um só `.ics` com a semana inteira.

**O que existia a 8/12:** 5 eventos.
- Nova AI Night (14/12);
- AI Hacking Lisbon (10/12);
- AI Hackday Lisbon (22/1), só no Eventbrite e no hackathonhub;
- TecStorm'27 (16/4), só no RSS do Técnico;
- ETHGlobal Lisbon (out. 2027).

## Competições de ML e do espaço

### Listas com scraper [M]

| Fonte | Como ler | O que se viu |
|---|---|---|
| **Zindi** | `https://api.zindi.world/v1/competitions?page=0&per_page=50` (o `api.zindi.africa` faz 308 para aqui) | 10 abertas de 529. Campos: `entries_close_at`, `reward` (texto), `participations_count`, `organization`. O detalhe `/v1/competitions/{id}` dá a equipa máxima, `allow_teams` e as regras |
| **DrivenData** | `https://www.drivendata.org/competitions/`: atributos `data-*` em cada cartão | O prazo vem codificado como `-1YYYYMMDD`. Também `total_prize_purse` e `joined`. 8 ativas |
| **Hackster** | `/contests.atom` (5 entradas) e `/contests` em HTML | O valor dos prémios está em "View prizes" |
| **Topcoder** | `https://api.topcoder.com/v6/challenges` (a v5 dá 404) | Paginação com `x-total` e `Link rel=next`. 0 ativos sem login. Os `prizeSets` vêm em USD por lugar |
| **Kaggle** | A API e a CLI precisam de uma chave (grátis, pessoal). Sem chave, a página é só JS com reCAPTCHA | A `kaggle competitions list --format json` dá ref, deadline, category, reward e teamCount |

### Páginas a vigiar (hash de um bloco de texto) [M]

| Página | O que se viu |
|---|---|
| **NASA Space Apps** | O TLS falha no WSL: falta a raiz "AAA Certificate Services". Não se desligou a verificação. Testar no Actions |
| **CASSINI** (`https://www.cassini.eu/hackathons/`) | Estava desatualizado: ainda dizia "inscrições abertas" para 27–29/11/2026. Sem hub em Portugal. As inscrições são no Taikai |
| **ActInSpace** | Diz "Preparations for the 2028 edition" |
| **Junction** | `https://www.hackjunction.com/api/events` (JSON) tem 1 item, com as datas todas a null |
| **JunctionX Lisbon** | `https://lisbon.hackjunction.com/news/` (Astro). A 2.ª edição foi a 10–11/10/2026 |
| **HackUPC** | O JSON-LD está desatualizado (datas de 2024). Usa-se o `<title>` |

### De fora [M]

- Google AI competition: redireciona para o AI Studio.
- HF competitions: o último é de 2024-06.
- Calendário da ESA e API da ESA Education: 0 eventos.
- EU Datathon: 404.
- Copernicus: só eventos passados.
- AIcrowd: `Crawl-delay: 10`, e o GPTBot e o ClaudeBot estão proibidos.

## Fontes novas: medição de 12 dez 2026 [M]

Os pedidos foram feitos por HTTP direto (sem browser), com o User-Agent do projeto e no máximo 1 pedido por segundo por host, como o ingest. Para comparar, o ingest de 9 dez deu: Unstop 152, MLH 51, Devfolio 23, Hack Club 14, Zindi 10, Hackster 5, **Luma 3**.

### Para implementar, por ordem de fluxo

| # | Fonte | Como ler | Fluxo medido | Notas |
|---|---|---|---|---|
| 1 | **Luma, pesquisa global** | `GET api.lu.ma/discover/get-paginated-events?pagination_limit=100&query=<q>` **sem** `discover_place_api_id`. 6 pesquisas: hackathon, hack, buildathon, game jam, datathon, ideathon | **238 eventos únicos, 154 com hack, buildathon ou jam no nome** (EUA 46, Índia 14, Reino Unido 9, Portugal 5…). Cada pesquisa traz no máximo 50, numa página | É o adaptador que já existe (hoje só pesquisa Lisboa). Os termos e o robots já foram vistos (cinzento, a favor). Mais 8 pesquisas ("AI hackathon", "hack night", "codefest"…) só trazem 38 com hack no nome: não compensa |
| 2 | **dev.events** | JSON-LD Event em `/hackathons` e `/hackathons?page=2` (e páginas por região, ex.: `/hackathons/EU`) | **~48 hackathons** (31 + 17 em JSON-LD; 30 e 16 com hack no nome) | O robots permite tudo menos os bots da Meta. Não há página de termos, só um FAQ ("over 750K monthly visitors"). É um agregador, por isso é preciso deduplicar contra as outras fontes |
| 3 | **Kaggle** | `/api/v1/competitions/list` (API oficial, a mesma da CLI) | **22 abertas a 13 dez [M]**: 11 "Getting Started" permanentes (ficam de fora) e 11 competições, 8 delas com prémio em dinheiro ($50 000–$400 000) | Precisa de uma **chave pessoal grátis** do Miguel (conta Kaggle). Sem chave, a página é só JS com reCAPTCHA (medido a 8 dez); a API dá 401 sem chave (12 dez). Termos de 22 jun 2025: uso pessoal, publicar proibido (D59). **Ligado a 13 dez (D60):** ingest com 11 itens, 0 erros, p95 404 ms e 0 mudanças na 2.ª corrida [M] |
| 4 | **HackQuest** (Web3) | O sitemap (`hackquest.io/sitemap.xml`) tem **115** URLs `/hackathons/<alias>`; cada página traz em RSC o `registrationClose` e o prémio total | A lista mostra 5 abertos; os outros já passaram | O robots só proíbe `/api/`, `/auth/` e alguns caminhos de conta. O RSC é frágil (muda com o site). Termos de 13 jul 2026: licença só para uso pessoal; ler = cinzento a favor, publicar = cinzento contra (D59). **Ligado a 13 dez (D62)**, sem o sitemap (16,5 MB; o `lastmod` não serve): a lista `/hackathons` traz no RSC os ativos (2 de 115) e pede-se a página de cada um. Ingest com 2 itens, 4 pedidos, 0 erros, p95 1,2 s e 0 mudanças na 2.ª corrida [M] |

### Medidas e de fora (12 dez)

| Fonte | Porquê |
|---|---|
| Superteam Earn | `api/listings` responde em JSON (prémio em USDC, prazo, número de submissões), mas devolve sempre 8, e são sobretudo bounties de escrita e vídeo |
| Codabench | `api/competitions/public/` em JSON com 1 664 competições, mas são benchmarks de investigação (quase todos com 1–14 participantes e sem prémio). Só valeria filtrado (participantes ≥ 50) |
| CodaLab (LISN) | 1 255 competições numa página HTML, académicas, 6 "ongoing" |
| itch.io (game jams) | 429 logo ao primeiro pedido, sem `Retry-After` útil |
| Luma `/search/get-results` | 401 (pede login). O `/discover/get-paginated-events` serve |
| Challenge.gov | `/api/challenges(.json)` dá 404 |
| HeroX | 12 links de desafios no HTML, sem dados estruturados |
| Akindo | `__NEXT_DATA__` vazio (carrega tudo no browser) |
| Hack2Skill | SPA sem API visível; o robots tem 493 regras `Disallow` |
| AngelHack, Agorize | HTML sem JSON-LD de eventos nem dados no HTML |
| hackathons.space | Agregador que reutiliza o CDN do Unstop: duplicaria fontes que já temos |
| Tianchi, Signate, Bitgrit, Solafune | Mercados locais (China, Japão) ou páginas pequenas; Solafune dá 404 |

### Implementadas a 12 dez 2026 [M]

Ingest real numa cópia da base (`out/fontes-novas.db`), com o User-Agent do projeto e 1 pedido/s:

| Fonte | Hackathons | Pedidos | p95 | Duração | Erros | Notas |
|---|---|---|---|---|---|---|
| **Luma** (Lisboa + 6 pesquisas globais) | **175** (antes 3) | 268 | 773 ms | 4 min 25 s | 0 | 323 vistos, 64 repetidos entre pesquisas, 84 fora do filtro. Todos presenciais (EUA 37, Índia 36, Reino Unido 9, França 7, **Portugal 4**). A pesquisa do Luma não devolve eventos online. A 1.ª corrida usou `-accept-growth luma` (a guarda do triplo dispararia: de 3 para 175) |
| **dev.events** | **46** | 4 | 541 ms | 3,4 s | 0 | 33 online e 13 presenciais. Sem prémio, inscritos nem prazo de inscrição. Na página pública desde 12 dez, com o crédito "via dev.events" (termos lidos, D59) |

- **Na base:** 255 → 481 eventos; abertos no perfil pessoal ≈ 50 → 68; 10 duplicados entre fontes apanhados pelo `dedup.py`.
- **Novo em Lisboa:** "Build & Pitch: No-Code Hackathon" (Luma), que o radar não apanhava.
- **Idempotência:** a 2.ª corrida deu 0 novos e 0 mudados nas duas fontes (175 e 46 iguais), e a guarda passou sem exceção.

## Histórico para a Fase 4: inscritos e submissões de eventos terminados (13 dez 2026) [M]

Para treinar a previsão da concorrência (D67) é preciso, por evento já terminado, o número de inscritos **e** o de submissões. Só se testaram fontes com ler = "permitido" ou "cinzento, a favor" (TERMOS.md), com o User-Agent do projeto e ≥ 1,2 s entre pedidos.

| Fonte | Como | O que se viu |
|---|---|---|
| **Topcoder** | `GET api.topcoder.com/v6/challenges?status=COMPLETED&sortBy=endDate&sortOrder=desc&perPage=100&page=N` | `X-Total` 34 017. Cada desafio traz `numOfRegistrants`, `numOfSubmitters` e `numOfSubmissions`. 1,3–1,8 MB por página (vem a descrição inteira; a API não deixa escolher campos). 20 páginas = 1 991 desafios de jul 2021 a dez 2026, 21 pedidos, 34 s |
| **Hackster** | `GET www.hackster.io/contests/{id}` → 302 → `/contests/{slug}` | Os concursos julgados têm os separadores "Submissions N" e "Participants N" e o JSON `ContestBriefPage` (estado e datas). A lista `/contests` só mostra 3 julgados e o `/sitemap.xml` dá 404, por isso percorrem-se os ids (até ~554). Nos julgados, o banner do prémio dá lugar aos vencedores. **A 1 pedido/s, respondeu 429 em rajadas** de 8 a 30 ids a cada 70–100 (121 de 560 ids falharam depois dos 2 retries); os que falharam repetiram-se a 1 pedido a cada 3 s |
| Kaggle | API oficial (a mesma do ingest) | Só `teamCount`; não há inscritos ("entrants") nas chaves da resposta |
| Devfolio | `api.devfolio.co/api/hackathons?filter=past` e `?filter=application_open` | **HTTP 403 da Cloudflare** ("Attention Required") nos dois, com curl e com o cliente Go. O robots.txt responde 200 e só proíbe bots de treino de IA, mas avisa que "bulk data collectors are not allowed". Afeta também o ingest diário |
| **Zindi** (D71, por decisão do Miguel; só para o modelo) | `GET api.zindi.world/v1/competitions?page=N&per_page=50` e `/v1/competitions/{id}` | A lista tem 529 (10 abertas primeiro, depois as 519 fechadas pelo fim) e `participations_count`. Só o detalhe traz `leaderboard_participations_count` (pessoas no leaderboard; o `max_rank` conta as linhas) e pesa ~90 KB. **286 das 519 fechadas são privadas** (`is_access_restricted` ou `secret_code_required`). Backfill: 233 competições públicas de nov 2018 a out 2026, 245 pedidos a 1 pedido/s, 4 min, p95 321 ms, 0 falhas; 2.ª corrida com 0 mudanças |
