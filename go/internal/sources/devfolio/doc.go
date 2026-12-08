// Package devfolio é o adaptador da fonte devfolio (Fase 1, lote 1a).
//
// Lê a API pública api.devfolio.co, sem login:
//   - GET /api/hackathons?filter=application_open&page=N&limit=50: hackathons
//     com inscrições abertas, paginados (count, pages);
//   - GET /api/hackathons/<slug>/prizesAggregate: a soma dos prémios por moeda,
//     por exemplo {"USD":1620}. É um pedido extra por hackathon (1 pedido/s).
//
// Termos (devfolio.co/terms-of-use, em vigor desde 29 dez 2020): não falam de
// acesso automático; ler e publicar factos são "cinzento, a favor" (ver
// docs/TERMOS.md). O robots.txt de api.devfolio.co permite tudo.
package devfolio
