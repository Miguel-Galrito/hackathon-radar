# Blueprint da tabela `hackathons`

O significado de cada coluna e de onde vem em cada fonte. Uma coluna nova só entra no schema (`migrations/`) depois de estar descrita aqui.

Regra geral: um campo vazio (`NULL` ou `[]`) quer dizer "a fonte não diz". Nunca se inventa um valor por omissão.

## Colunas

| Coluna | Tipo | Significado |
|---|---|---|
| `source` | TEXT | nome do adaptador (`devfolio`, `luma`…) |
| `source_id` | TEXT | id estável na fonte. Com `source`, é a chave do upsert |
| `kind` | TEXT | `hackathon`, `ml_competition` ou `watch` (página anual vigiada) |
| `name` | TEXT | nome do evento |
| `url` | TEXT | página original do evento: o link da página pública |
| `organizers` | JSON | organizadores, como array |
| `format` | TEXT | `remote`, `in_person` ou `hybrid` |
| `location` | TEXT | local em texto livre ("Lisboa, Portugal") |
| `country_code` | TEXT | país em ISO 3166-1 alfa-2 |
| `starts_at`, `ends_at` | TEXT | início e fim: `AAAA-MM-DD` ou RFC 3339 em UTC |
| `registration_deadline` | TEXT | fim das inscrições |
| `submission_deadline` | TEXT | fim das submissões |
| `prize_total` | INTEGER | soma dos prémios em dinheiro, na moeda da fonte |
| `prize_currency` | TEXT | ISO 4217 |
| `prize_cash_count` | INTEGER | número de prémios em dinheiro |
| `participants` | INTEGER | inscritos, tal como a fonte os conta |
| `team_min`, `team_max` | INTEGER | tamanho da equipa |
| `eligibility` | TEXT | restrições em texto curto (idade, país, estudantes…) |
| `themes` | JSON | temas e etiquetas, como array |
| `source_status` | TEXT | estado tal como a fonte o dá |
| `content_hash` | TEXT | sha256 do registo bruto canónico (ver `raw_snapshots`) |
| `norm_hash` | TEXT | sha256 dos campos normalizados (ver DECISOES D12) |
| `first_seen_at`, `last_seen_at` | TEXT | primeira e última vez que o ingest viu o item |
| `changed_at` | TEXT | última vez que o bruto ou a normalização mudaram |

As tabelas `raw_snapshots` e `runs` estão descritas nos comentários de `migrations/`.

## Por fonte

Uma linha por campo preenchido, com o campo da fonte de onde vem. Os campos que não aparecem ficam vazios nessa fonte. Os inscritos vêm do `Raw.Volatile` (DECISOES D19).

**devfolio** (`kind=hackathon`; só `type == HACKATHON`)
- `source_id` ← `uuid`; `name` ← `name`; `url` ← `https://<hackathon_setting.subdomain>.devfolio.co/`.
- `format` ← `is_hybrid` dá hybrid, `is_online` dá remote, senão in_person.
- `location` ← `city, state, country`, só quando não é remoto; `country_code` ← `country`, convertido de nome para ISO.
- `starts_at`, `ends_at` ← `starts_at`, `ends_at`; `registration_deadline` ← `hackathon_setting.reg_ends_at`.
- `prize_total`, `prize_currency` ← `/prizesAggregate`, só com uma moeda fiat; as stablecoins de dólar (USDC, USDT…) contam como USD 1:1 e somam-se aos USD (D62).
- `team_min` ← `team_min`; `team_max` ← `team_size`; `themes` ← `themes[].name`; `participants` ← `participants_count`.

**unstop** (`kind=hackathon`; filtro `LooksLikeHackathon(título, descrição)`)
- `source_id` ← `id`; `name` ← `title`; `url` ← `seo_url`; `organizers` ← `organisation.name`.
- `format` ← `region` (online, offline, hybrid); `location`, `country_code` ← `address_with_country_logo`.
- `ends_at` ← `end_date`; `registration_deadline` ← `regnRequirements.end_regn_dt`.
- `prize_total`, `prize_currency`, `prize_cash_count` ← `prizes[]` com `cash > 0` (com várias moedas fica só a contagem).
- `team_min`, `team_max` ← `regnRequirements.min_team_size`, `max_team_size`.
- `eligibility` ← `filters[type=eligible].name`; `themes` ← `workfunction[].name`.
- `source_status` ← `status`; `participants` ← `registerCount`.

