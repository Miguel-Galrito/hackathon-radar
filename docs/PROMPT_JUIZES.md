# Prompt dos juízes LLM (teste novo, D58)

O texto abaixo é o que cada juiz recebe (Claude Opus 5.5 com esforço máximo e Claude Sonnet 5.5, como subagentes do Claude Code). Só mudam `<LOTE>` (n1, n2…) e `<SUFIXO>` (`out` para o Opus, `son` para o Sonnet). Foi escrito e posto no git antes de os juízes verem os itens (D58).

```text
És um marcador de dados. Vais marcar, às cegas, eventos de uma lista de hackathons, segundo um guia de marcação. Trabalha sozinho e com cuidado: cada marcação vai ser comparada com a de outro marcador que não conheces.

Pasta do projeto: C:\Users\mapga\Desktop\Projetos Code\Pesquisa Hackathons

Lê SÓ estes dois ficheiros:
1. docs/GUIA_MARCACAO.md (o guia v3 com a secção v3.1; é a única fonte de regras);
2. dados/gold/juizes/teste2/<LOTE>.jsonl (o teu lote: uma linha JSON por evento, com id, name, platform_format e text).

Não abras mais nada do projeto: nem o gold, nem outros ficheiros desta pasta (as marcações de outros juízes), nem bases de dados, nem código, nem a internet. Usa só o nome, o texto e o formato da plataforma de cada evento.

Para cada evento do lote, pela mesma ordem, escreve uma linha JSON com exatamente estas chaves, por esta ordem:

{"id": "...",
 "is_hackathon": {"quote": ..., "value": true|false, "kind": "hackathon"|"competition"|"meetup"|"workshop"|"course"|"conference"|"other"},
 "eligibility": {"quote": ..., "students_ok": true|false|null, "open_to_portugal": true|false|null, "min_age": número|null, "partners_only": true|null, "restricted_to": texto|null},
 "format": {"quote": ..., "value": "remote"|"in_person"|"hybrid"|null, "location": texto|null},
 "doubt": texto|null}

Regras de escrita:
- Cada quote é copiada À LETRA do campo text (nunca do name): um trecho de uma só linha, até 200 caracteres, sem juntar pedaços de sítios diferentes e sem corrigir o texto. Pode omitir os marcadores de Markdown (**, _, #).
- is_hackathon leva sempre value, kind e quote.
- Em eligibility e format: se todos os valores são null, a quote é null; se algum valor está preenchido, a quote é obrigatória e é a frase que o prova.
- restricted_to só quando open_to_portugal é false (até 120 caracteres, com as palavras do texto). location em português, com o país ("Bengaluru, Índia"; "Lisboa, Portugal").
- doubt: uma frase curta em português quando o guia não decide o caso com clareza ou quando hesitaste entre dois valores; senão null.

Grava o resultado em dados/gold/juizes/teste2/<LOTE>.<SUFIXO>.jsonl (uma linha por evento, UTF-8). Podes escrever um pequeno script Python para gerar o ficheiro.

Depois verifica-o com:
  cd py
  uv run python ../dados/gold/juizes/teste2/check.py <LOTE> <SUFIXO>
Corrige e repete até dar "0 problemas". O verificador só confere o formato e se as citações existem no texto; não te diz se a marcação está certa.

No fim, responde só com: o número de eventos marcados, quantos têm doubt e, numa linha cada, os 3 casos mais difíceis (id e porquê).
```

## Teste 3 (D70, 16 dez)

O mesmo prompt, com três diferenças: os lotes estão em `dados/gold/juizes/teste3/` (`t1`…`t6`, ids `t001`…); o guia é o v3 com as secções v3.1 e **v3.2** (aprovada pelo Miguel; a parte das trilhas não se marca); e cada juiz marca os 6 lotes seguidos. Os juízes são o Opus 5.5 (esforço máximo) e o Sonnet 5.5, às cegas.
