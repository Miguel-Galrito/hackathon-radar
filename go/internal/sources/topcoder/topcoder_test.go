package topcoder

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// Fixtures gravadas a 8/12/2026 com `radar fetch`:
//   - active_p1.json é a resposta real de ?status=ACTIVE: [] (0 desafios
//     ativos públicos);
//   - recent_p1.json e recent_p2.json são as páginas 1 e 2 de
//     ?sortBy=updated&sortOrder=desc&perPage=5, cortadas: tirei description,
//     phases, reviewers, terms, discussions, attachments, events e os campos
//     com pessoas (createdBy, updatedBy, approvalApprovedBy, winners).
//
// Como não havia desafios ACTIVE, o teste da paginação serve as páginas
// "recent" (rascunhos, testes, concluídos) nos URIs de ?status=ACTIVE: assim
// verifica-se que se seguem as páginas e que o lixo sai todo.
func fixture(name string) string { return filepath.Join("testdata", name) }

func TestList(t *testing.T) {
	tests := []struct {
		name      string
		perPage   int
		routes    map[string]string
		wantItems int
	}{
		{
			name: "resposta real: 0 ativos", perPage: 100,
			routes:    map[string]string{"/v6/challenges?status=ACTIVE&perPage=100&page=1": fixture("active_p1.json")},
			wantItems: 0,
		},
		{
			// Páginas cheias (5) continuam; a 3.ª vem vazia e pára. Os 10
			// desafios são DRAFT, NEW (testes) ou COMPLETED: todos filtrados.
			name: "paginação e filtro do lixo", perPage: 5,
			routes: map[string]string{
				"/v6/challenges?status=ACTIVE&perPage=5&page=1": fixture("recent_p1.json"),
				"/v6/challenges?status=ACTIVE&perPage=5&page=2": fixture("recent_p2.json"),
				"/v6/challenges?status=ACTIVE&perPage=5&page=3": fixture("active_p1.json"),
			},
			wantItems: 0,
		},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			srv := sourcetest.Server(t, tc.routes)
			s := &Source{APIURL: srv.URL, SiteURL: "https://www.topcoder.com", PerPage: tc.perPage, MaxPages: 5}
			raws, err := s.List(context.Background(), sourcetest.Client())
			if err != nil {
				t.Fatal(err)
			}
			if len(raws) != tc.wantItems {
				t.Errorf("%d itens, quero %d", len(raws), tc.wantItems)
			}
		})
	}
	if !New().AllowEmpty() {
		t.Error("topcoder tem de aceitar 0 itens (sources.EmptyOK)")
	}
}

func loadAll(t *testing.T) map[string]challenge {
	t.Helper()
	out := map[string]challenge{}
	for _, f := range []string{"recent_p1.json", "recent_p2.json"} {
		var cs []challenge
		if err := json.Unmarshal(sourcetest.ReadFile(t, fixture(f)), &cs); err != nil {
			t.Fatal(err)
		}
		for _, c := range cs {
			out[c.Name] = c
		}
	}
	return out
}

// O filtro, desafio a desafio. Os desafios são reais; a linha "ativo" muda
// só o estado de um desafio concluído, para ver que um ACTIVE com prémio
// passa (não havia nenhum ACTIVE público para gravar).
func TestJunk(t *testing.T) {
	all := loadAll(t)
	activate := func(c challenge) challenge { c.Status = "ACTIVE"; return c }
	tests := []struct {
		name string
		c    challenge
		want string
	}{
		{"rascunho", all["SpaceTek"], "estado DRAFT"},
		{"teste NEW", all["Test PM-6641"], "estado NEW"},
		{"concluído", all["Combinator: Build the Best-of-All Submission Agent"], "estado COMPLETED"},
		{"ativo com prémio", activate(all["Combinator: Build the Best-of-All Submission Agent"]), ""},
		{"ativo com nome de teste", activate(all["test"]), "nome de teste"},
		{"ativo com prémio de $1", activate(all["SpaceTek"]), "sem prémio em dinheiro"},
		{"ativo sem prémio (MM)", activate(all["Marathon Match 168"]), "sem prémio em dinheiro"},
	}
	for _, tc := range tests {
		if tc.c.ID == "" {
			t.Fatalf("%s: desafio em falta nas fixtures", tc.name)
		}
		if got := tc.c.junk(); got != tc.want {
			t.Errorf("%s: junk = %q, quero %q", tc.name, got, tc.want)
		}
	}
}

