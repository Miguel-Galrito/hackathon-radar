# Guia de marcação do gold (campos críticos) — v3

Regras para marcar `is_hackathon`, `eligibility` e `format` numa página de evento. Foram decididas pelo Miguel (D51–D55) e são as mesmas para um humano e para um modelo. Quem marca lê **só o nome, o texto da página e o formato que a plataforma de origem dá** (por exemplo "unstop: online"); não usa o que sabe do evento por outras vias.

**v3 (12 dez, D55):** três perguntas separadas.
- **Como se entra?** (`format.value`)
- **Onde se tem de estar, se há uma parte presencial?** (`format.location`)
- **As regras deixam alguém em Portugal participar?** (`open_to_portugal`, sem deduções a partir do formato ou do local)

O ranking junta as três.

## Regras gerais

- Cada valor preenchido leva uma **citação**: um trecho copiado **à letra** do texto (não do nome), curto, de uma só frase ou linha.
- `null` quer dizer "não se sabe". Não se adivinha.
- Na dúvida entre dois valores, escolhe o que o texto prova com menos interpretação.

## `is_hackathon`: `value` (true/false) e `kind`

1. **A palavra decide.** Se o nome do evento, ou a frase em que o texto diz o que o evento é, contém "hack" (hackathon, hacking, hack night, buildathon, datathon, makeathon, game jam), é `value=true`, `kind="hackathon"`. Vale mesmo que a 1.ª ronda ou a única entrega obrigatória seja um PPT, e vale para desafios de hacking ("AI Hacking Lisbon"). Cita a frase onde a palavra aparece.
2. **Exceções** (`value=false`, `kind="competition"`): o próprio texto nega que seja um hackathon ("Not just another hackathon: there are no teams…"), ou o evento chama-se a si próprio ideathon, quiz, CTF ou "code challenge" e não usa "hack" para se descrever.
3. **Sem a palavra**, decide o que se faz. Se os participantes constroem um protótipo e o submetem para avaliação, é `true/hackathon`. CTFs, ideathons, quizzes, concursos de programação e desafios só de design são `false/competition`. Meetups, workshops, cursos e conferências são `false` com `kind` `meetup`, `workshop`, `course` ou `conference`. "Participants hack…" numa descrição não basta: conta o nome ou a apresentação do evento.
4. Uma ronda de um hackathon maior ("State Round") é `true/hackathon`.

## `eligibility.students_ok`

- `true` em três casos:
  - o texto aceita estudantes;
  - o texto diz que é aberto a todos ("Everyone can apply", "all skill levels", "All people other than X can participate");
  - o texto pressupõe estudantes ("valid college ID card", "o maior evento universitário", "inter-college teams").
- `false`: o texto exclui estudantes ("professionals only").
- `null`: o texto não diz nada disto.

## `eligibility.open_to_portugal` e `restricted_to`: só as regras

A pergunta é só "**o que dizem as regras sobre quem pode participar?**". Não se deduz nada do formato (online) nem do local (Lisboa): isso são os outros dois campos.

- `false`: a frase sobre **quem pode participar** exclui Portugal.
  - Exemplos: "Open to students … across India" ou "Eligibility: college students across India", numa frase ou secção de elegibilidade; "exclusively for students in colleges across Uttar Pradesh"; "Indian citizens only".
  - `restricted_to` diz a quem, com as palavras do texto, até 120 caracteres.
- `true`: o texto diz que é aberto ao mundo ("global", "worldwide", "international participation is welcome", "from across the globe", "participants from any country") ou nomeia Portugal.
- `null`: em tudo o resto. Por exemplo:
  - o texto não diz quem pode participar;
  - só restringe o público ("college students", "researchers");
  - diz "national level" sem dizer quem pode entrar;
  - "from across India" aparece só numa frase de apresentação e a secção sobre quem pode participar não fala de país (**a secção de elegibilidade manda**).
- Uma exclusão ("All people other than those from NIT Trichy can participate") não é `false`.

## `format.value`: como se entra

Conta **a ronda em que te inscreves e competes primeiro**, não a final.

- `remote`: as rondas antes da final são online, **mesmo que a final seja presencial** ("Online Prelims + Offline Finale" é `remote`). Também quando é tudo online.
- `in_person`: tens de estar no local desde a primeira ronda (um hackathon de 24 h no campus, sem fase online antes).
- `hybrid`: na mesma ronda podes escolher online ou presencial ("Build online or on campus", "online for non-MUJ participants", "an online coding challenge with an offline participation mode").
- `null`: nem o texto nem a plataforma dizem como se entra. Indícios soltos ("Campus finalists…", a morada de quem organiza) não chegam.
- **Plataforma:** se o texto não diz o modo da primeira ronda e a plataforma diz "online", é `remote`. Cita então a frase que diz o que o evento é ou como é a primeira ronda. Se a plataforma diz "híbrido" ou "presencial" e o texto não confirma, fica `null`.
- Uma cerimónia de prémios offline não conta para nada.

## `format.location`: onde tens de estar

- O local **exato** de qualquer parte presencial obrigatória para quem passa, incluindo a final: cidade e país, ou o nome do sítio ("IIIT Bhubaneswar, Índia"; "Hovione Hall, Nova SBE, Carcavelos").
- Num evento `remote` com a final presencial, é o local da final. Num evento todo online, é `null`.
- Se o texto diz que há uma final presencial mas não diz onde, `location` fica `null`.

## `eligibility.min_age` e `eligibility.partners_only` (v3.1, 12 dez, D58)

Estes dois campos já estavam no esquema e no prompt (x4, regra 6), mas os juízes da D54/D55 não os marcavam: vinham do pré-preenchimento. No teste novo não há pré-preenchimento, por isso passam a fazer parte do guia, com a mesma regra que o prompt dá ao modelo.

- `min_age`: a idade mínima que **as regras** pedem, como número ("18+", "must be at least 18 years old" → 18). `null` se o texto não dá uma idade mínima. "Open to adults" sem número é `null`.
- `partners_only`: `true` só se o evento é só para empregados ou clientes de empresas parceiras ("only for employees of AWS Partners"). Em todos os outros casos é `null`, **nunca** `false`.
- A citação de `eligibility` continua a ser uma só: a frase que prova o valor mais restritivo (de preferência, a de `open_to_portugal` quando é `false`).
