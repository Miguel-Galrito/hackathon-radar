// Package luma é o adaptador do Luma (Fase 1, lote 1b), para Lisboa.
//
// Faz dois passos:
//  1. a pesquisa da página Descobrir de Lisboa, GET api.lu.ma/discover/
//     get-paginated-events (discover_place_api_id de Lisboa, query=hackathon),
//     com paginação por pagination_cursor/next_cursor;
//  2. a página pública de cada evento futuro (luma.com/<slug>), de onde se lê o
//     JSON-LD Event: descrição, organizadores e modo de participação.
//
// A pesquisa é larga (a 8/12/2026 deu 35 eventos, quase todos meetups), por isso
// o List filtra com extract.LooksLikeHackathon(nome, descrição). Os que o filtro
// deita fora ficam na tabela rejected (Rejected, T7, D63), para medir a revocação.
//
// Termos (luma.com/terms, sem data, lidos a 8/12/2026; ver docs/TERMOS.md): "you
// must not access the Service by any means other than our publicly supported
// interfaces"; o conteúdo do site não pode ser reproduzido nem republicado sem
// autorização, salvo em usos de boa-fé através dessas interfaces. robots.txt:
// o luma.com não tem regras para "*" e o api.lu.ma só proíbe /insights/.
//
// Porque é que o endpoint de pesquisa cabe nos termos (decisão, 8/12/2026):
//   - é o pedido que a própria página Descobrir do luma.com faz para quem não
//     tem sessão: sem login, sem chave, sem cookies e sem nenhum anti-bot;
//   - o robots.txt do api.lu.ma permite-o;
//   - é a leitura já registada em docs/TERMOS.md: "o que o próprio site expõe
//     sem login; nada de API privada nem de chaves de outras pessoas".
//
// É cinzento: não está documentado e pode mudar sem aviso. A alternativa
// "só HTML" (luma.com/lisbon) foi medida e não serve: mostra 20 eventos em
// destaque, sem pesquisa, e nenhum era um hackathon. Na página pública vão só
// factos com o link do evento.
package luma
