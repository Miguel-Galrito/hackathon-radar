# Termos das fontes

Lidos a **8 dez 2026**. Esta é uma leitura de engenharia para decidir o que o radar faz. Não é aconselhamento jurídico.

Os termos mudam. Volta a lê-los antes da primeira publicação e sempre que entrar uma fonte nova.

**Regra do projeto (CLAUDE.md, regra 8):** nada vai para a página pública de uma fonte com "Publicar = proibido" ou com termos por ler. O `robots.txt` não substitui os termos. Permitir um caminho no robots não dá licença contratual para o recolher.

## Resumo

| Fonte | Termos (versão) | robots.txt | Ler (ingest) | Publicar factos | Estado |
|---|---|---|---|---|---|
| Devpost | [termos](https://info.devpost.com/terms), 5 dez 2025 | permite `*` | **proibido** sem autorização escrita | **proibido** | fora, à espera de decisão |
| Devfolio | [termos](https://devfolio.co/terms-of-use), 29 dez 2020 | permite tudo | cinzento, a favor | cinzento, a favor | adaptador feito; **desligado desde 20 dez: 403 da Cloudflare (D78)** |
| Unstop | [termos](https://unstop.com/legal/terms-of-use), sem data | `Allow: /api/public/*` | cinzento, a favor | cinzento, a favor | adaptador feito; **desligado desde 20 dez: 403 da Cloudflare (D78)** |
| Luma | [termos](https://luma.com/terms), sem data | permite; `api.lu.ma` só bloqueia `/insights/` | cinzento, a favor | cinzento, a favor | adaptador feito (ver a decisão abaixo) |
| MLH | [termos](https://www.mlh.com/terms), 16 jun 2021 | `Allow: /` | cinzento, a favor (uso pessoal) | cinzento, contra | adaptador feito; não publicar sem perguntar |
| Hack Club | [/data](https://hackathons.hackclub.com/data), sem data; repo MIT | sem robots (404) | permitido | permitido, **com crédito** | adaptador feito |
| hackathonmaxxing | [/dev](https://www.hackathonmaxxing.com/dev) e /legal, 22 nov 2026 | só bloqueia `/admin`, `/api/admin`, `/auth/` | permitido (API oficial) | permitido, **com atribuição** | adaptador feito |
| Técnico | Termos e Condições, 25 nov 2026; Direitos de Autor, 21 jun 2016 | só bloqueia `/wp-admin/`, `/login`… | cinzento, a favor (RSS público) | cinzento, a favor (só factos) | adaptador feito |
| Zindi | [termos](https://zindi.world/terms), sem data | `api.zindi.world` sem regras | cinzento, contra; **lido também para o histórico do modelo, por decisão do Miguel (13 dez, D71)** | cinzento, contra | adaptador feito (só factos no bruto); histórico só para o modelo (D71); não publicar sem perguntar |
| Hackster | [termos](https://www.hackster.io/terms), 11 ago 2023 | permite `/contests` | cinzento, a favor | cinzento, a favor | adaptador feito; **desligado desde 20 dez: 403 da Cloudflare (D78)** |
| Topcoder | [termos](https://www.topcoder.com/policy/terms-and-conditions/), 11 mai 2022 | `api.topcoder.com` sem robots (404) | cinzento, a favor (uso pessoal) | cinzento, contra | adaptador feito (0 ativos sem login) |
| Páginas vigiadas | ver "watch" abaixo | — | cinzento, a favor | depende da página | 5 de 6 a responder |
| Luma (pesquisa global) | os mesmos termos do Luma | `api.lu.ma` só proíbe `/insights/` | cinzento, a favor | cinzento, a favor | adaptador estendido a 12 dez (6 pesquisas globais) |
| dev.events | sem página de termos (`/terms` redireciona); FAQ em `/about`, lido a 12 dez | permite `*`; proíbe só os bots da Meta | cinzento, a favor | cinzento, a favor, **com crédito** | adaptador feito; **na página pública** desde 12 dez (D59) |
| HackQuest | [termos](https://www.hackquest.io/terms-of-service), 13 jul 2026 | proíbe `/api/`, `/auth/`; permite `/hackathons` (relido a 13 dez) | cinzento, a favor (uso pessoal) | cinzento, contra | adaptador feito (D62): lista + página de cada ativo, nunca o `/api/`; só no ranking e na Sheet pessoal |
| Kaggle | [termos](https://www.kaggle.com/terms) e [AUP](https://www.kaggle.com/aup), 22 jun 2025 | sem robots (404) | cinzento, a favor (API oficial, chave pessoal, uso pessoal) | **proibido** | adaptador com a API oficial (D59); só no ranking e na Sheet pessoal |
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
- **Histórico para o modelo (D71, 13 dez 2026):** o Miguel decidiu "Usa, por minha conta". O Zindi entra na tabela `past_events` **só para treinar o modelo de concorrência**.
  - O que se lê: a API pública (a lista e o detalhe das competições fechadas e públicas), a 1 pedido/s, com o User-Agent do projeto, sem login nem cookies.
  - O que se guarda: só factos (datas, inscritos, pessoas no leaderboard, prémio). Ficam de fora as regras, as descrições e o leaderboard. O modelo exportado só tem agregados.
  - **Publicar continua como estava:** nada do Zindi vai para a página pública.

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

## dev.events (lido a 12 dez 2026)

- **Não há termos:** `/terms` e `/privacy` redirecionam para a página inicial (302). O único texto é o FAQ em `/about` (DevEvents LLC, Delaware).
- **O que o FAQ diz:**
  - os eventos vêm dos organizadores, da comunidade e de voluntários, e também de fontes vigiadas automaticamente: "a good mix of automation (20%) and manual work (80%)";
  - convida a seguir o feed: "subscribe to the RSS feed, which includes 100 recently added events".
- **robots.txt:** `Allow: /` para todos; só proíbe `meta-externalagent` e `meta-webindexer`.
- **O feed RSS** diz "All rights reserved 2020-2026, dev.events". Isso cobre o texto e as imagens; o radar só guarda e mostra factos (nome, datas, local, link).
- **Atenção:** o dev.events também importa meetups do Meetup.com, cujos termos proíbem publicar. O adaptador só lê `/hackathons`, por isso não traz meetups.
- **Conclusão:** ler = cinzento, a favor; publicar factos = cinzento, a favor, com o crédito "via dev.events" e link para `https://dev.events/`, porque é um agregador e a curadoria é deles. Entrou no `PUBLISHABLE` a 12 dez (D59).

## HackQuest (lido a 12 dez 2026; robots relido a 13 dez)

- **Termos de 13 jul 2026** (D'INTELLIGENCE LAB PTE. LTD., Singapura). Aplicam-se a quem acede ao site, mesmo sem conta.
- **Licença de uso:** "solely for personal, educational, and non-commercial developmental purposes".
- **Scraping:** proíbe "automated scraping, data mining, or sybil account creation to artificially inflate participation metrics or manipulate campaign outcomes". A frase liga o scraping a um fim (inflacionar métricas); ler 1 página por segundo para um radar pessoal não é esse fim, mas a palavra está lá.
- **robots.txt:** proíbe `/api/`, `/auth/`, `/welcome/`, `/complete-profile/` e `/survey/`; o sitemap é público (`https://hackquest.io/sitemap.xml`).
- **robots.txt relido a 13 dez 2026** (em `www.hackquest.io`, para onde o `hackquest.io` faz 301): as mesmas 5 proibições e mais um `Disallow: hackquest/*` sem `/` à frente, que não apanha nenhum caminho. `/hackathons` e `/hackathons/<alias>` continuam permitidos. O adaptador (D62) só pede essas páginas, a 1 pedido/s.
- **Conclusão:** ler = cinzento, a favor, só para uso pessoal (ranking e Sheet do Miguel), pelas páginas `/hackathons` e `/hackathons/<alias>`, nunca pelo `/api/`. Publicar = cinzento, contra: a licença é só para uso pessoal, por isso fica fora do `PUBLISHABLE`. Ligado a 13 dez (D62): ~4 pedidos por dia, só factos no bruto (sem descrições, membros nem contactos).

## Kaggle (lido a 12 dez 2026)

- **Termos e AUP de 22 jun 2025.** As páginas só têm texto com JavaScript; foram lidas no browser da app, sem automação.
- **Uso:** "You will only use the Services for your own internal, personal, non-commercial use".
- **Proibido:** fazer "crawls, scrapes or spiders" de qualquer página ou dado, e "Copies or stores any significant portion of the Content". A AUP proíbe também "excessive crawling".
- **Publicar:** os termos proíbem publicar ou mostrar conteúdo que não é teu sem o consentimento do dono.
- **A API oficial:** o cliente `kaggle` (Apache 2.0) existe para listar competições com a chave pessoal de cada utilizador. Sem chave, `/api/v1/competitions/list` dá 401 (medido a 12 dez); com a chave do Miguel, dá 200 (13 dez). O `robots.txt` de www.kaggle.com dá 404, ou seja, sem restrições (13 dez).
- **Conclusão:** ler = cinzento, a favor, só pela API oficial, com a chave do Miguel e para uso pessoal (o ranking e a Sheet dele); são ~30 competições abertas, longe de uma "significant portion" (22 abertas a 13 dez, 11 depois de tirar as "Getting Started"; só factos no Body, sem descrições; D60). Publicar = **proibido**: o Kaggle nunca entra no `PUBLISHABLE`.

## O que a página pública mostra (todas as fontes)

- Só factos: nome, datas, formato e local, prémio total, prazo e o link para a página original.
- Nada de descrições copiadas, logótipos ou imagens.
- Cada linha leva o link para a fonte.
- Se uma fonte pedir para sair, sai no run seguinte.
- As fontes que pedem atribuição (Hack Club, hackathonmaxxing) e o agregador dev.events levam-na em cada linha.