**mlh** (`kind=hackathon`; Inertia, temporadas Y e Y+1)
- `source_id` ← `id`; `name` ← `name`; `url` ← `websiteUrl` (o link é do organizador, não da lista do MLH).
- `format` ← `formatType`; `location` ← `location`; `country_code` ← `venueAddress.country`.
- `starts_at`, `ends_at` ← `startsAt`, `endsAt`.
- `eligibility` ← `customFields.underserved_types`; `themes` ← `customFields.hackathon_focus`; `source_status` ← `status`.

**hackclub** (`kind=hackathon`)
- `source_id` ← `id`; `name` ← `name`; `url` ← `website`.
- `format` ← `hybrid`/`virtual`; `location` ← `city, state, country`; `country_code` ← `countryCode`.
- `starts_at`, `ends_at` ← `start`, `end`; `eligibility` = "high school" (o site é de hackathons do secundário).

**devevents** (`kind=hackathon`; JSON-LD de cada cartão em `dev.events/hackathons?page=N`; desde 12/12/2026)
- `source_id` ← o último segmento do `url` (ex.: `grain-zap-global-innovation-challenge-2026-4xlavo1f`); `name` ← `name`; `url` ← `url` (a página do evento no dev.events).
- `format` ← `eventAttendanceMode` (Offline → in_person, Online → remote, Mixed → hybrid); `location` ← `location.name` ("Mountain View, United States"); `country_code` ← `location.address.addressRegion` traduzido (só os países mais comuns; os outros ficam vazios).
- `starts_at`, `ends_at` ← `startDate`, `endDate`, só o dia (AAAA-MM-DD): a fonte dá a meia-noite UTC. Um evento acaba no fim do seu dia.
- `organizers` ← `performer.name`, se for uma Organization e diferente do nome do evento.
- Sem prémio, inscritos, equipa nem prazo de inscrição (a fonte não os dá). Filtro: a `description` diz "hackathon" (o tipo que o dev.events atribui) ou o nome parece um hackathon.

**luma** (`kind=hackathon`; pesquisa de Lisboa + 6 pesquisas globais sem cidade (12/12/2026) + JSON-LD de cada evento; um evento visto em várias pesquisas lê-se uma vez; filtro por regras)
- `source_id` ← `event.api_id`; `name` ← `event.name`; `url` ← `https://luma.com/` + `event.url`.
- `organizers` ← JSON-LD `organizer`, só as organizações.
- `format` ← JSON-LD `eventAttendanceMode` ou `event.location_type`.
- `location`, `country_code` ← `geo_address_info` ou JSON-LD `address`.
- `starts_at`, `ends_at` ← `event.start_at`, `end_at` (UTC).
- `participants` ← `guest_count`, só com a lista de convidados pública e > 0. Com a lista escondida, a API dá 0, mesmo num evento esgotado.

**hackathonmaxxing** (`kind=hackathon`; API `/lisbon.json`)
- `source_id` ← `id`; `name` ← `title`; `url` ← `page_url`; `organizers` ← `organizer`.
- `format` ← `mode`; `location` ← `location` ou `venue`; `country_code` ← `country`.
- `starts_at`, `ends_at` ← `start`, `end`; `registration_deadline` ← `reg_deadline`.
- `prize_total`, `prize_currency` ← `extract.Money(prize)`; `themes` ← `themes`; `participants` ← `participants`.

**tecnico** (`kind=hackathon`; RSS)
- `source_id` ← id do post; `name` ← `title`, sem "[Esgotado]"; `url` ← `link`.
- `starts_at` ← `pubDate` (dia); `ends_at` ← "Data: De X a Y"; `location` ← "Local:".
- `format` ← presencial, se houver local; `source_status` = "esgotado", quando o título o diz.

**zindi** (`kind=ml_competition`; lista + detalhe)
- `source_id` ← `id`; `name` ← `title`; `url` ← `https://zindi.world/competitions/{id}`; `organizers` ← `organization`.
- `starts_at`, `ends_at` ← `start_time`, `end_time`.
- `registration_deadline` ← `entries_close_at`; `submission_deadline` ← `submissions_closed_at`.
- `prize_total`, `prize_currency` ← `extract.Money(reward)`, quando `reward_type=prize`.
- `team_max` ← `max_number_of_participants_per_team`, ou 1 se `allow_teams=false`.
- `eligibility` ← acesso restrito, código secreto, verificação de telefone.
- `themes` ← `industry` + `skills`; `source_status` ← `open`; `participants` ← `participations_count`.

