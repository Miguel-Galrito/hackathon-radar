package devfolio

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// As fixtures são respostas reais de 8 dez 2026, gravadas com `radar fetch`:
//   - testdata/list_p{1,2,3}.json: /api/hackathons com limit=10 (23 itens em
//     3 páginas). Foram cortadas: sem participants_details (nomes de
//     participantes), sem hackathon_setting.contact_email, e com desc e
//     tagline cortados a 300 caracteres, sem emails nem telefones;
//   - testdata/prizes/<slug>.json: /prizesAggregate de cada um, tal e qual.

// newTestSource aponta a fonte para um sourcetest.Server com as fixtures.
func newTestSource(t *testing.T, maxPages int) *Source {
	t.Helper()
	routes := map[string]string{}
	for p := 1; p <= 3; p++ {
		routes[fmt.Sprintf("/api/hackathons?filter=application_open&page=%d&limit=10", p)] =
			fmt.Sprintf("testdata/list_p%d.json", p)
	}
	files, err := filepath.Glob("testdata/prizes/*.json")
	if err != nil || len(files) == 0 {
		t.Fatalf("fixtures de prémios: %v", err)
	}
	for _, f := range files {
		slug := strings.TrimSuffix(filepath.Base(f), ".json")
		routes["/api/hackathons/"+slug+"/prizesAggregate"] = f
	}
	srv := sourcetest.Server(t, routes)
	s := New()
	s.BaseURL, s.PageSize, s.MaxPages = srv.URL, 10, maxPages
	return s
}

func TestList(t *testing.T) {
	tests := []struct {
		name      string
		maxPages  int
		wantItems int
		wantReqs  int // pedidos à API: páginas + prémios (sem o robots.txt)
	}{
		{name: "todas as páginas", maxPages: 20, wantItems: 23, wantReqs: 3 + 23},
		{name: "teto de páginas", maxPages: 2, wantItems: 20, wantReqs: 2 + 20},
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
			// +1: o robots.txt do servidor de teste.
			if got := c.Stats().Requests; got != tt.wantReqs+1 {
				t.Errorf("pedidos = %d, want %d", got, tt.wantReqs+1)
			}
			seen := map[string]bool{}
			for _, r := range raws {
				if seen[r.SourceID] {
					t.Errorf("id repetido %s", r.SourceID)
				}
				seen[r.SourceID] = true
				if !strings.HasPrefix(r.URL, "https://") || !strings.HasSuffix(r.URL, ".devfolio.co/") {
					t.Errorf("%s: url %q", r.SourceID, r.URL)
				}
				var m map[string]json.RawMessage
				if err := json.Unmarshal(r.Body, &m); err != nil {
					t.Fatal(err)
				}
				for _, k := range []string{"participants_count", "participants_details", "rating", "cover_img"} {
					if _, ok := m[k]; ok {
						t.Errorf("%s: o Body tem o campo volátil %q", r.SourceID, k)
					}
				}
				if _, ok := m["prizes_aggregate"]; !ok {
					t.Errorf("%s: o Body não tem prizes_aggregate", r.SourceID)
				}
				// Os inscritos vão para o Volatile (fora do content_hash).
				var v volatileData
				if err := json.Unmarshal(r.Volatile, &v); err != nil || v.Participants == nil {
					t.Errorf("%s: Volatile sem participants: %s (%v)", r.SourceID, r.Volatile, err)
				}
			}
		})
	}
}

