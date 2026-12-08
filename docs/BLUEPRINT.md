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
- `prize_total`, `prize_currency` ← `/prizesAggregate`, só com uma moeda fiat.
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

**luma** (`kind=hackathon`; pesquisa de Lisboa + JSON-LD de cada evento; filtro por regras)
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
