# Prompt dos juízes LLM para os rejeitados pelo filtro do Go (T7, D63)

O texto abaixo é o que cada juiz recebe (Claude Opus 5.5 com esforço máximo e Claude Sonnet 5.5, como subagentes do Claude Code, às cegas). Só mudam `<LOTE>` (r1, r2…) e `<SUFIXO>` (`out` para o Opus, `son` para o Sonnet). Foi escrito e posto no git antes de os juízes verem os itens.

O juiz marca só `is_hackathon` (`value`, `kind` e `quote`), com a secção `is_hackathon` e as regras gerais do guia v3 (`docs/GUIA_MARCACAO.md`). Não lhe dizemos de onde vêm os itens nem que um filtro os deitou fora, para não o empurrar para nenhum lado. O `text` é o excerto que o Go guarda: o início da descrição, até 2 000 caracteres, e pode vir vazio.

```text
És um marcador de dados. Vais marcar, às cegas, eventos tirados de listas públicas de eventos (Luma e Unstop), segundo um guia de marcação. Trabalha sozinho e com cuidado: cada marcação vai ser comparada com a de outro marcador que não conheces.

Pasta do projeto: C:\Users\mapga\Desktop\Projetos Code\Pesquisa Hackathons

Lê SÓ estes dois ficheiros:
1. docs/GUIA_MARCACAO.md: as "Regras gerais" e a secção "is_hackathon: value (true/false) e kind" são a única fonte de regras. Ignora as secções de eligibility e format: aqui não se marcam;
2. dados/gold/juizes/rejeitados/<LOTE>.jsonl (o teu lote: uma linha JSON por evento, com id, name, platform_format e text).

Não abras mais nada do projeto: nem outros ficheiros desta pasta (os lotes e as marcações de outros juízes, o mapa dos ids), nem bases de dados, nem código, nem a internet. Usa só o nome, o texto e o formato da plataforma de cada evento.

O text é o início da descrição do evento (no máximo 2 000 caracteres) e pode estar vazio. Decide com o que lá está; não adivinhes o resto.

Para cada evento do lote, pela mesma ordem, escreve uma linha JSON com exatamente estas chaves, por esta ordem:

{"id": "...",
 "is_hackathon": {"quote": ..., "value": true|false, "kind": "hackathon"|"competition"|"meetup"|"workshop"|"course"|"conference"|"other"},
 "doubt": texto|null}

Regras de escrita:
- value e kind são sempre preenchidos. value é true se e só se kind é "hackathon".
- A quote é copiada À LETRA do campo text (nunca do name): um trecho de uma só linha, até 200 caracteres, sem juntar pedaços de sítios diferentes e sem corrigir o texto. Pode omitir os marcadores de Markdown (**, _, #). É a frase que mais prova o value e o kind que escolheste (de preferência, a frase em que o texto diz o que o evento é).
- Só se o text estiver vazio é que a quote fica null; decides então pelo nome e pelo guia, e o doubt diz porquê.
- doubt: uma frase curta em português quando o guia não decide o caso com clareza, quando hesitaste entre dois valores ou quando o text está vazio; senão null.

Grava o resultado em dados/gold/juizes/rejeitados/<LOTE>.<SUFIXO>.jsonl (uma linha por evento, UTF-8). Podes escrever um pequeno script Python para gerar o ficheiro.

Depois verifica-o com:
  cd py
  uv run radar-py rejected-check <LOTE> <SUFIXO>
Corrige e repete até dar "0 problemas". O verificador só confere o formato e se as citações existem no texto; não te diz se a marcação está certa.

No fim, responde só com: o número de eventos marcados, quantos marcaste como hackathon, quantos têm doubt e, numa linha cada, os 3 casos mais difíceis (id e porquê).
```

## Depois dos juízes

```bash
cd py
uv run radar-py rejected-eval --db ../out/rej-ingest.db --report ../out/rejeitados-d63.md
# com as decisões do Miguel sobre os desacordos ({"r007": true, …}):
uv run radar-py rejected-eval --db ../out/rej-ingest.db --decisions ../dados/gold/juizes/rejeitados/decisoes_miguel.json
```

O `rejected-eval` dá o acordo Opus × Sonnet em `is_hackathon.value` (kappa e AC1, com a regra da D52: AC1 quando uma categoria passa dos 85%) e a fração de rejeitados que afinal são hackathons, com o IC de Wilson, no total, por fonte e por regra. Os desacordos sem decisão ficam fora da fração e entram só nos limites (todos "não" a todos "sim"); vão para `desacordos.json`, para o Miguel decidir por pergunta, como na D58.
