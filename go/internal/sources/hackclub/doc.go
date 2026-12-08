// Package hackclub é o adaptador da fonte hackclub (Fase 1, lote 1a).
//
// Lê GET https://hackathons.hackclub.com/api/events/upcoming/ (JSON, sem
// paginação). A página https://hackathons.hackclub.com/data apresenta esta
// API para uso público e só pede crédito: "Hack Club Hackathons" com link para
// hackathons.hackclub.com. O código do site é MIT (github.com/hackclub/hackathons)
// e o robots.txt não existe (404, sem restrições). Os termos gerais do Hack
// Club (hackclub.com/privacy-and-terms) não falam de acesso automático.
//
// A lista é de hackathons para alunos do ensino secundário.
package hackclub
