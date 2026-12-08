// Package watch é o adaptador da fonte watch (Fase 1, lote 1c): uma lista fixa
// de páginas anuais de alto valor, vigiadas pelo hash de um bloco de texto.
//
// Cada página dá um item com Kind=watch, SourceID = uma chave fixa da página e
// Body = {"url": …, "text": bloco}. O bloco é estável (sem "há 3 dias",
// contagens decrescentes, tokens nem emails): o content_hash só muda quando a
// página muda a sério, e é isso que avisa que abriu uma edição nova.
//
// Termos e robots (lidos a 8/12/2026, olhar rápido):
//   - NASA Space Apps: por ler. O TLS falha (a cadeia acaba na raiz "AAA
//     Certificate Services", que o WSL e o Windows não têm), por isso nem o
//     robots.txt se lê; o httpx trata isso como "tudo proibido". Fica na
//     lista: deve funcionar onde a raiz existir. Nunca se desliga o TLS.
//   - CASSINI: o "Copyright notice" autoriza a reprodução com a fonte
//     (© EUSPA); robots.txt permite /hackathons/. Ler e Publicar = permitido.
//   - ActInSpace: sem termos no HTML; robots.txt dá 404. Cinzento, a favor.
//   - Junction (API /api/events): sem termos encontrados (SPA); o robots.txt
//     devolve a SPA, sem regras. Cinzento, a favor.
//   - JunctionX Lisbon: só política de privacidade; robots.txt dá 404.
//     Cinzento, a favor.
//   - HackUPC: "Legal notice" (Last Reviewed: October 31, 2022), secção 2,
//     proíbe reproduzir o conteúdo sem autorização; não fala de acesso
//     automático; robots.txt dá 404. Ler = cinzento, a favor; Publicar =
//     cinzento, contra (só o link e o título).
package watch
