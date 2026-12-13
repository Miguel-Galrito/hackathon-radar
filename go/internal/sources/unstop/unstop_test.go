package unstop

import (
	"context"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"
	"testing"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// As fixtures testdata/search_p{1..7}.json são as 7 páginas reais da pesquisa
// de 8 dez 2026 (per_page=30; 202 itens, last_page=7), gravadas com
// `radar fetch`. Foram cortadas para caberem em 300 KB: ficam 3 itens por
// página (21 no total), escolhidos à mão na página 1 (um que não é hackathon e
// o "Java training Re-Exam") e os 3 primeiros nas outras, e o details de cada
// um foi cortado a 400 caracteres, sem emails nem telefones. A paginação
// (current_page, last_page, total) ficou tal e qual.

func newTestSource(t *testing.T, maxPages int) *Source {
	t.Helper()
	routes := map[string]string{}
	for p := 1; p <= 7; p++ {
		routes[fmt.Sprintf("/api/public/opportunity/search-result?opportunity=hackathons&oppstatus=open&per_page=30&page=%d", p)] =
			fmt.Sprintf("testdata/search_p%d.json", p)
	}
	srv := sourcetest.Server(t, routes)
	s := New()
	s.BaseURL, s.MaxPages = srv.URL, maxPages
	return s
}

func TestList(t *testing.T) {
	tests := []struct {
		name      string
		maxPages  int
		wantItems int
		wantRej   int // rejeitados pelo filtro (D63): aqui, todos os que saem
		wantPages int
		wantIn    []string // ids que têm de ficar
		wantOut   []string // ids que o filtro tira
	}{
		{
			// 21 itens nas fixtures: 10 ficam, 11 saem (todos com inscrições
			// abertas e type "hackathons", por isso saem pela regra do texto).
			name: "todas as páginas", maxPages: 20, wantItems: 10, wantRej: 11, wantPages: 7,
			// 1849847 ChaiAndCode Hackathon (título); 1806016 Incursion 2027.
			// 1849795 "Java training Re-Exam" passa pela descrição ("a
			// hackathon-style challenge"): é um falso positivo conhecido.
			wantIn: []string{"1849847", "1806016", "1849795"},
			// 1849888 Code Wars (programação competitiva); 1764465 Techkriti
			// Grand Prix (robótica).
			wantOut: []string{"1849888", "1764465"},
		},
		{name: "teto de páginas", maxPages: 2, wantItems: 4, wantRej: 2, wantPages: 2},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			s := newTestSource(t, tt.maxPages)
			c := sourcetest.Client()
			raws, err := s.List(context.Background(), c)
			if err != nil {
				t.Fatal(err)
			}
			if len(raws) != tt.wantItems {
				t.Fatalf("itens = %d, want %d", len(raws), tt.wantItems)
			}
			if got := c.Stats().Requests; got != tt.wantPages+1 { // +1: robots.txt
				t.Errorf("pedidos = %d, want %d", got, tt.wantPages+1)
			}
			ids := map[string]sources.Raw{}
			for _, r := range raws {
				ids[r.SourceID] = r
				if !strings.HasPrefix(r.URL, "https://unstop.com/hackathons/") {
					t.Errorf("%s: url %q", r.SourceID, r.URL)
				}
				body := string(r.Body)
				// "festival_id" só existe dentro de festival.regnRequirements.
				for _, k := range []string{`"registerCount"`, `"viewsCount"`, `"remaining_time"`, `"remain_days"`, `"updated_at"`, `"logoUrl2"`, `"festival_id"`} {
					if strings.Contains(body, k) {
						t.Errorf("%s: o Body tem o campo volátil %s", r.SourceID, k)
					}
				}
				// Os inscritos vão para o Volatile (fora do content_hash).
				var v volatileData
				if err := json.Unmarshal(r.Volatile, &v); err != nil || v.Participants == nil {
					t.Errorf("%s: Volatile sem participants: %s (%v)", r.SourceID, r.Volatile, err)
				}
			}
			for _, id := range tt.wantIn {
				if _, ok := ids[id]; !ok {
					t.Errorf("%s devia ficar", id)
				}
			}
			rejected := map[string]sources.Rejection{}
			for _, r := range s.Rejected() {
				rejected[r.Raw.SourceID] = r
				if _, ok := ids[r.Raw.SourceID]; ok {
					t.Errorf("%s: aceite e rejeitado", r.Raw.SourceID)
				}
				// O excerto pode ficar vazio: nas fixtures, o details foi cortado a 400
				// caracteres e há itens em que sobram só etiquetas HTML.
				if r.Rule != sources.RuleNoHackTerm || len([]rune(r.Excerpt)) > sources.ExcerptMax {
					t.Errorf("%s: regra %q, excerto com %d caracteres", r.Raw.SourceID, r.Rule, len([]rune(r.Excerpt)))
				}
				if !strings.HasPrefix(r.Raw.URL, "https://unstop.com/") {
					t.Errorf("%s: url %q", r.Raw.SourceID, r.Raw.URL)
				}
				// O Raw de um rejeitado normaliza (o ingest tira dele os factos).
				h, err := s.Normalize(r.Raw)
				if err != nil {
					t.Fatalf("%s: %v", r.Raw.SourceID, err)
				}
				sourcetest.MustValidate(t, h)
			}
			if len(rejected) != tt.wantRej {
				t.Errorf("rejeitados = %d, want %d", len(rejected), tt.wantRej)
			}
			// O excerto é o texto que o filtro leu: o details sem HTML.
			const codeWars = "Flagship competitive programming event under Prometeo 2027"
			if ex := rejected["1849888"].Excerpt; !strings.HasPrefix(ex, codeWars) {
				t.Errorf("excerto do Code Wars = %.60q…", ex)
			}
			for _, id := range tt.wantOut {
				if _, ok := ids[id]; ok {
					t.Errorf("%s devia ficar de fora", id)
				}
				if _, ok := rejected[id]; !ok {
					t.Errorf("%s devia estar nos rejeitados", id)
				}
			}
		})
	}
}

