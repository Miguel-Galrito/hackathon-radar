// Package zindi é o adaptador da fonte zindi (Fase 1, lote 1c): competições
// de ML da Zindi, lidas pela API pública que o próprio site usa
// (api.zindi.world; o api.zindi.africa faz 308 para lá).
//
// Termos (https://zindi.world/terms, sem data nem versão, lidos a 8/12/2026):
// não falam de robots, spiders nem recolha automática; a secção "Intellectual
// Property" proíbe reproduzir, republicar, descarregar ou guardar o material do
// site "except as allowed". Veredito: Ler = cinzento, contra; Publicar factos =
// cinzento, contra. Por isso o Body guarda só factos (datas, prémio, tamanho
// da equipa), nunca descrições nem regras. robots.txt de api.zindi.world: vazio.
package zindi
