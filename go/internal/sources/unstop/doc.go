// Package unstop é o adaptador da fonte unstop (Fase 1, lote 1a).
//
// Lê GET /api/public/opportunity/search-result?opportunity=hackathons&oppstatus=open,
// com paginação ao estilo Laravel (current_page, last_page, total). O robots.txt
// só permite a API em /api/public/*; o resto de /api/ está proibido.
//
// A pesquisa traz ruído (exames, concursos de robótica, quizzes). Os campos de
// tipo da API não ajudam (todos vêm com type "hackathons" e subtype
// "online_coding_challenge"), por isso o List filtra com
// extract.LooksLikeHackathon sobre o título e o texto da descrição, e regista
// no log quantos ficaram de fora. Esses ficam na tabela rejected (Rejected, T7,
// D63), para medir a revocação do filtro.
//
// Termos (unstop.com/legal/terms-of-use, sem data): não falam de acesso
// automático; ler e publicar factos são "cinzento, a favor" (ver docs/TERMOS.md).
package unstop