**kaggle** (`kind=ml_competition`; API oficial `/api/v1/competitions/list?group=general&sortBy=latestDeadline` com a chave pessoal; D60)
- Só as abertas (`deadline` no futuro e `submissionsDisabled` falso) e **sem as "Getting Started"** (permanentes, D60).
- `source_id` ← o fim do `ref`/`url` (a API dá o URL inteiro; ex.: `titanic`); `name` ← `title`; `url` ← `https://www.kaggle.com/competitions/{ref}`; `organizers` ← `organizationName`.
- `format` ← `remote` (as competições do Kaggle são todas online).
- `starts_at` ← `enabledDate`; `ends_at` e `submission_deadline` ← `deadline`; `registration_deadline` **fica vazio**: a API não dá o prazo de entrada, e o `mergerDeadline` (juntar equipas) não é o mesmo (D60).
- `prize_total`, `prize_currency` ← `extract.Money(reward)` ("50,000 Usd"); "Knowledge", "Kudos", "Swag" ou "3 Swag" ficam vazios.
- `team_max` ← `maxTeamSize`; `themes` ← `category` + `tags[].name`; `source_status` ← `open` (só entram as de prazo futuro).
- `participants` ← `teamCount`: **equipas, não pessoas** (vai no `Volatile`, fora do `content_hash`).
- Nunca entra na página pública (termos, D59).

**hackquest** (`kind=hackathon`; RSC da lista `www.hackquest.io/hackathons` e da página `/hackathons/<alias>` de cada ativo; D62)
- Só os da lista "All Hackathon" (ativos) com o `registrationClose` (ou, sem ele, o `submissionClose`) no futuro.
- `source_id` ← `id` (UUID); `name` ← `name`; `url` ← `https://www.hackquest.io/hackathons/{alias}`; `organizers` ← `info.host`.
- `format` ← `info.mode` (`ONLINE` → remote, `HYBRID` → hybrid, `OFFLINE` → in_person [?], outro → vazio); `location` ← `info.address`, só quando não é remoto. Sem `country_code` (a morada não traz o país).
- `starts_at` ← `timeline.submissionOpen` (ou `registrationOpen`); `ends_at` e `submission_deadline` ← `timeline.submissionClose`; `registration_deadline` ← `timeline.registrationClose`. O `rewardTime` (anúncio dos vencedores) fica só no bruto.
- `prize_total`, `prize_currency` ← soma de `rewards[].totalRewards` por moeda, só fiat ISO 4217 **e as stablecoins de dólar (USDC, USDT, USDG, DAI, PYUSD, FDUSD) como USD 1:1** (D62), e só com uma moeda. Os outros tokens e "Other" (créditos, viagens) ficam de fora, como no Devfolio. O `totalRewards` do hackathon soma tudo isso e não se usa.
- `themes` ← `ecosystem[].type` + `info.teachStack`, sem "All"; `source_status` ← `currentStatus` sem os `USER_*`, separados por vírgulas (ex.: `REGISTER,SUBMIT,VOTE_NOT_OPEN`).
- `participants` ← `participants` (vai no `Volatile`).
- Sem equipa nem elegibilidade (a fonte não os dá). Nunca entra na página pública (termos, D59).

**hackster** (`kind=hackathon`: concursos de projeto com júri, sem leaderboard)
- `source_id` ← `id`; `name` ← `name`; `url` ← `https://www.hackster.io` + `url`; `organizers` ← `sponsors[].name`.
- `starts_at` ← `start_date_in_pdt` (UTC); `ends_at`, `submission_deadline` ← `end_date_in_pdt`.
- `prize_total` (USD) ← "Total prize pool of $X" na página do concurso; `participants` ← separador "Participants".
- `source_status` ← `status`.

