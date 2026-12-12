// Package devevents lê os hackathons do dev.events (https://dev.events/hackathons).
//
// Como (medido a 12/12/2026, docs/FONTES.md): cada página de /hackathons traz um
// nó JSON-LD por cartão (@type EducationEvent), com o nome, o modo (online ou
// presencial), a descrição curta ("Tech hackathon Online"), as datas (só o dia),
// o URL do evento no dev.events, o local e o organizador. A página 1 tinha 31
// nós, a 2 tinha 17 e a 3 só o anúncio que se repete em todas. Não há API.
//
// robots.txt: permite "*" e só proíbe os bots da Meta. Termos: o site não tem
// página de termos, só um FAQ (/about); publicar fica "por ler" em
// docs/TERMOS.md até haver uma resposta clara.
//
// É um agregador: os mesmos eventos podem vir do Luma, do Devfolio ou do Unstop,
// e a deduplicação do Python (dedup.py) trata disso.
package devevents
