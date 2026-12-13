// Package kaggle é o adaptador da fonte kaggle: as competições de ML abertas,
// lidas pela API oficial do Kaggle (a mesma que o cliente `kaggle competitions
// list` usa), com a chave pessoal do Miguel.
//
// Termos (https://www.kaggle.com/terms e /aup, versão de 22/06/2025, lidos a
// 12/12/2026): o uso é "internal, personal, non-commercial"; é proibido fazer
// "crawls, scrapes or spiders" das páginas e guardar "any significant portion
// of the Content"; publicar conteúdo de outros sem consentimento também. Por
// isso: só a API oficial (nunca as páginas), só factos no Body (sem descrições),
// e a fonte nunca entra na página pública (py/radar/publish/site.py). Veredito:
// Ler = cinzento, a favor (API oficial, uso pessoal); Publicar = proibido.
//
// Chave: KAGGLE_API_TOKEN (token novo, Bearer), ou KAGGLE_USERNAME e KAGGLE_KEY,
// ou, em $KAGGLE_CONFIG_DIR ou ~/.kaggle, o ficheiro access_token (token novo) ou
// o kaggle.json (chave antiga, Basic).
// Sem chave, o ingest de todas as fontes salta o Kaggle com um aviso.
package kaggle