func TestNormalize(t *testing.T) {
	all := loadAll(t)
	s := New()
	tests := []struct {
		name string
		want model.Hackathon
	}{
		{
			// Prémios PLACEMENT 600+300+150; o COPILOT (300) não conta.
			name: "FAST - Premium Fashion Storefront Design Challenge (48 hrs)",
			want: model.Hackathon{Kind: model.KindHackathon, PrizeTotal: model.Ptr[int64](1050), PrizeCurrency: "USD", PrizeCashCount: model.Ptr(3), SourceStatus: "COMPLETED"},
		},
		{
			name: "Combinator: Build the Best-of-All Submission Agent",
			want: model.Hackathon{Kind: model.KindHackathon, PrizeTotal: model.Ptr[int64](600), PrizeCurrency: "USD", PrizeCashCount: model.Ptr(3), SourceStatus: "COMPLETED"},
		},
		{
			// Marathon Match, track Data Science, sem prémio em dinheiro.
			name: "Marathon Match 168",
			want: model.Hackathon{Kind: model.KindMLCompetition, SourceStatus: "COMPLETED"},
		},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			c := all[tc.name]
			r, err := s.raw(c)
			if err != nil {
				t.Fatal(err)
			}
			if strings.Contains(string(r.Body), "egistrants") {
				t.Errorf("o Body não devia ter os inscritos: %s", r.Body)
			}
			if c.NumOfRegistrants == nil || string(r.Volatile) != fmt.Sprintf(`{"participants":%d}`, *c.NumOfRegistrants) {
				t.Errorf("Volatile = %s", r.Volatile)
			}
			got, err := s.Normalize(r)
			if err != nil {
				t.Fatal(err)
			}
			sourcetest.MustValidate(t, got)
			if got.Source != "topcoder" || got.SourceID != c.ID || got.Name != tc.name || got.URL != r.URL {
				t.Errorf("identificação errada: %+v", got)
			}
			if got.Kind != tc.want.Kind || got.SourceStatus != tc.want.SourceStatus || got.PrizeCurrency != tc.want.PrizeCurrency {
				t.Errorf("kind/estado/moeda = %s/%s/%s, quero %s/%s/%s", got.Kind, got.SourceStatus, got.PrizeCurrency, tc.want.Kind, tc.want.SourceStatus, tc.want.PrizeCurrency)
			}
			if !eqPtr(got.PrizeTotal, tc.want.PrizeTotal) || !eqPtr(got.PrizeCashCount, tc.want.PrizeCashCount) {
				t.Errorf("prémio = %v (%v), quero %v (%v)", deref(got.PrizeTotal), deref(got.PrizeCashCount), deref(tc.want.PrizeTotal), deref(tc.want.PrizeCashCount))
			}
			if got.StartsAt == "" || got.EndsAt == "" || got.SubmissionDeadline == "" || got.RegistrationDeadline == "" {
				t.Errorf("faltam datas: %+v", got)
			}
			if !eqPtr(got.Participants, c.NumOfRegistrants) {
				t.Errorf("Participants = %v, quero %v", deref(got.Participants), deref(c.NumOfRegistrants))
			}
		})
	}

	// Datas exatas de um caso.
	c := all["Combinator: Build the Best-of-All Submission Agent"]
	r, err := s.raw(c)
	if err != nil {
		t.Fatal(err)
	}
	r.Volatile = nil // sem Volatile, os inscritos ficam vazios
	got, err := s.Normalize(r)
	if err != nil {
		t.Fatal(err)
	}
	if got.EndsAt != "2026-11-28T08:01:11Z" {
		t.Errorf("EndsAt = %q", got.EndsAt)
	}
	if got.Participants != nil {
		t.Errorf("Participants = %d, quero vazio sem Volatile", *got.Participants)
	}
}

func TestHasNext(t *testing.T) {
	link := `<https://api.topcoder.com/v6/challenges?perPage=5&page=2>; rel="next", <https://api.topcoder.com/v6/challenges?perPage=5&page=9>; rel="last"`
	lastLink := `<https://api.topcoder.com/v6/challenges?perPage=5&page=1>; rel="first"`
	tests := []struct {
		name         string
		h            http.Header
		page, n, per int
		want         bool
	}{
		{"Link com next", http.Header{"Link": {link}}, 1, 5, 5, true},
		{"Link sem next", http.Header{"Link": {lastLink}}, 9, 5, 5, false},
		{"X-Total-Pages", http.Header{"X-Total-Pages": {"3"}}, 2, 5, 5, true},
		{"X-Total-Pages, última", http.Header{"X-Total-Pages": {"3"}}, 3, 5, 5, false},
		{"sem cabeçalhos, cheia", http.Header{}, 1, 5, 5, true},
		{"sem cabeçalhos, incompleta", http.Header{}, 1, 3, 5, false},
		{"vazia", http.Header{"Link": {link}}, 1, 0, 5, false},
	}
	for _, tc := range tests {
		if got := hasNext(tc.h, tc.page, tc.n, tc.per); got != tc.want {
			t.Errorf("%s: hasNext = %v, quero %v", tc.name, got, tc.want)
		}
	}
}

func eqPtr[T comparable](a, b *T) bool {
	if a == nil || b == nil {
		return a == b
	}
	return *a == *b
}

func deref[T any](p *T) any {
	if p == nil {
		return nil
	}
	return *p
}