**topcoder** (`kind=ml_competition` para Data Science e Marathon Match, senão `hackathon`)
- `source_id` ← `id`; `name` ← `name`; `url` ← `https://www.topcoder.com/challenges/{id}`.
- `starts_at`, `ends_at` ← `startDate`, `endDate`.
- `registration_deadline` ← `registrationEndDate`; `submission_deadline` ← `submissionEndDate`.
- `prize_total` (USD), `prize_cash_count` ← `prizeSets` PLACEMENT.
- `themes` ← `tags` + `skills`; `source_status` ← `status`; `participants` ← `numOfRegistrants`.

**watch** (`kind=watch`; uma página = um item)
- `source_id` ← chave fixa (`cassini`, `hackupc`…); `name` ← nome fixo; `url` ← a página.
- O bruto é `{"url", "text"}`: o bloco de texto vigiado, sem datas relativas, contadores, emails e tokens.

# Tabela `rejected` (T7, D63)

Criada pela migração `0006_rejected.sql`. **Só o Go escreve; o Python só lê** (o *authorizer* de `py/radar/db.py` recusa escritas nela). Tem os itens que o filtro "é um hackathon?" de uma fonte deitou fora, para se medir a revocação do filtro. Hoje só o Luma e o Unstop têm filtro com rejeitados gravados (`sources.Rejecter`).

Um item rejeitado nunca entra em `hackathons`, nem em `raw_snapshots`. Upsert por (`source`, `source_id`), como em `hackathons`: com os mesmos factos, a mesma regra e o mesmo excerto, só mudam o `last_seen_at` e o `run_id`. Os rejeitados não contam nos itens nem nos erros do run.

| Coluna | Tipo | Significado |
|---|---|---|
| `source`, `source_id` | TEXT | o item, com o mesmo id que teria em `hackathons` |
| `name`, `url` | TEXT | nome e página do evento, do `Normalize` da fonte (os mesmos campos que em `hackathons`) |
| `format` | TEXT | `remote`, `in_person` ou `hybrid`, do `Normalize`; vazio se a fonte não diz |
| `starts_at`, `ends_at` | TEXT | do `Normalize`: `AAAA-MM-DD` ou RFC 3339 em UTC; vazios se a fonte não os dá (o Unstop não dá o início) |
| `rule` | TEXT | a regra que o deitou fora: `no_hack_term` (nem o nome nem o texto têm um termo de `extract.LooksLikeHackathon`) ou `not_hackathon_type` (Unstop: `type` diferente de `hackathons`). O tipo vê-se primeiro |
| `excerpt` | TEXT | o início do texto que o filtro leu, até 2 000 caracteres, sem cortar uma palavra a meio. Luma: a `description` do JSON-LD. Unstop: o `details` sem HTML. Serve só para os juízes da medição; **nunca vai para a Sheet, a página pública nem o git** (D63) |
| `run_id` | TEXT | o último run que o viu |
| `first_seen_at`, `last_seen_at` | TEXT | primeira e última vez que o ingest o rejeitou |
| `changed_at` | TEXT | última vez que um facto, a regra ou o excerto mudou |

O que **não** entra: os eventos do Luma que já acabaram e os repetidos noutra pesquisa (não chegam ao filtro), e as oportunidades do Unstop com as inscrições fechadas (idem).

# Tabela `past_events` (Fase 4, D67)

Criada pela migração `0007_past_events.sql`. É do Go: só o `radar backfill` escreve nela, e o Python só a lê (`py/radar/ml/concurrency.py`). Uma linha por evento **já terminado** com as duas contagens: inscritos e submissões. Serve para treinar a previsão da concorrência real. Só factos: nada de descrições, regras, nomes de vencedores nem imagens. Não tem chave estrangeira para `hackathons`, porque o ingest só lê eventos abertos. O backfill não escreve em `runs`: um run "ok" faria o ranking dar como fechados os itens que esse run não viu.

| Coluna | Tipo | Significado |
|---|---|---|
| `source`, `source_id` | TEXT | a fonte e o id estável nela; a chave do upsert |
| `kind` | TEXT | `hackathon` ou `ml_competition` |
| `category` | TEXT | o tipo na fonte, tal como vem |
| `name`, `url` | TEXT | nome e página do evento |
| `starts_at`, `ends_at` | TEXT | início e fim, RFC 3339 em UTC |
| `registrants` | INTEGER | inscritos no fim (> 0) |
| `submitters` | INTEGER | pessoas (ou equipas) que submeteram, quando a fonte as conta |
| `submissions` | INTEGER | entregas; pode haver várias por pessoa. Pelo menos uma das duas contagens existe |
| `prize_total`, `prize_currency`, `prize_count` | INTEGER, TEXT, INTEGER | soma e número dos prémios |
| `source_status` | TEXT | estado na fonte (`COMPLETED`, `JUDGED`…) |
| `content_hash` | TEXT | sha256 do JSON canónico do registo; igual = `last_seen_at` só |
| `first_seen_at`, `last_seen_at`, `changed_at` | TEXT | como em `hackathons` |

