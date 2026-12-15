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

## Fase 2

**⭐ Como é que garantes que o Python não escreve nas tabelas do Go?**
Não fica só na disciplina. A ligação do Python tem um *authorizer* do SQLite: uma função chamada antes de cada operação, que recusa `INSERT`/`UPDATE`/`DELETE` fora de `extractions`, `predictions` e `decisions`, e qualquer DDL. Um teste tenta escrever em `hackathons` e espera "not authorized". É defesa em profundidade: o contrato está no esquema e é verificado em runtime.

**⭐ Porque é que o ranking é prémio ÷ inscritos ÷ horas?**
Se todos os inscritos tiverem a mesma chance, o valor esperado por pessoa é o prémio total ÷ inscritos (os prémios de equipa dividem-se pelos membros). Dividir pelas horas dá euros por hora, que é o que se quer maximizar. É uma baseline honesta: a Fase 4 troca "chances iguais" por uma previsão das submissões e tem de a bater.

**Porque é que há um mínimo de 30 inscritos?**
Os inscritos crescem até ao prazo. Um evento com 2 inscritos hoje não vai ter 2 no fim, e sem mínimo ficaria em 1.º lugar por um artefacto da data em que se olhou.

**⭐ Porque é que o câmbio está num ficheiro e não vem da rede em cada run?**
Para o ranking ser reprodutível e não depender de um serviço externo. Se o câmbio viesse da rede, o mesmo item podia mudar de posição sem nada ter mudado na fonte. Cada previsão guarda a data da taxa (`fx_date`).

**⭐ Porque é que o código nunca escreve nas colunas U e V?**
São do Miguel. Escrever lá, mesmo os valores lidos um segundo antes, abria uma corrida: se ele editasse entre a leitura e a escrita, perdia a edição. O código só escreve A–T, e o `sortRange` move linhas inteiras, por isso U e V continuam alinhadas com o evento certo. Um teste verifica que nenhum intervalo escrito começa em U ou V.

**Porque é que a fórmula do prémio por inscrito é `INDEX(F:F,ROW())` e não `=F5/I5`?**
O sort move as linhas. Uma fórmula com o número da linha escrito podia ficar a apontar para a linha de outro evento. `ROW()` é sempre a linha onde a fórmula está.

**⭐ O que é formula injection e onde é que aparece aqui?**
Um nome de evento que comece por `=` (ou `+`, `-`, `@`) seria lido pela Sheet como uma fórmula, por exemplo um `=HYPERLINK(...)` vindo de uma fonte. O texto das fontes leva um `'` à frente nesses casos.

**Porque é que a página pública usa uma allowlist de fontes e não uma blocklist?**
Com uma blocklist, uma fonte nova entrava na página por omissão, antes de alguém ler os termos. Com uma allowlist, fica de fora até ser acrescentada de propósito. O erro seguro é não publicar.

**⭐ Como sabes que a regra de texto das rondas regionais não deita fora coisas boas?**
Medi-a: apanhou 13 itens e vi-os um a um, eram todos rondas estaduais do Craft N Code (13 de 13). Isso é precisão. A revocação (quantas rondas regionais escapam) não está medida: é para isso que serve o gold set da Fase 3.

**Porque é que a deduplicação da Fase 2 é só uma regra?**
Porque chegava para os casos que existiam (4 pares, os 4 certos) e porque a versão a sério precisa de pares marcados à mão para medir precisão e revocação. Fazer embeddings sem essa medição seria complexidade sem prova.

**⭐ Porque é que o pipeline e a tarefa manual correm em paralelo 2 semanas?**
É uma migração com paridade, como TED×BOSA: só se desliga o processo antigo quando o novo apanha o que ele apanhava. Hoje o radar encontra 3 de 28 linhas da pesquisa manual, porque 18 vêm do Devpost, que está fora pelos termos. Desligar a tarefa agora seria perder esses 18.

## Fase 3

**⭐ Porque é que cada campo extraído leva uma citação?**
Porque assim a resposta da LLM pode ser verificada por código, e não por confiança. O código procura a citação no texto da fonte. Se não a encontrar, apaga o campo antes de o gravar. É a métrica "0 alucinações": um valor sem prova não entra na base.

**⭐ Porque é que a regra de adoção foi escrita antes do bake-off?**
Se a escrevesse depois de ver os números, podia ajustá-la sem dar por isso até o modelo preferido passar (é o p-hacking). Está num commit próprio, anterior a qualquer chamada, e um teste falha se os limiares mudarem sem uma decisão nova.