func TestFilterRule(t *testing.T) {
	tests := []struct {
		name string
		h    head
		text string
		want string
	}{
		{"hackathon no título", head{Type: "hackathons", Title: "ChaiAndCode Hackathon"}, "", ""},
		{"hackathon só no texto", head{Type: "hackathons", Title: "Java training Re-Exam"}, "a hackathon-style challenge", ""},
		{"sem termo", head{Type: "hackathons", Title: "Code Wars"}, "competitive programming contest", sources.RuleNoHackTerm},
		// O tipo vê-se primeiro, mesmo com "hackathon" no título.
		{"tipo errado", head{Type: "quizzes", Title: "Quiz Hackathon"}, "", sources.RuleNotHackathonType},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := filterRule(tt.h, tt.text); got != tt.want {
				t.Errorf("filterRule = %q, want %q", got, tt.want)
			}
		})
	}
}

// O Body tem de ser igual em dois List seguidos, para o content_hash não mudar.
func TestListStableBody(t *testing.T) {
	a, b := listAll(t), listAll(t)
	for i := range a {
		if string(a[i].Body) != string(b[i].Body) {
			t.Errorf("%s: Body diferente entre dois List", a[i].SourceID)
		}
	}
}

func TestNormalize(t *testing.T) {
	byID := map[string]sources.Raw{}
	for _, r := range listAll(t) {
		byID[r.SourceID] = r
	}
	allElig := "Engineering Students; Postgraduate; Undergraduate; Management; Medical; Law; Arts, Commerce, Sciences & Others"
	tests := []struct {
		id   string
		want model.Hackathon
	}{
		{
			id: "1806016", // híbrido; prémios em espécie ficam de fora da soma
			want: model.Hackathon{
				Source: "unstop", SourceID: "1806016", Kind: model.KindHackathon,
				Name:       "Incursion 2027 24-Hour National Level Hackathon",
				URL:        "https://unstop.com/hackathons/incursion-2027-24-hour-national-level-hackathon-dr-dy-patil-institute-of-technology-1806016",
				Organizers: []string{"Dr. DY Patil Institute of Technology"},
				Format:     model.FormatHybrid, Location: "Pune, Maharashtra, India", CountryCode: "IN",
				EndsAt: "2027-01-31T03:30:04Z", RegistrationDeadline: "2026-12-12T16:30:36Z",
				PrizeTotal: model.Ptr(int64(25000)), PrizeCurrency: "INR", PrizeCashCount: model.Ptr(5),
				Participants: model.Ptr(1732),
				TeamMin:      model.Ptr(2), TeamMax: model.Ptr(4),
				Eligibility:  allElig,
				Themes:       []string{"Software Development", "Quizzes & Treasure Hunt"},
				SourceStatus: "LIVE",
			},
		},
		{
			id: "1828890", // online; a morada do organizador não entra
			want: model.Hackathon{
				Source: "unstop", SourceID: "1828890", Kind: model.KindHackathon,
				Name:       "Agentic AI Hackathon 2026",
				URL:        "https://unstop.com/hackathons/agentic-ai-hackathon-2026-proton-solutions-1828890",
				Organizers: []string{"Proton Solutions"},
				Format:     model.FormatRemote,
				EndsAt:     "2026-12-09T18:30:00Z", RegistrationDeadline: "2026-12-09T18:30:00Z",
				PrizeTotal: model.Ptr(int64(96000)), PrizeCurrency: "INR", PrizeCashCount: model.Ptr(3),
				Participants: model.Ptr(2050),
				TeamMin:      model.Ptr(1), TeamMax: model.Ptr(2),
				Eligibility:  "All",
				Themes:       []string{"Agentic AI Engineer", "AI Engineering"},
				SourceStatus: "LIVE",
			},
		},
		{
			id: "1849847", // só prémios em espécie: sem prize_total
			want: model.Hackathon{
				Source: "unstop", SourceID: "1849847", Kind: model.KindHackathon,
				Name:       "ChaiAndCode Hackathon",
				URL:        "https://unstop.com/hackathons/chaiandcode-hackathon-hackwithpune-1849847",
				Organizers: []string{"HackWithPune"},
				Format:     model.FormatRemote,
				EndsAt:     "2027-01-19T04:30:41Z", RegistrationDeadline: "2027-01-08T07:30:48Z",
				Participants: model.Ptr(25),
				TeamMin:      model.Ptr(1), TeamMax: model.Ptr(6),
				Eligibility:  "Engineering Students; Postgraduate; Undergraduate; Arts, Commerce, Sciences & Others",
				Themes:       []string{"Software Development", "Agentic AI Engineer", "Full Stack Development"},
				SourceStatus: "LIVE",
			},
		},
	}
	s := New()
	for _, tt := range tests {
		t.Run(tt.id, func(t *testing.T) {
			r, ok := byID[tt.id]
			if !ok {
				t.Fatalf("%s não está no List", tt.id)
			}
			got, err := s.Normalize(r)
			if err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(got, tt.want) {
				t.Errorf("Normalize:\n got  %s\n want %s", dump(got), dump(tt.want))
			}
		})
	}
}

