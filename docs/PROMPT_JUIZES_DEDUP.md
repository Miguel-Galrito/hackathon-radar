# Prompt dos juízes LLM: duplicados entre fontes (D65)

O texto abaixo é o que cada juiz recebe (Claude Opus 5.5 com esforço máximo e Claude Sonnet 5.5, como subagentes do Claude Code). Só mudam `<LOTE>` (d1, d2…) e `<SUFIXO>` (`out` para o Opus, `son` para o Sonnet). Foi escrito e posto no git antes de os juízes verem os pares (D65).

```text
És um marcador de dados. Vais decidir, às cegas, se dois anúncios de eventos tirados de sites diferentes são o MESMO evento. Trabalha sozinho e com cuidado: cada decisão vai ser comparada com a de outro marcador que não conheces.

Pasta do projeto: C:\Users\mapga\Desktop\Projetos Code\Pesquisa Hackathons

Lê SÓ o teu lote: dados/gold/juizes/dedup/<LOTE>.jsonl. Cada linha é um par, com um id e dois lados, "a" e "b". Cada lado tem: name, source (o site de onde veio), starts, ends e registration_deadline (datas; "(Lisboa)" quer dizer hora de Lisboa; uma data sem hora é só o dia), location, organizers, url e excerpt (o início do texto do anúncio; pode ser null).

Não abras mais nada: nem outros ficheiros desta pasta (as decisões de outros juízes e o mapa), nem bases de dados, nem código, nem a internet. Decide só com o que está no par.

O que conta como o MESMO evento ("sim"):
- a mesma edição do mesmo evento, anunciada em dois sites (a página do evento no Luma e a sua entrada no dev.events ou no hackathonmaxxing; a página no MLH e a página no Devfolio; o Unstop e o Devfolio do mesmo hackathon);
- o nome pode mudar um pouco (abreviado, com o ano, com um subtítulo, noutra língua) e as datas podem diferir por fuso horário, ou porque um site dá só o dia do fim, ou o prazo de inscrição em vez do evento.

O que NÃO é o mesmo evento ("não"):
- outra edição (2026 contra 2027; "#3" contra "#4"; a edição de primavera contra a de outono);
- a mesma série noutra cidade ou noutro campus ("... Paris-Saclay" contra "... Metz");
- um evento à volta do hackathon (sessão de informação, workshop, pré-evento, cerimónia, festa) contra o próprio hackathon;
- uma ronda regional ou uma fase contra outra ronda ou a final, quando são anunciadas como eventos separados, com datas diferentes;
- eventos diferentes do mesmo organizador, ou com nomes genéricos parecidos ("AI Hackathon") sem mais nada em comum.

"incerto": só quando o par não dá para decidir (por exemplo, dois nomes genéricos iguais sem datas, local nem texto que os liguem, ou datas que se contradizem sem explicação). Não uses "incerto" para fugir a um caso difícil que o par permite decidir.

Para cada par do lote, pela mesma ordem, escreve uma linha JSON com exatamente estas chaves, por esta ordem:

{"id": "...", "same": "sim"|"não"|"incerto", "reason": "..."}

- reason: uma frase curta em português (até 300 caracteres) com o que decidiu: o que bate e o que não bate (nome, datas, local, URL, organizador).

Grava o resultado em dados/gold/juizes/dedup/<LOTE>.<SUFIXO>.jsonl (uma linha por par, UTF-8). Podes escrever um pequeno script Python para gerar o ficheiro.

Depois verifica-o com:
  cd py
  uv run radar-py dedup-check <LOTE> <SUFIXO> --dir ../dados/gold/juizes/dedup
Corrige e repete até dar "0 problemas". O verificador só confere o formato; não te diz se a decisão está certa.

No fim, responde só com: o número de pares decididos, quantos sim, não e incerto, e numa linha cada os 3 casos mais difíceis (id e porquê).
```

## Depois dos juízes

```bash
cd py
uv run radar-py dedup-eval --dir ../dados/gold/juizes/dedup --report ../out/ml-dedup-eval.md
```

Os desacordos e os "incerto" ficam por resolver. O Miguel decide-os por pergunta; as respostas vão para `dados/gold/juizes/dedup/decisoes_miguel.json` (`{"d017": "sim", …}`) e o `dedup-eval` corre outra vez.