**⭐ Porque é que o pré-preenchimento do Claude não é o gold?**
Um modelo a marcar o que outro modelo vai ser avaliado tem os mesmos pontos cegos. A revocação de 24% da regra regional, por exemplo, é medida contra o pré-preenchimento: se o pré-preenchimento errar, o número erra também. Só os itens revistos por um humano contam como verdade, e a regra de adoção exige pelo menos 100.

**Porque é que o IC de Wilson e não "exatidão ± 2 desvios"?**
Com proporções perto de 0% ou de 100% e n pequeno, o intervalo normal sai de [0, 1] e é estreito demais. O de Wilson fica sempre dentro de [0, 1] e é honesto com 150 itens. Exemplo: 90 certos em 100 dá [83%, 94%], e não ±6 pontos simétricos.

**⭐ Como é que garantes "0 chamadas no 2.º run"?**
A chave da cache é (item, `content_hash` do bruto, versão do prompt). Se já existe uma extração `ok` ou `invalid` para essa chave, a LLM não é chamada. Mudar o bruto, o prompt ou o esquema muda a chave, e só aí volta a haver chamadas. As `error` (rede, quota) voltam a ser tentadas. Há um teste que conta as chamadas com um servidor falso.

**Porque é que um 429 com `Retry-After` de uma hora não espera?**
Num free tier, um `Retry-After` longo quer dizer que a quota do dia acabou. Esperar bloquearia o run inteiro. O fornecedor sai do run e o item passa ao failover, que é o segundo modelo que passou a regra de adoção.

**⭐ Porque é que o "é um hackathon?" é um campo e não um classificador à parte?**
Porque a mesma chamada já lê o texto todo, e uma segunda chamada duplicaria o custo e as quotas. Há um limite: só vê o que passou o filtro por regras do Go. Por isso mede a precisão do filtro (91% no pré-preenchimento), mas não a revocação: os rejeitados não ficam guardados.

**Porque é que a curva de aprendizagem não foi medida já?**
Porque é da destilação (Fase 4), e o plano manda segui-lo. Ficou escrito o protocolo (pontos de 100, 250, 500…; F1 macro num teste fixo; parar quando dobrar os labels der menos de 1 ponto). Com 173 itens com texto, a curva vai parar cedo, e isso também é um resultado a reportar.

**⭐ Porque é que dividiste o gold em dev e teste a meio da fase?**
Porque a análise do 1.º run mostrou erros de convenção que um prompt melhor resolvia. Afinar o prompt nos 150 e voltar a medir nos mesmos 150 dava um número otimista. Fixei os 50 de dev (para afinar) e os 100 de teste (para decidir) num commit, antes de correr o prompt novo. No teste, o x2 deu `is_hackathon` 94%, o mesmo que no dev, o que sugere que não houve sobreajuste.

**⭐ 91% de citações válidas: o modelo alucinava?**
Não. Vi uma a uma as citações rejeitadas que inspecionei: existiam no texto, mas o texto tinha Markdown (`**36 hours**`) e o modelo citava sem os asteriscos. Era um defeito do verificador. Depois da correção, as citações válidas passaram a 98–99%. A lição: antes de culpar o modelo, olha para os casos que falharam.

**Porque é que guardas a resposta bruta do modelo?**
Para poder mudar o verificador sem pagar outra vez as chamadas. Com a coluna `raw`, o `radar-py reverify` refaz a verificação das citações sobre as respostas antigas. Sem ela, tive de apagar e refazer 50 extrações.

**Porque é que o Ollama não serve, se é grátis e ilimitado?**
Medido: num portátil sem GPU dedicada, o qwen2.5:3b leva em média ~51 s por item (p95 de 73 s), dá 16% de respostas inválidas e só 71% das citações existem. Ilimitado não chega se a qualidade não passa a regra. Fica como a referência "sem depender de ninguém".

**Como é que o cliente reage quando a quota grátis acaba?**
O Gemini responde 429 com `retryDelay` de quase 8 horas. Acima de 60 s, o cliente trata isso como quota esgotada: tira o fornecedor do run e passa ao seguinte da cadeia. Neste caso não havia seguinte, e o run parou limpo, sem erros. O que ficou por fazer corre no próximo run, porque a cache só salta o que já foi extraído.

