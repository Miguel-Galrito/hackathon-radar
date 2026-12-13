package sources

import (
	"strings"
	"unicode"
)

// Regras do filtro "é um hackathon?" das fontes ruidosas (T7, D63). Vão para
// a coluna rejected.rule.
const (
	// RuleNoHackTerm: nem o nome nem o texto têm um termo de
	// extract.LooksLikeHackathon (hackathon, hack night, buildathon…).
	RuleNoHackTerm = "no_hack_term"
	// RuleNotHackathonType: a própria fonte diz que o tipo não é hackathon
	// (no Unstop, type != "hackathons").
	RuleNotHackathonType = "not_hackathon_type"
)

// Rejection é um item que o filtro por regras de uma fonte deitou fora (D63).
// O ingest grava-o na tabela rejected, só com factos (nome, link, datas,
// formato), a regra e um excerto do texto; nunca em hackathons.
type Rejection struct {
	// Raw é o registo tal como iria para o Normalize se tivesse passado: o
	// ingest normaliza-o para tirar os factos. O Body não se grava.
	Raw     Raw
	Rule    string // RuleNoHackTerm ou RuleNotHackathonType
	Excerpt string // o início do texto que o filtro leu (ver Excerpt)
}

// Rejecter é opcional: uma fonte com filtro por regras diz que itens o último
// List deitou fora. Cada List recomeça a lista, por isso o ingest lê-a logo a
// seguir ao List (as fontes correm uma de cada vez).
type Rejecter interface {
	Rejected() []Rejection
}

// ExcerptMax é o tamanho máximo do excerto guardado, em caracteres (D63):
// cobre a descrição inteira de metade dos eventos do Luma (mediana medida a
// 13/12/2026: 1 819 caracteres) e é 1/6 do que a LLM lê.
const ExcerptMax = 2000

// Excerpt devolve o início de s com até ExcerptMax caracteres, sem espaços
// nas pontas. Se cortar, recua até ao último espaço (desde que não perca mais
// de 100 caracteres) para não deixar uma palavra a meio.
func Excerpt(s string) string {
	s = strings.TrimSpace(s)
	r := []rune(s)
	if len(r) <= ExcerptMax {
		return s
	}
	cut := r[:ExcerptMax]
	for i := len(cut) - 1; i >= ExcerptMax-100; i-- {
		if unicode.IsSpace(cut[i]) {
			cut = cut[:i]
			break
		}
	}
	return strings.TrimSpace(string(cut))
}