**topcoder** (`/v6/challenges?status=COMPLETED&sortBy=endDate&sortOrder=desc`, `--pages` páginas de 100)
- Ficam de fora: estados que não são `COMPLETED`, tarefas atribuídas (`task.isTask`), grupos privados, nomes de teste e `is_test_challenge`, sem inscritos, sem nenhuma contagem de submissões. Os "fun challenges" (Marathon Matches sem prémio em dinheiro) entram.
- `kind` ← `ml_competition` para Data Science ou Marathon Match, senão `hackathon`; `category` ← `track.name/type.name` (ex.: `Development/First2Finish`).
- `registrants` ← `numOfRegistrants`; `submitters` ← `numOfSubmitters`; `submissions` ← `numOfSubmissions`.
- `prize_total` (USD), `prize_count` ← os prémios PLACEMENT em USD.

**hackster** (`/contests/{id}` → 302 → `/contests/{slug}`, ids de `--ids`, ex.: `1-560` ou `67-74,144-170`)
- Ficam de fora: 404, rascunhos (`DRAFT`), os que ainda não acabaram, sem inscritos ou sem o separador Submissions.
- `source_id` ← `challenge.id`; `name` ← o `h1`; `url` ← o URL final; `category` ← `contest_type`; `source_status` ← `status`; datas ← `start_date`, `end_date` (do JSON `ContestBriefPage`).
- `registrants` ← separador "Participants"; `submissions` ← separador "Submissions" (projetos; com `allow_multiple_entries` uma pessoa pode ter vários). `submitters` fica vazio.
- O prémio fica vazio: nos concursos julgados a página só diz o valor de alguns prémios, quase todos hardware.

**zindi** (D71; `/v1/competitions?page=N&per_page=50` e `/v1/competitions/{id}` de cada fechada pública). Só para o modelo, por decisão do Miguel (TERMOS.md); nunca na página pública.
- Ficam de fora: as abertas, as privadas (`is_access_restricted` ou `secret_code_required`), sem inscritos, sem fim ou com o fim no futuro, sem `leaderboard_participations_count` e os detalhes com 404.
- `kind` ← `ml_competition`; `url` ← `https://zindi.world/competitions/{id}`; datas ← `start_time`, `end_time`; `source_status` ← `closed`.
- `registrants` ← `participations_count`; `submitters` ← `leaderboard_participations_count` (pessoas no leaderboard: numa equipa contam todos os membros; o `max_rank`, as linhas do leaderboard, não se guarda). `submissions` fica vazio.
- `category` fica vazio: o ranking não sabe o tipo das competições abertas, e o modelo tem de ver o mesmo grupo (`zindi/-`) no treino e no ranking.
- `prize_total`, `prize_currency` ← `reward` com `reward_type = prize`, pelo mesmo parser do ingest (`$10 000 USD`, `€2 000 EUR`, `R25 000 ZAR`). `prize_count` fica vazio, como no ingest. O Python converte os prémios que não estão em USD com as taxas do BCE (`fx_rates.json`).

# Tabelas do Python (Fase 2)

Criadas pela migração `0003_python_rank.sql` (o Go é o dono do esquema), mas só o Python escreve nelas. O guarda está no código: a ligação do Python tem um *authorizer* do SQLite que recusa escritas fora de `extractions`, `predictions` e `decisions`, e qualquer DDL (`py/radar/db.py`). A tabela `extractions` chega na Fase 3.

## `predictions`

Uma linha por item e por modelo. Na Fase 2, o modelo é o ranking por regras com um perfil.

