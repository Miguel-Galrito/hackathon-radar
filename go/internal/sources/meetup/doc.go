// Package meetup ficou de fora (Fase 1, lote 1b): não há adaptador.
//
// Porquê (verificado a 8/12/2026):
//   - robots.txt: proíbe "/*?keywords=*", "/*?location=*" e "/*&source=*", ou
//     seja, o URL de pesquisa medido em docs/FONTES.md
//     (/find/?keywords=hackathon&location=pt--Lisbon&source=EVENTS). Também
//     proíbe /gql*, /_next/data/* e os RSS/atom. O cliente httpx recusa-o.
//   - Termos (help.meetup.com/hc/en-us/articles/360027447252, versão EEE/Reino
//     Unido/Suíça, "Last Updated: October 1, 2026"):
//     5.3(a) proíbe, salvo permissão expressa, "use, host, store, reproduce,
//     modify, publish, publicly display [...] or distribute" a plataforma "or
//     any portion of the Platform"; 5.4(a) proíbe extrair dados "for a
//     commercial purpose not permitted by these Terms, whether through use of
//     an automated system or software" ("screen scraping", "data scraping",
//     "web scraping"). O GraphQL precisa de OAuth e das API License Terms.
//   - Veredito: Ler = cinzento, contra (a proibição expressa de scraping é só
//     para fins comerciais, mas guardar qualquer parte da plataforma não é
//     permitido); Publicar factos = proibido (5.3(a) "publish, publicly
//     display").
//   - O que o robots deixa (/find/pt--lisbon/technology/ e afins) são páginas
//     de grupos por tema, sem pesquisa de eventos.
//
// Os eventos do Meetup em Lisboa chegam pelo hackathonmaxxing, que declara o
// Meetup como fonte e dá uma API pública com licença de uso.
package meetup
