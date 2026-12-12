# Guia de marcação do gold (campos críticos)

Regras para marcar `is_hackathon`, `eligibility` e `format` numa página de evento. Foram decididas pelo Miguel (D51, D52) e são as mesmas para um humano e para um modelo. Quem marca lê **só o nome e o texto da página**: não usa o que sabe do evento por outras vias.

## Regras gerais

- Cada valor preenchido leva uma **citação**: um trecho copiado **à letra** do texto (não do nome), curto, de uma só frase ou linha. Sem citação, o valor é `null`.
- `null` quer dizer "o texto não diz". Não se adivinha.
- Na dúvida entre dois valores, escolhe o que o texto prova com menos interpretação.

## `is_hackathon`: `value` (true/false) e `kind`

1. **A palavra decide.** Se a página se apresenta como hackathon (ou buildathon, datathon, makeathon, game jam, "hack"), é `value=true`, `kind="hackathon"`. Cita a frase onde a palavra aparece.
2. **Exceções** (passa a `value=false`, `kind="competition"`):
   - o próprio texto nega que seja um hackathon ("Not just another hackathon: there are no teams…");
   - a única entrega é uma ideia, um PPT ou um pitch (ideathon), ou são desafios de código, quizzes ou CTFs, mesmo que o nome diga "hackathon".
3. **Sem a palavra**, decide o que se faz: se os participantes constroem um protótipo e o submetem para avaliação, é `true/hackathon`. CTFs, ideathons, quizzes, concursos de programação e desafios só de design são `false/competition`. Meetups, workshops, cursos e conferências são `false` com `kind` `meetup`, `workshop`, `course` ou `conference`.
4. Uma ronda de um hackathon maior ("State Round") é `true/hackathon`.

## `eligibility.students_ok`

- `true`: o texto aceita estudantes, ou diz que é aberto a todos ("Everyone can apply", "Open to all").
- `false`: o texto exclui estudantes ("professionals only").
- `null`: o texto não diz quem pode participar.

## `eligibility.open_to_portugal` e `restricted_to`

A pergunta é só "**as regras deixam alguém em Portugal participar?**". A distância não conta: um evento presencial longe é tratado pelo ranking, não por este campo.

- `false`: o texto restringe a um país, estado, cidade ou instituição que exclui Portugal. **"Open to students … across India" é restrição** (define quem pode entrar), tal como "exclusively for students in colleges across Uttar Pradesh", "Indian citizens only" e "National-level hackathon for Indian colleges". `restricted_to` diz a quem, com as palavras do texto.
- `true`:
  - o texto diz aberto ao mundo ("global", "worldwide", "international participation is welcome") ou nomeia Portugal; **ou**
  - o evento é **online** (ou híbrido em que se pode participar online até ao fim) e o texto **não tem nenhuma restrição geográfica**. Uma restrição de público ("só estudantes universitários", "investigadores") não é geográfica.
- `null`: evento presencial (ou com final presencial obrigatória) sem restrição escrita; ou o texto não diz o formato nem quem pode participar.
- Uma exclusão ("All people other than those from NIT Trichy can participate") abre o evento a todos os outros: não é `false`.

## `format`: `value` e `location`

- `in_person`: todo o evento é presencial, **ou a final presencial é obrigatória** para quem passa ("Online Prelims + Offline Finale", "Shortlisted teams will be invited to the campus"). Também quando o texto só dá um local ("Venue: KPRIET, Coimbatore").
- `hybrid`: dá para participar **até ao fim** online, mesmo que haja uma parte presencial ("online for non-MUJ participants", "Hybrid Finale", "the final round will be conducted in a hybrid format").
- `remote`: tudo online ("Mode: Online", "online hackathon", "virtual").
- `null`: o texto não diz.
- `location`: a cidade e o país (ou o local) quando é `in_person` ou `hybrid`.
