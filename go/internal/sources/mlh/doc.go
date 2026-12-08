// Package mlh é o adaptador da fonte mlh (Fase 1, lote 1a).
//
// Lê https://www.mlh.com/seasons/<N>/events (o mlh.io e o /events
// redirecionam para a temporada atual). Não há API pública: a lista vem no
// JSON do Inertia, dentro de <script data-page="app">, 24 eventos por página
// com upcoming_page=N e scrollProps.upcomingEvents.nextPage. Não traz prémio,
// inscritos nem tamanho de equipa.
//
// Termos (mlh.com/terms, 16 jun 2021): o conteúdo é para uso pessoal; não se
// pode reproduzir nem publicar, incluindo a seleção. Ler para o ranking
// pessoal cabe ("cinzento, a favor"); publicar a lista na página pública não
// ("cinzento, contra"). Por isso o URL de cada evento é o site do organizador.
// O robots.txt permite /seasons/.
package mlh
