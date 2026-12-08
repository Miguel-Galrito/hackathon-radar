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
