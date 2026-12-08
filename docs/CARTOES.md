# Cartões de estudo

Perguntas para defender cada escolha numa entrevista. Estão em PT, com os termos técnicos em inglês. ⭐ marca as mais prováveis.

## Fase 0

**⭐ Porque é que cada migração corre numa transação?**
Se o SQL falhar a meio, o rollback desfaz tudo e a versão não fica registada em `schema_migrations`. A base nunca fica a meio caminho. O teste `TestMigrateFSRollsBackBrokenMigration` prova isso.

**⭐ O que quer dizer que o `migrate` é idempotente?**
Correr duas vezes dá o mesmo estado que correr uma vez. O segundo `radar migrate` aplica 0 migrações. Isto deixa o CI e os crons correrem o comando sem pensar.

**Porque é que se usa SQLite sem cgo?**
O `modernc.org/sqlite` é SQLite traduzido para Go. Não precisa de compilador C, compila para qualquer sistema e o CI fica simples. Em troca, é um pouco mais lento.

**Porque é que não se usa WAL?**
O WAL usa memória partilhada (`-shm`), que não funciona bem num disco do Windows montado no WSL. Com um só escritor, o journal normal chega.

**⭐ Como se evita publicar um segredo num repo público?**
Há três camadas:
1. o `.gitignore` para os ficheiros privados;
2. o hook de pre-commit, que bloqueia esses caminhos e corre o `gitleaks` sobre o que está staged;
3. o `gitleaks` no CI sobre o histórico todo, mais o push protection do GitHub.

**Porque é que se lêem os termos se o `robots.txt` já permite?**
O `robots.txt` é uma convenção técnica e os termos são um contrato. Uma fonte pode permitir no robots e proibir nos termos, como o Devpost faz (ver `TERMOS.md`).

## Fase 1

**⭐ Como é que o ingest é idempotente?**
Cada item tem uma chave `(source, source_id)` e dois hashes: o do registo bruto e o dos campos normalizados. Se nenhum mudar, só se atualiza o `last_seen_at`. Um 2.º run seguido dá `new=0` e `changed=0`, e o teste `TestRun` prova isso.

**⭐ Porque é que há dois hashes e não um?**
O hash do bruto diz se a fonte mudou, e é isso que decide se se grava um snapshot e se se chama a LLM. O hash da normalização diz se o nosso código mudou. Se só o código mudar, corrige-se a linha sem pagar uma chamada à LLM.

**⭐ Porque é que um robots.txt com 503 proíbe tudo?**
A RFC 9309 manda assumir "tudo proibido" se o servidor não está disponível. Não se sabe o que ele proibiria, por isso não se arrisca. Com 404 é o contrário: não há robots, logo não há regras.

**Como se respeita "1 pedido por segundo por host" com várias goroutines?**
Cada pedido reserva o próximo instante livre do host, debaixo de um mutex, e dorme até lá. Dois pedidos ao mesmo tempo ficam com instantes diferentes, a 1 s um do outro.

**Porque é que o `Retry-After` tem um limite?**
Um servidor pode pedir para esperar uma hora. Acima de 60 s, o run desiste e marca erro, em vez de ficar preso.

**⭐ Para que serve o mínimo absoluto na guarda do triplo?**
Numa fonte com 2 eventos, chegar a 7 é normal, mas passa do triplo. A guarda só dispara com mais de 3× **e** mais de 20 itens a mais, e assim só apanha explosões a sério (por exemplo, um filtro partido que devolve o catálogo inteiro).

**Como se calcula o p95?**
Pelo método nearest-rank: ordenam-se as latências e escolhe-se a de posição ⌈0,95 × n⌉. Com 10 pedidos, é o 10.º, ou seja, o mais lento.

**Porque é que o run inteiro é uma transação?**
Para nunca ficar meio run escrito. Se a base de dados falhar no item 50 de 100, não fica nada. O registo do run grava-se fora da transação, para ficar sempre a falha.

**⭐ Porque é que os inscritos não entram no hash?**
Os inscritos mudam várias vezes por dia. Se entrassem no hash, quase todos os itens dariam `changed` todos os dias e não se distinguia uma mudança real (por exemplo, um prazo novo) de um contador a subir. Por isso vão num campo à parte (`Raw.Volatile`) e atualizam-se em todos os runs sem contar como mudança.

**Porque é que o robots.txt não chega para decidir se se lê uma fonte?**
O robots é um pedido técnico aos crawlers, não um contrato. O Devpost permite tudo no robots, mas os termos proíbem a recolha automática. Por isso ficou de fora, tal como o Eventbrite e a DrivenData. O contrário também acontece: os termos do Meetup não proíbem ler, mas o robots proíbe o URL de pesquisa.

**⭐ Se 1 de 6 páginas falha, o run falha?**
Não. Gravam-se as 5 que vieram, mas o run conta 1 erro e guarda o motivo. Deitar fora as 5 seria pior, e esconder a falha (como acontecia antes da D21) faz um painel dizer "0 erros" quando há um problema.