| Coluna | Tipo | Significado |
|---|---|---|
| `source`, `source_id` | TEXT | o item (chave estrangeira para `hackathons`) |
| `model` | TEXT | `rank-v3/pessoal` (perfil.yaml) ou `rank-v3/generico` (perfil.example.yaml, o da página pública), com o modelo de concorrência (D67); `rank-v2/…` sem ele. Até 13 dez 2026 era `rank-v1/…` (D61) |
| `status` | TEXT | `open`, `closing` (prazo em ≤ 7 dias), `closed` (inscrições fechadas, ou o item não apareceu no último run ok da fonte), `past`, `ineligible`, `unavailable` (presencial num dia indisponível do perfil), `declined` (decisão "Não vou" na Sheet), `duplicate` |
| `score` | REAL | pontuação do ranking (ver o README); só em `open` e `closing` |
| `rank` | INTEGER | posição entre os `open` e `closing`; 1 = melhor |
| `details` | JSON | as parcelas e os motivos (abaixo) |
| `details_hash` | TEXT | sha256 de status, score, rank e details |
| `computed_at` | TEXT | último cálculo (RFC 3339, UTC) |
| `changed_at` | TEXT | última vez que o `details_hash` mudou. Um 2.º cálculo sem mudanças não lhe toca |

Chaves do `details`:
- `reason`, `reason_kind`: o motivo do estado. `reason_kind` é `exclusion` (exclusões do perfil), `level` (só para o secundário), `format`, `distance` (presencial ou híbrido fora dos locais do perfil) ou `text` (regra de texto: ronda regional);
- `prize_eur`: o prémio convertido com a taxa do BCE de `fx_date`;
- `participants_eff`, `participants_imputed`: os inscritos usados no cálculo (com o mínimo de 30) e se foram imputados pela mediana;
- `hours`, `hours_basis`: as horas estimadas e a regra que as deu;
- `cv`: o peso no CV (1–5) da tabela do perfil;
- `deadline`, `deadline_kind`, `days_left`: o prazo que interessa (`registration`, `submission`, `start` ou `end`), em dia de Lisboa;
- `deadline_mult`: o fator do prazo (0,5, 0,7 ou 1);
- `p_any`: nº de prémios em dinheiro ÷ inscritos, limitado a 1;
- `submissions_eff`, `submissions_basis` (rank-v3, D67): as submissões previstas, que dividem o prémio no score, e de onde vêm (`modelo de concorrência`, `mediana das competições de ML do histórico` ou `equipas no leaderboard`); vazios no rank-v2;
- `p_win` (rank-v3): nº de prémios em dinheiro ÷ submissões previstas, limitado a 1;
- `duplicate_of`: `fonte:id` do item que ficou, nos duplicados;
- `decision`: a última decisão da coluna U;
- `notes`: notas para a coluna R da Sheet;
- `fx_date`: a data da taxa de câmbio.

## `decisions`

O histórico das colunas U ("Decisão do Miguel") e V ("Notas do Miguel") da Sheet. Só entra uma linha quando o par (U, V) muda, incluindo quando é apagado.

| Coluna | Tipo | Significado |
|---|---|---|
| `id` | INTEGER | ordem de leitura |
| `source`, `source_id` | TEXT | o item (chave estrangeira para `hackathons`), encontrado pelo link da coluna S |
| `decision` | TEXT | coluna U, tal como escrita (a lista sugere Vou, Talvez, Inscrito, Submetido, Não vou) |
| `notes` | TEXT | coluna V |
| `origin` | TEXT | `sheet` |
| `read_at` | TEXT | quando foi lida (RFC 3339, UTC) |

## Colunas da Google Sheet (separador "Radar")

A–T são escritas pelo código a partir de `hackathons` e `predictions`; U e V são só do Miguel.

