# Guia de marcação do gold (campos críticos) — v2

Regras para marcar `is_hackathon`, `eligibility` e `format` numa página de evento. Foram decididas pelo Miguel (D51, D52) e são as mesmas para um humano e para um modelo. Quem marca lê **só o nome, o texto da página e o formato que a plataforma de origem dá** (por exemplo "Unstop: online"); não usa o que sabe do evento por outras vias.

v2 (12 dez, D53): "hack" no nome conta; a palavra hackathon ganha a uma entrega só de PPT; "national" sozinho não restringe; um presencial em Portugal é aberto a Portugal; uma cerimónia offline não muda o formato; o formato da plataforma conta quando o texto não o diz.

## Regras gerais

- Cada valor preenchido leva uma **citação**: um trecho copiado **à letra** do texto (não do nome), curto, de uma só frase ou linha. Sem citação, o valor é `null`.
- `null` quer dizer "o texto não diz". Não se adivinha.
- Na dúvida entre dois valores, escolhe o que o texto prova com menos interpretação.

## `is_hackathon`: `value` (true/false) e `kind`

1. **A palavra decide.** Se o nome do evento, ou a frase em que o texto diz o que o evento é, contém "hack" (hackathon, hacking, hack night, buildathon, datathon, makeathon, game jam), é `value=true`, `kind="hackathon"`. Vale mesmo que a 1.ª ronda ou a única entrega obrigatória seja um PPT, e vale para desafios de hacking ("AI Hacking Lisbon"). Cita a frase onde a palavra aparece.
2. **Exceções** (passa a `value=false`, `kind="competition"`): o próprio texto nega que seja um hackathon ("Not just another hackathon: there are no teams…"), ou o evento chama-se a si próprio ideathon, quiz, CTF ou "code challenge" e não usa "hack" para se descrever.
3. **Sem a palavra**, decide o que se faz: se os participantes constroem um protótipo e o submetem para avaliação, é `true/hackathon`. CTFs, ideathons, quizzes, concursos de programação e desafios só de design são `false/competition`. Meetups, workshops, cursos e conferências são `false` com `kind` `meetup`, `workshop`, `course` ou `conference`. "Participants hack…" numa descrição não basta: conta o nome ou a apresentação do evento.
4. Uma ronda de um hackathon maior ("State Round") é `true/hackathon`.

## `eligibility.students_ok`

- `true`: o texto aceita estudantes, ou diz que é aberto a todos ("Everyone can apply", "Open to all").
- `false`: o texto exclui estudantes ("professionals only").
- `null`: o texto não diz quem pode participar.

## `eligibility.open_to_portugal` e `restricted_to`

A pergunta é só "**as regras deixam alguém em Portugal participar?**". A distância não conta: um evento presencial longe é tratado pelo ranking, não por este campo.

- `false`: o texto diz **quem pode participar** e isso exclui Portugal. **"Open to students … across India" é restrição** (define quem pode entrar), tal como "exclusively for students in colleges across Uttar Pradesh" e "Indian citizens only". `restricted_to` diz a quem, com as palavras do texto.
- **"National level" sozinho não é restrição**: descreve o alcance do evento, não quem pode entrar. Só conta se vier com quem pode participar ("national-level hackathon for students of Indian colleges").
- `true`:
  - o texto diz aberto ao mundo ("global", "worldwide", "international participation is welcome") ou nomeia Portugal; **ou**
  - o evento é **online** (ou híbrido em que se pode participar online até ao fim) e o texto **não tem nenhuma restrição geográfica**. Uma restrição de público ("só estudantes universitários", "investigadores") não é geográfica. Se o texto não diz o formato, vale o da plataforma ("Unstop: online"); a citação é então a frase sobre quem pode participar ou, se não houver, a que diz o que o evento é; **ou**
  - o evento é **presencial em Portugal** (Lisboa, Carcavelos…) e o texto não restringe.
- `null`: evento presencial (ou com final presencial obrigatória) **fora de Portugal** sem restrição escrita; ou nem o texto nem a plataforma dizem o formato, e o texto não diz quem pode participar.
- Uma exclusão ("All people other than those from NIT Trichy can participate") abre o evento a todos os outros: não é `false`.

## `format`: `value` e `location`

- `in_person`: todo o evento é presencial, **ou a final presencial é obrigatória** para quem passa ("Online Prelims + Offline Finale", "Shortlisted teams will be invited to the campus"). Também quando o texto só dá um local ("Venue: KPRIET, Coimbatore"). Uma parte offline que é **só uma cerimónia de prémios** não conta: o formato é o da competição.
- `hybrid`: dá para participar **até ao fim** online, mesmo que haja uma parte presencial ("online for non-MUJ participants", "Hybrid Finale", "the final round will be conducted in a hybrid format").
- `remote`: tudo online ("Mode: Online", "online hackathon", "virtual").
- `null`: o texto não diz. (O formato da plataforma serve para `open_to_portugal`, mas `format` só se marca com uma citação do texto.)
- `location`: a cidade e o país (ou o local) quando é `in_person` ou `hybrid`.
