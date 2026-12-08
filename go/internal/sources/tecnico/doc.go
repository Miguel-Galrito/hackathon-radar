// Package tecnico é o adaptador da agenda de eventos do Instituto Superior
// Técnico (Fase 1, lote 1b).
//
// Lê o RSS do WordPress em https://tecnico.ulisboa.pt/pt/eventos/feed/, que o
// próprio portal anuncia ("Feed de Notícias RSS"). O pubDate de cada item é a
// data do evento (o tema troca a data de publicação pela do evento), e o feed
// vem ordenado do evento mais distante para o mais antigo, com ?paged=N.
//
// O feed tem todos os eventos do Técnico (concertos, seminários, dias abertos),
// por isso o List filtra os que parecem hackathons. Foi a única fonte com o
// TecStorm'27 a 8/12/2026.
//
// Termos (lidos a 8/12/2026):
//   - "Termos e Condições" (/pt/informacoes/termos-e-condicoes/, atualizada a
//     25/11/2026): exoneração de responsabilidade, dados dos utilizadores e foro
//     de Lisboa; nada sobre acesso automático;
//   - "Direitos de Autor" (/pt/informacoes/direitos-de-autor/, atualizada a
//     21/6/2016): os conteúdos não podem ser editados, publicados, reproduzidos,
//     descarregados, copiados nem extraídos para outras utilizações sem
//     autorização escrita, salvo a utilização livre prevista no Código do
//     Direito de Autor;
//   - robots.txt: só proíbe /placeholder/, /wp-admin/, /wp-login.php e /login.
//
// Por isso: ler o feed para o ranking pessoal é cinzento a favor (é um feed
// público, feito para ser lido por programas); na página pública vão só os
// factos (nome, datas, local e link), nunca o texto nem as imagens do portal.
package tecnico
