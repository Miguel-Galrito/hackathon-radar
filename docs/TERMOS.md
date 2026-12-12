# Termos das fontes

Lidos a **8 dez 2026**. Esta é uma leitura de engenharia para decidir o que o radar faz. Não é aconselhamento jurídico.

Os termos mudam. Volta a lê-los antes da primeira publicação e sempre que entrar uma fonte nova.

**Regra do projeto (CLAUDE.md, regra 8):** nada vai para a página pública de uma fonte com "Publicar = proibido" ou com termos por ler. O `robots.txt` não substitui os termos. Permitir um caminho no robots não dá licença contratual para o recolher.

## Resumo

| Fonte | Termos (versão) | robots.txt | Ler (ingest) | Publicar factos | Estado |
|---|---|---|---|---|---|
| Devpost | [termos](https://info.devpost.com/terms), 5 dez 2025 | permite `*` | **proibido** sem autorização escrita | **proibido** | fora, à espera de decisão |
| Devfolio | [termos](https://devfolio.co/terms-of-use), 29 dez 2020 | permite tudo | cinzento, a favor | cinzento, a favor | adaptador feito |
| Unstop | [termos](https://unstop.com/legal/terms-of-use), sem data | `Allow: /api/public/*` | cinzento, a favor | cinzento, a favor | adaptador feito |
| Luma | [termos](https://luma.com/terms), sem data | permite; `api.lu.ma` só bloqueia `/insights/` | cinzento, a favor | cinzento, a favor | adaptador feito (ver a decisão abaixo) |
| MLH | [termos](https://www.mlh.com/terms), 16 jun 2021 | `Allow: /` | cinzento, a favor (uso pessoal) | cinzento, contra | adaptador feito; não publicar sem perguntar |
| Hack Club | [/data](https://hackathons.hackclub.com/data), sem data; repo MIT | sem robots (404) | permitido | permitido, **com crédito** | adaptador feito |
| hackathonmaxxing | [/dev](https://www.hackathonmaxxing.com/dev) e /legal, 22 nov 2026 | só bloqueia `/admin`, `/api/admin`, `/auth/` | permitido (API oficial) | permitido, **com atribuição** | adaptador feito |
| Técnico | Termos e Condições, 25 nov 2026; Direitos de Autor, 21 jun 2016 | só bloqueia `/wp-admin/`, `/login`… | cinzento, a favor (RSS público) | cinzento, a favor (só factos) | adaptador feito |
| Zindi | [termos](https://zindi.world/terms), sem data | `api.zindi.world` sem regras | cinzento, contra | cinzento, contra | adaptador feito (só factos no bruto); não publicar sem perguntar |
| Hackster | [termos](https://www.hackster.io/terms), 11 ago 2023 | permite `/contests` | cinzento, a favor | cinzento, a favor | adaptador feito |
| Topcoder | [termos](https://www.topcoder.com/policy/terms-and-conditions/), 11 mai 2022 | `api.topcoder.com` sem robots (404) | cinzento, a favor (uso pessoal) | cinzento, contra | adaptador feito (0 ativos sem login) |
| Páginas vigiadas | ver "watch" abaixo | — | cinzento, a favor | depende da página | 5 de 6 a responder |
| Luma (pesquisa global) | os mesmos termos do Luma | `api.lu.ma` só proíbe `/insights/` | cinzento, a favor | cinzento, a favor | adaptador estendido a 12 dez (6 pesquisas globais) |
| dev.events | sem página de termos (só /about, FAQ) | permite `*`; proíbe só os bots da Meta | cinzento, a favor | **por ler** (não há termos) | adaptador feito a 12 dez; **fora da página pública** (não está em `PUBLISHABLE`) |
| HackQuest | **por ler** | proíbe `/api/`, `/auth/`; permite `/hackathons/` | por ler | **por ler** | medido a 12 dez |
| Kaggle | [termos](https://www.kaggle.com/terms) e a API oficial | — | permitido com chave pessoal | por ler | precisa da chave do Miguel |
| Meetup | [termos](https://help.meetup.com/hc/en-us/articles/360027447252), 1 out 2026 | **proíbe o URL de pesquisa** (`/*?keywords=*`) | cinzento, contra | **proibido** | fora |
| Eventbrite | Terms of Service §13.1, 20 ago 2025 | permite a página de pesquisa | **proibido** | **proibido** | fora |
| Starfield Labs (ex-lablab.ai) | [termos](https://starfieldlabs.ai/terms), sem data | permite as páginas; proíbe `/api/` | **proibido** fora do servidor MCP (pede conta) | **proibido** | fora |
| DrivenData | [termos](https://www.drivendata.org/termsofuse/), 7 ago 2014 | permite `/competitions/` | **proibido** | **proibido** | fora |

**Regra para a página pública (Fase 2):** só entram as fontes com "Publicar" permitido ou cinzento a favor. As que estão em cinzento contra (MLH, Zindi, Topcoder, HackUPC) só entram depois de perguntar à fonte.

Legenda:
- **proibido:** os termos excluem isto de forma explícita.
- **cinzento, a favor:** os termos não falam disto e nada aponta contra.
- **cinzento, contra:** os termos não falam disto diretamente, mas apontam contra.

## Devpost

- **O que dizem:**
  - A secção 4 proíbe usar software, scripts, robôs ou outros meios, manuais ou automáticos, para fazer scraping, crawling ou spidering de qualquer página do site.
  - A secção 7(A) trata o conteúdo e os dados do site como do Devpost.
- **O que isto quer dizer:**
  - O endpoint JSON medido em `FONTES.md` é público e o robots permite-o, mas o contrato proíbe a recolha automática.
  - Isto vale para qualquer recolha automática, incluindo um agente a navegar no site.
- **Opções:**
  1. Pedir autorização por escrito ao Devpost. Explicar que é um projeto pessoal e open source, a 1 pedido/s, que só publica factos e que põe sempre o link de volta.
  2. Tirar o Devpost do ingest automático. Os hackathons do Devpost entram à mão (por exemplo, colando o link na Sheet).
  3. Usar só fontes secundárias que já listam eventos do Devpost (como os sites dos organizadores) e ler os termos de cada uma.
- **Até haver decisão:**
  - o adaptador do Devpost não corre contra o site;
  - não se gravam fixtures novas do Devpost;
  - o Devpost não aparece na página pública.

## Devfolio

- **O que dizem:**
  - não há cláusula sobre scraping nem sobre acesso automático;
  - proíbem interferir com o funcionamento do serviço.
- **O que isto quer dizer:**
  - ler a 1 pedido/s, sem login, cabe nos termos;
  - publicar factos com link cabe nos termos.

## Unstop

- **Como foram lidos:** pelo Chrome. O web fetch só recebia o ecrã de cookies.
- **O que dizem:**
  - não há cláusula sobre scraping, robôs ou acesso automático;
  - as regras de conduta tratam do conteúdo que os utilizadores carregam;
  - uma cláusula proíbe pôr partes do site em cache num proxy para pessoas sem registo, mas fala dos serviços com conta (email, páginas pessoais), não das listagens públicas;
  - a lei aplicável é a da Índia, com os tribunais de Delhi;
  - para usar a plataforma é preciso ter 18 anos.
- **O que isto quer dizer:**
  - ler só por `/api/public/*`, que o robots permite, sem login;
  - não servir páginas da Unstop, só factos com link.

## Luma

- **O que dizem:**
  - só se pode aceder ao serviço pelas interfaces que eles suportam publicamente;
  - o conteúdo do site está protegido por direitos de autor.
- **O que isto quer dizer:**
  - ler só as páginas públicas dos eventos e o que o próprio site expõe sem login;
  - nada de API privada nem de chaves de outras pessoas;
  - na página pública vão só factos: nome, data, local e link.

## MLH

- **O que dizem:**
  - o conteúdo é para uso pessoal e não comercial;
  - proíbem reproduzir ou publicar o conteúdo, incluindo a seleção e a organização dele.
- **O que isto quer dizer:**
  - ler para o ranking pessoal cabe nos termos;
  - republicar a lista do MLH na página pública não cabe, porque essa seleção é deles;
  - os factos de cada evento podem vir da página do próprio organizador;
  - antes de publicar, perguntar ao MLH (hi@mlh.io).

## Hack Club

- **O que dizem:** a página /data apresenta a API para uso público, com uma condição: dar crédito a "Hack Club Hackathons", com link para hackathons.hackclub.com. O código do site é MIT.
- **Na página pública:** cada linha do Hack Club leva esse crédito.

## hackathonmaxxing

- **O que dizem:**
  - a página /dev apresenta uma API JSON gratuita, com duas condições: um link visível para o site e o link de cada evento para o seu `page_url`;
  - o aviso legal (22 nov 2026) não fala de acesso automático.
- **Na página pública:** "via hackathonmaxxing.com" e o `page_url` de cada evento.

## Técnico

- **O que dizem:**
  - os Termos e Condições não falam de acesso automático;
  - a página de Direitos de Autor proíbe reproduzir ou "extrair para outras utilizações" os conteúdos sem autorização.
- **O que isto quer dizer:** lê-se o RSS público. Publicam-se só os factos (nome, datas, local, link), nunca o texto.

## Zindi

- **O que dizem:**
  - não falam de robôs nem de scraping;
  - proíbem "monitorizar ou replicar" por processos manuais;
  - a secção de propriedade intelectual proíbe reproduzir o material.
- **O que isto quer dizer:** o registo bruto guarda só factos, sem descrições nem regras. Não se publica sem perguntar.

## Hackster

- **O que dizem:** não falam de acesso automático e não proíbem reproduzir factos.

## Topcoder

- **O que dizem:**
  - o site é para informação e uso pessoal;
  - proíbem copiar ou retransmitir sem autorização escrita;
  - a cláusula sobre bots trata de enviar software malicioso.
- **O que isto quer dizer:** lê-se para o ranking pessoal. Não se publica sem perguntar.

## Páginas vigiadas (fonte `watch`)

| Página | Termos | Publicar |
|---|---|---|
| CASSINI | o aviso de copyright autoriza reproduzir com a fonte (© EUSPA) | permitido |
| ActInSpace, Junction, JunctionX Lisbon | sem termos à vista; sem robots | cinzento, a favor |
| HackUPC | o aviso legal (31 out 2022) proíbe reproduzir | cinzento, contra |
| NASA Space Apps | **por ler**: o servidor envia uma cadeia que acaba na raiz antiga "AAA Certificate Services" (Comodo), através de "SSL.com TLS Issuing RSA CA R1". Essa raiz já não está nas lojas do WSL e do Windows (medido a 8 dez 2026). A correção é do lado da NASA; a verificação TLS não se desliga | não publicar |

## Luma: o endpoint de pesquisa

- **Decisão (8 dez 2026):** usa-se `api.lu.ma/discover/get-paginated-events`, porque:
  - é o pedido que a página Descobrir faz para quem não tem sessão;
  - não usa login, chave, cookies nem anti-bot;
  - o robots permite-o.
- **O que continua cinzento:** não é uma API documentada. Se o Luma pedir, sai.

## Meetup, Eventbrite e DrivenData (fora)

- **Meetup:**
  - o robots.txt proíbe exatamente o URL de pesquisa (`?keywords=`, `?location=`) e o `/gql`;
  - os termos (5.3(a)) proíbem reproduzir e publicar a plataforma.
  - Os eventos do Meetup em Lisboa chegam pelo hackathonmaxxing.
- **Eventbrite:** a secção 13.1 proíbe "scrape, crawl, or employ any automated means".
- **DrivenData:** os termos proíbem "any robot, spider or other automatic device".

## Starfield Labs (fora)

- **Lido a 8 dez 2026.** A página `/ai-hackathons` tem a lista em JSON-LD. O robots só proíbe `/api/`.
- **Os termos (secção 8)** proíbem "automated means beyond the MCP server and the access you granted to an agent". O único acesso automático permitido é pelo servidor MCP, ligado a uma conta.
- **Conclusão:** fica de fora, porque a regra 3 não deixa usar login. Os eventos que interessarem (por exemplo, o Dark Factory) entram à mão no Sheet.

## O que a página pública mostra (todas as fontes)

- Só factos: nome, datas, formato e local, prémio total, prazo e o link para a página original.
- Nada de descrições copiadas, logótipos ou imagens.
- Cada linha leva o link para a fonte.
- Se uma fonte pedir para sair, sai no run seguinte.
- As fontes que pedem atribuição (Hack Club, hackathonmaxxing) levam-na em cada linha.