| Col | Vem de |
|---|---|
| A Rank ROI | `predictions.rank`, ou "—" |
| B Hackathon, C Organizador | `name`, `organizers` |
| D Formato, E Local | `format` (Remoto, Presencial, Híbrido, "—" se a fonte não diz); `location`, ou "Online" |
| F Prémios, G Moeda, H Nº prémios | `prize_total`, `prize_currency`, `prize_cash_count`, na moeda da fonte |
| I Inscritos | `participants`, tal como a fonte os conta (vazio se não diz) |
| J Prémio por inscrito | fórmula `=IFERROR(INDEX(F:F,ROW())/INDEX(I:I,ROW()),"—")`, que sobrevive ao sort |
| K Inscrições até | `registration_deadline` |
| L Submissão / evento | presencial: os dias do evento; remoto: a janela de submissão |
| M Horas | `details.hours` e a regra |
| N Tamanho da equipa | `team_min`–`team_max`, ou "Não verificado" |
| O Peso no CV | `details.cv` |
| P Temas | `themes` (até 5) |
| Q Como funciona | por tipo (competição de ML, concurso do Hackster); o resto chega na Fase 3 |
| R Notas | "NOVO (d mmm)." durante 7 dias, `details.notes`, o prémio em euros e a fonte |
| S Link | `url`: é a chave da linha |
| T Estado | `predictions.status` em texto ("Fecha em 3 dias", "Não vais (exame 15 jan)"…) |
| U, V | do Miguel; lidas para `decisions` |

## `extractions` (Fase 3)

Criada pela migração `0004_extractions.sql`; só o Python escreve nela. Tem uma linha por item, versão do bruto, fornecedor, modelo e versão do prompt. É também o registo de cada chamada.

| Coluna | Tipo | Significado |
|---|---|---|
| `id` | INTEGER | ordem de gravação |
| `source`, `source_id` | TEXT | o item (chave estrangeira para `hackathons`) |
| `content_hash` | TEXT | o bruto que a LLM leu; se o item mudar, a linha deixa de ser a atual |
| `provider` | TEXT | `gemini`, `github`, `groq` ou `ollama` |
| `model` | TEXT | o id do modelo no fornecedor |
| `prompt_version` | TEXT | a versão do prompt e do esquema (`x1`) |
| `status` | TEXT | `ok` (validou), `invalid` (não validou depois de 1 reparação) ou `error` (rede, 5xx, 4xx). Só `error` volta a ser tentada |
| `output` | JSON | a `Extraction` validada, já sem os campos cujas citações não existem no texto |
| `quotes_total`, `quotes_found` | INTEGER | citações dadas pela LLM e quantas existem mesmo no texto |
| `latency_ms` | INTEGER | soma das tentativas |
| `attempts` | INTEGER | tentativas (os retries e a reparação contam) |
| `http_429` | INTEGER | respostas 429 recebidas |
| `input_tokens`, `output_tokens` | INTEGER | do `usage` da resposta |
| `error` | TEXT | o erro, quando há |
| `created_at` | TEXT | RFC 3339, UTC |
| `raw` | TEXT | a resposta do modelo tal como veio (migração 0005); o `radar-py reverify` volta a verificar as citações a partir dela |

O JSON de `output` segue `py/radar/enrich/schema.py`. Cada campo tem os valores e uma `quote`:

| Campo | Valores |
|---|---|
| `is_hackathon` | `value` (bool) e `kind` (`hackathon`, `competition`, `meetup`, `workshop`, `course`, `conference`, `other`) |
| `eligibility` | `students_ok`, `open_to_portugal` e `partners_only` (bool), `min_age` (int), `restricted_to` (texto curto) |
| `team` | `min`, `max` (1–50) |
| `platform` | `required`: a plataforma, API ou SDK obrigatório |
| `trains_models` | `value`: treina, afina ou avalia modelos (uma app ou um agente que chama uma API não conta) |
| `travel` | `value`: há apoio de viagem |
| `how_it_works` | `summary`: até 240 caracteres, em português, por palavras próprias |
| `hours` | `value`: horas de trabalho para um projeto competitivo (1–300) |
| `format` | `value` (`remote`, `in_person`, `hybrid`: como se entra) e `location` (onde se tem de estar), desde o x3 |
| `prizes`, `sponsors` | `prizes.items[]` (lugar, valor, moeda, dinheiro ou não, citação por prémio) e `sponsors.names[]`, desde o x3 |
| `eligibility.students_quote` | x5 (D68): a citação própria de `students_ok`; sem ela, `students_ok` apoia-se na `quote` |
| `tracks` | x5 (D68): `items[]`, uma por trilha (`name`, `team_min`, `team_max`, `hours`, `format`, `what`, `quote`); vazio com menos de 2 trilhas. A Sheet mostra uma linha por trilha |

O `predictions.details` ganhou `llm_summary`, `llm_team` e `llm_platform` (vazios sem modelo adotado), e o `reason_kind` pode ser `llm`.
