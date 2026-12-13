package sources

import (
	"strings"
	"testing"
	"unicode/utf8"
)

func TestExcerpt(t *testing.T) {
	word := strings.Repeat("a", 9) + " " // 10 caracteres
	long := strings.Repeat(word, 250)    // 2 500 caracteres
	noSpace := strings.Repeat("é", 2100) // multibyte e sem espaços
	tail := strings.Repeat("b", 1995) + " " + strings.Repeat("c", 10)
	tests := []struct {
		name    string
		in      string
		wantLen int    // em caracteres
		suffix  string // como tem de acabar
	}{
		{"vazio", "", 0, ""},
		{"curto, com espaços nas pontas", "  Hack night  ", 10, "night"},
		{"exatamente o máximo", strings.Repeat("x", ExcerptMax), ExcerptMax, "x"},
		// Corta nos 2 000 e recua até ao último espaço: 1 999 caracteres, sem o espaço.
		{"longo: não deixa uma palavra a meio", long, ExcerptMax - 1, "aaaaaaaaa"},
		{"sem espaços: corta nos 2 000, sem partir um carácter", noSpace, ExcerptMax, "é"},
		// O espaço está no carácter 1 996: recua até lá.
		{"a palavra cortada é a última", tail, 1995, "b"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got := Excerpt(tt.in)
			if n := utf8.RuneCountInString(got); n != tt.wantLen {
				t.Errorf("tamanho = %d, want %d", n, tt.wantLen)
			}
			if !utf8.ValidString(got) {
				t.Error("o excerto não é UTF-8 válido")
			}
			if !strings.HasSuffix(got, tt.suffix) || strings.TrimSpace(got) != got {
				t.Errorf("acaba em %q, want %q e sem espaços nas pontas", got[max(0, len(got)-12):], tt.suffix)
			}
		})
	}
}
