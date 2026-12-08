// Package hackster é o adaptador da fonte hackster (Fase 1, lote 1c):
// concursos de hardware e IoT do Hackster.io (Avnet).
//
// Lê o JSON que a própria página /contests traz no HTML (script
// data-hypernova-key="ContestsPage") e, para o prémio total e os inscritos, a
// página de cada concurso. O feed /contests.atom não tem prazos nem prémios.
//
// Kind = hackathon: são concursos online em que se constrói e submete um
// projeto, julgado por um júri segundo critérios. Não há métrica nem
// leaderboard, por isso não são ml_competition.
//
// Termos (https://www.hackster.io/terms, "Changes on August 11, 2023", lidos a
// 8/12/2026): não falam de robots, scraping nem acesso automático; reservam a
// propriedade intelectual e as marcas, sem proibir a reprodução de factos.
// Veredito: Ler = cinzento, a favor; Publicar factos = cinzento, a favor.
// robots.txt: o grupo * não proíbe /contests.
package hackster