**⭐ O que é um LLM-juiz e onde é que te enganas com ele?**
É usar um modelo para decidir qual de duas respostas está certa. Aqui decidiu os 109 campos em que o Gemini e o pré-preenchimento discordavam: às cegas, como A ou B, por ordem sorteada, e com as citações verificadas por código. Há duas armadilhas. A primeira é a preferência pela própria família: o juiz (Claude) deu razão ao pré-preenchimento (também Claude) em 88 de 109 campos, e isso pode ser estilo e não verdade. A segunda é que só se julgam os desacordos, por isso os erros em que os dois concordam passam. A forma barata de medir o juiz é um humano rever uma amostra das decisões dele.

**Porque é que um servidor local mostrava dados velhos?**
No Windows, o `SO_REUSEADDR` (que o `HTTPServer` do Python liga por omissão) deixa dois processos escutar na mesma porta sem erro. O processo antigo continuava a responder. A correção foi ligar a porta em modo exclusivo (`allow_reuse_address = False`), com um teste que espera "porta ocupada" no segundo servidor.

**⭐ Porque é que não se edita à mão a temperatura num ficheiro do Ollama?**
O Ollama guarda os modelos por conteúdo: cada ficheiro (blob) chama-se pelo SHA-256 do que tem lá dentro, e um *manifest* lista os blobs de cada modelo. Mudar um byte faz o hash deixar de bater, e o Ollama trata o ficheiro como corrompido. Para mudar parâmetros, escreve-se um `Modelfile` e corre-se `ollama create`: nasce um blob novo e um manifest novo, e o blob de pesos (1,84 GB) é reutilizado sem cópia. É a mesma ideia do git: um objeto nunca se edita, cria-se outro.

## Site e chat (D72, D73)

**⭐ Porque é que o site lê um JSON em vez de o Python gerar o HTML?**
As regras dos termos (que fontes e que campos se podem publicar) ficam num só sítio, o Python, com testes: uma allowlist de fontes e uma allowlist de chaves por evento. O Vue só desenha o que recebe, por isso uma alteração de design nunca publica um campo a mais. O contrato está tipado nos dois lados (`site.py` e `web/src/lib/data.ts`), e o `vue-tsc` no CI parte o build se uma chave mudar só num deles.

**⭐ Porque é que o "Why #N" mostra as submissões previstas e não os inscritos?**
A lista do TERMOS do que a página pública pode mostrar é nome, datas, formato e local, prémio total, prazo e link. Os inscritos não estão lá. As submissões previstas são um número nosso (a saída do modelo), por isso podem ir para o site e explicam o score melhor do que os inscritos.

**Porque é que o site tem 4 páginas reais e não um router?**
O GitHub Pages não reescreve rotas: com um router em modo history, `/ranking` dava 404 ao abrir o link. O modo hash (`/#/ranking`) funciona, mas dá URLs feios e uma só pré-visualização para todas as páginas. O Vite faz o build multi-página com uma linha de configuração, e cada página tem o seu título e a sua descrição.

**⭐ Porque é que o chat com o ranking é um servidor MCP local e não um chat no site?**
Um chat no site precisava de um backend com uma chave de API: custo por pergunta, proteção contra abuso e, mesmo assim, só as fontes publicáveis. O MCP local usa o Claude que eu já tenho, sem custo por pergunta, vê os dados privados (Kaggle, MLH, o meu perfil) e não expõe nada na web. Em troca, só funciona no meu PC e com uma base fresca.

**Como garantes que o MCP não escreve na base?**
Com duas barreiras independentes. A base abre em `mode=ro` (o SQLite recusa qualquer escrita) e a ligação tem um authorizer que só deixa passar leituras. Mesmo o `sql` livre só aceita SELECT/WITH, e um `WITH … DELETE` é recusado pelo authorizer. O teste compara o hash da base antes e depois.

**Porque é que duas recolhas ao mesmo tempo levaram 429 do Luma?**
O limite de 1 pedido/s é por processo: cada ingest tem o seu cliente HTTP. A 15 dez correram dois ingests na mesma máquina (um numa cópia para o site, outro na base do teste 3), com 80 s de diferença, e o Luma viu ~2 pedidos/s. Os dois levaram 429. A regra prática é nunca correr dois ingests ao mesmo tempo; no Actions, o `concurrency` do `daily.yml` já o garante.
