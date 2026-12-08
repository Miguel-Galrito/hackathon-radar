// Package topcoder é o adaptador da fonte topcoder (Fase 1, lote 1c): os
// desafios ativos do Topcoder, pela API pública v6 (a v5 dá 404).
//
// A 8/12/2026 havia 0 desafios ACTIVE visíveis sem login, por isso a fonte
// implementa sources.EmptyOK. A API tem muito lixo (rascunhos, testes,
// prémios de $1), que o List filtra.
//
// Kind: Data Science / Marathon Match → ml_competition (pontuação automática
// num leaderboard); os outros (Development, Design, QA) → hackathon (constrói-se
// uma entrega que é avaliada por revisores).
//
// Termos (https://www.topcoder.com/policy/terms-and-conditions/, "Updated: May
// 11th 2022", lidos a 8/12/2026): não proíbem o acesso automático (a
// cláusula de bots/spiders é sobre enviar software malicioso); o site é "for
// your information and personal use only" e "any other copying, distribution,
// retransmission […] without our express prior written permission is strictly
// prohibited". Veredito: Ler = cinzento, a favor (uso pessoal); Publicar
// factos = cinzento, contra. robots.txt: api.topcoder.com dá 404 (sem
// restrições); www.topcoder.com permite tudo.
package topcoder
