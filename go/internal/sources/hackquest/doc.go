// Package hackquest é o adaptador da fonte hackquest: os hackathons (sobretudo
// Web3) do HackQuest que ainda aceitam inscrições.
//
// Como (medido a 13/12/2026, docs/DECISOES.md D62): o site é Next.js e cada página
// traz os dados no RSC (os scripts self.__next_f.push). A página /hackathons tem a
// lista "All Hackathon" (os ativos: 2 a 13/12, com total, page e limit; ?page=N
// pagina) e a lista "Past Hackathon" (113). A página /hackathons/<alias> traz o
// hackathon inteiro num estado do react-query (findUniqueHackathon), com o local
// (info.address) que a lista não tem. O adaptador lê a lista, fica com os ativos
// cujas inscrições ainda não fecharam e pede a página de cada um: 1 + N pedidos.
//
// Não se usa o sitemap.xml: tem 16,5 MB (passa o limite de 10 MiB do httpx), os
// 115 /hackathons/<alias> começam depois dos 10,8 MB, e o lastmod de 114 deles é
// o próprio dia, por isso não serve para saltar os que acabaram.
//
// robots.txt (lido a 13/12/2026): proíbe /api/, /auth/, /welcome/,
// /complete-profile/ e /survey/; /hackathons é permitido. O /api/ nunca se usa.
//
// Termos (https://www.hackquest.io/terms-of-service, 13/07/2026, lidos a
// 12/12/2026): licença só para uso pessoal, educativo e não comercial; proíbem o
// scraping "to artificially inflate participation metrics". Veredito (D59): Ler =
// cinzento, a favor (uso pessoal, 1 pedido/s, só páginas públicas); Publicar =
// cinzento, contra. Por isso o Body só tem factos (sem descrições, regras,
// júris nem membros) e a fonte nunca entra na página pública
// (py/radar/publish/site.py).
package hackquest
