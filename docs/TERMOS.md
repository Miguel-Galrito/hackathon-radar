# Termos das fontes

Lidos a **8 dez 2026**. Esta é uma leitura de engenharia para decidir o que o radar faz. Não é aconselhamento jurídico.

Os termos mudam. Volta a lê-los antes da primeira publicação e sempre que entrar uma fonte nova.

**Regra do projeto (CLAUDE.md, regra 8):** nada vai para a página pública de uma fonte com "Publicar = proibido" ou com termos por ler. O `robots.txt` não substitui os termos. Permitir um caminho no robots não dá licença contratual para o recolher.

## Resumo

| Fonte | Termos (versão) | robots.txt | Ler (ingest) | Publicar factos | Estado |
|---|---|---|---|---|---|
| Devpost | [info.devpost.com/terms](https://info.devpost.com/terms), atualizados a 5 dez 2025 | permite `*` | **proibido** sem autorização escrita | **proibido** sem autorização | bloqueado, à espera de decisão |
| Devfolio | [devfolio.co/terms-of-use](https://devfolio.co/terms-of-use), em vigor desde 29 dez 2020 | permite tudo (site e API) | cinzento, a favor | cinzento, a favor | pode entrar na Fase 1 |
| Unstop | [unstop.com/legal/terms-of-use](https://unstop.com/legal/terms-of-use), sem data | `Allow: /api/public/*`, `Disallow: /api/*`, `Allow: /hackathons/` | cinzento, a favor (só `/api/public/`) | cinzento, a favor | pode entrar na Fase 1 |
| Luma | [luma.com/terms](https://luma.com/terms), sem data | permite; `api.lu.ma` só bloqueia `/insights/` | cinzento (só por interfaces públicas) | cinzento, a favor | pode entrar, com cuidado |
| MLH | [mlh.com/terms](https://www.mlh.com/terms), 16 jun 2021 | permite `/seasons/` | cinzento, a favor (uso pessoal) | cinzento, contra | ler sim; publicar só depois de perguntar |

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

## O que a página pública mostra (todas as fontes)

- Só factos: nome, datas, formato e local, prémio total, prazo e o link para a página original.
- Nada de descrições copiadas, logótipos ou imagens.
- Cada linha leva o link para a fonte.
- Se uma fonte pedir para sair, sai no run seguinte.