func TestNormalizeAllValid(t *testing.T) {
	s := New()
	raws := listAll(t)
	// Também os itens que o filtro tira têm de normalizar sem erro.
	for p := 1; p <= 7; p++ {
		var sp searchPage
		if err := json.Unmarshal(sourcetest.ReadFile(t, fmt.Sprintf("testdata/search_p%d.json", p)), &sp); err != nil {
			t.Fatal(err)
		}
		for _, item := range sp.Data.Data {
			body, err := cleanBody(item)
			if err != nil {
				t.Fatal(err)
			}
			raws = append(raws, sources.Raw{Body: body})
		}
	}
	for _, r := range raws {
		h, err := s.Normalize(r)
		if err != nil {
			t.Fatalf("%s: %v", r.SourceID, err)
		}
		sourcetest.MustValidate(t, h)
	}
}

func TestNormalizeVolatile(t *testing.T) {
	body := json.RawMessage(`{"id":1,"title":"Hack X","seo_url":"https://unstop.com/hackathons/hack-x-1"}`)
	tests := []struct {
		name     string
		volatile json.RawMessage
		want     *int
		wantErr  bool
	}{
		{name: "sem Volatile", volatile: nil, want: nil},
		{name: "com inscritos", volatile: json.RawMessage(`{"participants":42}`), want: model.Ptr(42)},
		{name: "JSON inválido", volatile: json.RawMessage(`{`), wantErr: true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			h, err := New().Normalize(sources.Raw{Body: body, Volatile: tt.volatile})
			if (err != nil) != tt.wantErr {
				t.Fatalf("err = %v, wantErr %v", err, tt.wantErr)
			}
			if !tt.wantErr && !reflect.DeepEqual(h.Participants, tt.want) {
				t.Errorf("participants = %v, want %v", h.Participants, tt.want)
			}
		})
	}
}

func TestPrizeTotal(t *testing.T) {
	cash, kind := model.Ptr("cash"), model.Ptr("kind")
	tests := []struct {
		name     string
		in       []prize
		amount   *int64
		currency string
		count    *int
	}{
		{"vazio", nil, nil, "", nil},
		{"dinheiro", []prize{{model.Ptr(10000.0), "INR", cash}, {model.Ptr(5000.0), "INR", nil}}, model.Ptr(int64(15000)), "INR", model.Ptr(2)},
		{"espécie com valor fica de fora", []prize{{model.Ptr(100000.0), "INR", kind}, {model.Ptr(5000.0), "INR", cash}}, model.Ptr(int64(5000)), "INR", model.Ptr(1)},
		{"só espécie", []prize{{nil, "INR", kind}}, nil, "", nil},
		// Caso real (1847292, CGCU AgentForge 2027): INR e USD no mesmo evento.
		{"duas moedas", []prize{{model.Ptr(100000.0), "INR", cash}, {model.Ptr(5000.0), "USD", cash}}, nil, "", model.Ptr(2)},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			amount, currency, count := prizeTotal(tt.in)
			if !reflect.DeepEqual(amount, tt.amount) || currency != tt.currency || !reflect.DeepEqual(count, tt.count) {
				t.Errorf("prizeTotal = %v %q %v; want %v %q %v", amount, currency, count, tt.amount, tt.currency, tt.count)
			}
		})
	}
}

func listAll(t *testing.T) []sources.Raw {
	t.Helper()
	raws, err := newTestSource(t, 20).List(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	return raws
}

func dump(h model.Hackathon) string {
	b, _ := json.Marshal(h)
	return string(b)
}
