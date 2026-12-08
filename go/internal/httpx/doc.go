// Package httpx é o cliente HTTP comum a todas as fontes:
//
//   - User-Agent genérico do projeto, com o link do repositório;
//   - robots.txt respeitado (RFC 9309), incluindo o Crawl-delay;
//   - no máximo 1 pedido por segundo por host;
//   - retry só para 429, 5xx e erros de rede: no máximo 2, com backoff e
//     Retry-After (se o Retry-After passar do limite, desiste);
//   - estatísticas (pedidos, retries, latências) para a tabela runs.
//
// Não há cookies nem login: o cliente não tem cookie jar.
package httpx
