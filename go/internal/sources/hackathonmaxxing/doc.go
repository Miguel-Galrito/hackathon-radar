// Package hackathonmaxxing é o adaptador do hackathonmaxxing.com (Fase 1, lote 1b),
// um diretório de hackathons e eventos presenciais por cidade que junta o Luma,
// o Meetup, o ETHGlobal e outros.
//
// Lê a API pública que o próprio site documenta em /dev e /llms.txt
// (GET /{cidade}.json, sem chave nem login), com paginação por limit/offset e
// links.next.
//
// Termos (lidos a 8/12/2026):
//   - a página /dev diz "Free to use. Show a visible link to hackathonmaxxing.com
//     and link each event to its page_url" e pede o crédito "via hackathonmaxxing.com";
//   - o aviso legal (/legal, atualizado a 22/11/2026) não fala de acesso automático;
//   - o robots.txt só proíbe /admin, /api/admin e /auth/ (o /lisbon.json está livre).
//
// Na página pública: link visível para o hackathonmaxxing.com, cada evento ligado
// ao page_url e o crédito "via hackathonmaxxing.com".
package hackathonmaxxing