// O Body tem de ser igual em dois List seguidos, para o content_hash não mudar.
func TestListStableBody(t *testing.T) {
	s := newTestSource(t, 20)
	a, err := s.List(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	b, err := s.List(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	for i := range a {
		if string(a[i].Body) != string(b[i].Body) {
			t.Errorf("%s: Body diferente entre dois List", a[i].SourceID)
		}
	}
}

func TestNormalize(t *testing.T) {
	raws := listAll(t)
	byID := map[string]sources.Raw{}
	for _, r := range raws {
		byID[r.SourceID] = r
	}
	tests := []struct {
		id   string
		want model.Hackathon
	}{
		{
			id: "c84b90d65eff4ae083366fc1cc549e81", // hackodisha-6a: online, prémio em USD
			want: model.Hackathon{
				Source: "devfolio", SourceID: "c84b90d65eff4ae083366fc1cc549e81", Kind: model.KindHackathon,
				Name: "hackodisha-6.0", URL: "https://hackodisha-6a.devfolio.co/",
				Format:   model.FormatRemote,
				StartsAt: "2026-12-11T16:30:00Z", EndsAt: "2026-12-13T06:30:00Z",
				RegistrationDeadline: "2026-12-10T18:29:00Z",
				PrizeTotal:           model.Ptr(int64(1620)), PrizeCurrency: "USD",
				Participants: model.Ptr(2559),
				TeamMin:      model.Ptr(1), TeamMax: model.Ptr(5),
				Themes: []string{"No Restrictions"},
			},
		},
		{
			id: "b6c18abf752947ea96e07c766da8b32e", // hacknorth: presencial na Índia
			want: model.Hackathon{
				Source: "devfolio", SourceID: "b6c18abf752947ea96e07c766da8b32e", Kind: model.KindHackathon,
				Name: "HackNorth: Polar Edition", URL: "https://hacknorth.devfolio.co/",
				Format: model.FormatInPerson, Location: "Chennai, Tamil Nadu, India", CountryCode: "IN",
				StartsAt: "2026-12-17T03:30:00Z", EndsAt: "2026-12-18T07:00:00Z",
				RegistrationDeadline: "2026-12-15T18:29:00Z",
				PrizeTotal:           model.Ptr(int64(1416)), PrizeCurrency: "USD",
				Participants: model.Ptr(84),
				TeamMin:      model.Ptr(1), TeamMax: model.Ptr(5),
				Themes: []string{"No Restrictions"},
			},
		},
		{
			id: "feaf6d51a5ba4774acf1ccaaa1d4b789", // innerve-11: prémio com decimais (2582.65)
			want: model.Hackathon{
				Source: "devfolio", SourceID: "feaf6d51a5ba4774acf1ccaaa1d4b789", Kind: model.KindHackathon,
				Name: "Innerve 11.0", URL: "https://innerve-11.devfolio.co/",
				Format: model.FormatInPerson, Location: "Pune, Maharashtra, India", CountryCode: "IN",
				StartsAt: "2027-01-29T04:30:00Z", EndsAt: "2027-01-30T04:30:00Z",
				RegistrationDeadline: "2026-12-30T18:29:00Z",
				PrizeTotal:           model.Ptr(int64(2583)), PrizeCurrency: "USD",
				Participants: model.Ptr(547),
				TeamMin:      model.Ptr(2), TeamMax: model.Ptr(4),
				Themes: []string{"No Restrictions"},
			},
		},
		{
			id: "16159aa9a84d4cddb42554fe5e48fa5a", // techacks05: {"INR":0}
			want: model.Hackathon{
				Source: "devfolio", SourceID: "16159aa9a84d4cddb42554fe5e48fa5a", Kind: model.KindHackathon,
				Name: "Techacks 5.0", URL: "https://techacks05.devfolio.co/",
				Format: model.FormatInPerson, Location: "Rajpura, Punjab, India", CountryCode: "IN",
				StartsAt: "2027-01-15T03:30:00Z", EndsAt: "2027-01-16T09:30:00Z",
				RegistrationDeadline: "2026-12-31T18:29:00Z",
				PrizeTotal:           model.Ptr(int64(0)), PrizeCurrency: "INR",
				Participants: model.Ptr(326),
				TeamMin:      model.Ptr(2), TeamMax: model.Ptr(4),
				Themes: []string{"AI", "HealthTech", "Hardware"},
			},
		},
	}
	s := New()
	for _, tt := range tests {
		t.Run(tt.id, func(t *testing.T) {
			r, ok := byID[tt.id]
			if !ok {
				t.Fatalf("%s não está nas fixtures", tt.id)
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
	for _, r := range listAll(t) {
		h, err := s.Normalize(r)
		if err != nil {
			t.Fatalf("%s: %v", r.SourceID, err)
		}
		sourcetest.MustValidate(t, h)
	}
}

func TestNormalizeVolatile(t *testing.T) {
	body := json.RawMessage(`{"uuid":"u1","name":"Hack X","slug":"hack-x","is_online":true}`)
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
	tests := []struct {
		name     string
		in       string
		amount   *int64
		currency string
	}{
		{"uma moeda", `{"USD":1620}`, model.Ptr(int64(1620)), "USD"},
		{"vazio", `{}`, nil, ""},
		{"zero", `{"INR":0}`, model.Ptr(int64(0)), "INR"},
		{"duas moedas com valor", `{"USD":500,"INR":40000}`, nil, ""},
		{"stablecoin de dólar soma-se aos USD", `{"USDC":5000,"USD":100}`, model.Ptr(int64(5100)), "USD"},
		{"só stablecoins", `{"USDT":250,"DAI":50}`, model.Ptr(int64(300)), "USD"},
		{"stablecoin e outra moeda: não se soma", `{"USDC":5000,"INR":40000}`, nil, ""},
		{"só cripto", `{"ETH":2}`, nil, ""},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			var agg map[string]json.Number
			if err := json.Unmarshal([]byte(tt.in), &agg); err != nil {
				t.Fatal(err)
			}
			amount, currency := prizeTotal(agg)
			if !reflect.DeepEqual(amount, tt.amount) || currency != tt.currency {
				t.Errorf("prizeTotal(%s) = %v %q; want %v %q", tt.in, deref(amount), currency, deref(tt.amount), tt.currency)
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

func deref(p *int64) any {
	if p == nil {
		return nil
	}
	return *p
}

// Garante que as fixtures não trazem dados pessoais (regra do lote).
func TestFixturesWithoutPersonalData(t *testing.T) {
	files, _ := filepath.Glob("testdata/*.json")
	for _, f := range files {
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		for _, k := range []string{`"participants_details"`, `"contact_email"`, `"first_name"`} {
			if strings.Contains(string(b), k) {
				t.Errorf("%s tem %s", f, k)
			}
		}
	}
}

func TestConfiguredSkipsDevfolioUnlessAsked(t *testing.T) {
	t.Setenv("RADAR_DEVFOLIO", "")
	if ok, why := New().Configured(); ok || why == "" {
		t.Errorf("Configured() = %v, %q; quero desligada com motivo (D78)", ok, why)
	}
	t.Setenv("RADAR_DEVFOLIO", "1")
	if ok, _ := New().Configured(); !ok {
		t.Error("com RADAR_DEVFOLIO=1 devia tentar")
	}
}
