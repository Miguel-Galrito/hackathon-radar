# Blueprint da tabela `hackathons`

> Fase 1. Este ficheiro diz o significado de cada coluna e de onde vem em cada fonte. Uma coluna nova só entra no schema depois de estar descrita aqui.

## Colunas previstas

| Coluna | Tipo | Significado | Devfolio | Unstop | Luma | MLH |
|---|---|---|---|---|---|---|
| `source` | TEXT | fonte (`devfolio`, `unstop`…) | | | | |
| `source_id` | TEXT | id estável na fonte; com `source` forma a chave do upsert | | | | |
| `kind` | TEXT | `hackathon`, `ml_competition` ou `watch` | | | | |
| `name` | TEXT | nome do evento | | | | |
| `url` | TEXT | página original do evento | | | | |
| `format` | TEXT | `remote`, `in_person` ou `hybrid` | | | | |
| `location` | TEXT | cidade e país, se for presencial | | | | |
| `starts_at` / `ends_at` | TEXT | início e fim (RFC 3339, UTC) | | | | |
| `registration_deadline` | TEXT | fim das inscrições | | | | |
| `submission_deadline` | TEXT | fim das submissões | | | | |
| `prize_total_usd` | INTEGER | soma dos prémios em dinheiro, em USD | | | | |
| `team_min` / `team_max` | INTEGER | tamanho da equipa | | | | |
| `eligibility` | TEXT | restrições (idade, país, estudantes…) | | | | |
| `organizers` | TEXT | organizadores e patrocinadores | | | | |
| `first_seen_at` / `last_seen_at` | TEXT | primeira e última vez vistos no ingest | | | | |
| `content_hash` | TEXT | hash do JSON bruto normalizado; se não mudar, não se reescreve | | | | |

As colunas de cada fonte preenchem-se na Fase 1, quando o adaptador dessa fonte estiver feito.
