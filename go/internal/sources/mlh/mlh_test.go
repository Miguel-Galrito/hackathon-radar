package mlh

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// As fixtures são páginas reais de 8 dez 2026, gravadas com `radar fetch`:
//   - season2027_p{1,2,3}.html: a temporada 2027 (24 + 24 + 2 eventos futuros;
//     a p3 tem nextPage null);
//   - season2026_p1.html: a temporada 2026, já sem eventos futuros.
//
// Foram cortadas: de cada página (~250 KB) fica só o <script data-page="app">
// com o JSON do Inertia, tal e qual, dentro de um HTML mínimo.

var dec2026 = func() time.Time { return time.Date(2026, 12, 8, 12, 0, 0, 0, time.UTC) }

var fixtureRoutes = map[string]string{
	"/seasons/2026/events":                 "testdata/season2026_p1.html",
	"/seasons/2027/events":                 "testdata/season2027_p1.html",
	"/seasons/2027/events?upcoming_page=2": "testdata/season2027_p2.html",
	"/seasons/2027/events?upcoming_page=3": "testdata/season2027_p3.html",
}

func newTestSource(t *testing.T, maxPages int) *Source {
	t.Helper()
	srv := sourcetest.Server(t, fixtureRoutes)
	s := New()
	s.BaseURL, s.MaxPages, s.Now = srv.URL, maxPages, dec2026
	return s
}

func TestList(t *testing.T) {
	tests := []struct {
		name      string
		maxPages  int
		wantItems int
		wantReqs  int // sem o robots.txt
	}{
		// 2026: 1 página vazia; 2027: 3 páginas.
		{name: "todas as páginas", maxPages: 10, wantItems: 50, wantReqs: 4},
		{name: "teto de páginas", maxPages: 2, wantItems: 48, wantReqs: 3},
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
			if got := c.Stats().Requests; got != tt.wantReqs+1 {
				t.Errorf("pedidos = %d, want %d", got, tt.wantReqs+1)
			}
			seen := map[string]bool{}
			for _, r := range raws {
				if seen[r.SourceID] {
					t.Errorf("id repetido %s", r.SourceID)
				}
				seen[r.SourceID] = true
				for _, k := range []string{`"distance"`, `"backgroundUrl"`, `"logoUrl"`} {
					if strings.Contains(string(r.Body), k) {
						t.Errorf("%s: o Body tem o campo volátil %s", r.SourceID, k)
					}
				}
			}
		})
	}
}

// fileServer serve os ficheiros de routes e dá 404 a tudo o resto (o
// sourcetest.Server falharia o teste num pedido sem fixture).
func fileServer(t *testing.T, routes map[string]string) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f, ok := routes[r.URL.RequestURI()]
		if !ok {
			http.NotFound(w, r)
			return
		}
		b, err := os.ReadFile(f)
		if err != nil {
			t.Error(err)
		}
		_, _ = w.Write(b)
	}))
	t.Cleanup(srv.Close)
	return srv
}

func TestListMissingSeason(t *testing.T) {
	mar2027 := func() time.Time { return time.Date(2027, 3, 1, 0, 0, 0, 0, time.UTC) }
	tests := []struct {
		name      string
		routes    map[string]string
		wantItems int
		wantErr   bool
	}{
		{
			// A temporada 2028 ainda não existe: não é erro.
			name:      "seguinte por publicar",
			routes:    map[string]string{"/seasons/2027/events": "testdata/season2027_p3.html"},
			wantItems: 2,
		},
		{name: "nenhuma temporada", routes: map[string]string{}, wantErr: true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			s := New()
			s.BaseURL, s.Now = fileServer(t, tt.routes).URL, mar2027
			raws, err := s.List(context.Background(), sourcetest.Client())
			if (err != nil) != tt.wantErr {
				t.Fatalf("err = %v, wantErr %v", err, tt.wantErr)
			}
			if len(raws) != tt.wantItems {
				t.Errorf("itens = %d, want %d", len(raws), tt.wantItems)
			}
		})
	}
}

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
	tests := []struct {
		id   string
		want model.Hackathon
	}{
		{
			id: "01a1eb17-3f68-91c9-50ae-d0c0402dbc6e", // Hack Canada 2027
			want: model.Hackathon{
				Source: "mlh", SourceID: "01a1eb17-3f68-91c9-50ae-d0c0402dbc6e", Kind: model.KindHackathon,
				Name: "Hack Canada 2027", URL: "https://hackcanada.org",
				Format: model.FormatInPerson, Location: "Toronto, Ontario", CountryCode: "CA",
				StartsAt: "2027-01-08T22:00:00Z", EndsAt: "2027-01-10T22:00:00Z",
				Themes: []string{"Hardware"}, SourceStatus: "pending",
			},
		},
		{
			id: "01a19e3c-786a-47c1-3cc5-c28a9a8c4429", // HackBI X: só ensino secundário
			want: model.Hackathon{
				Source: "mlh", SourceID: "01a19e3c-786a-47c1-3cc5-c28a9a8c4429", Kind: model.KindHackathon,
				Name: "HackBI X", URL: "https://hackbi.org/",
				Format: model.FormatInPerson, Location: "Alexandria, Virginia", CountryCode: "US",
				StartsAt: "2027-01-16T14:00:00Z", EndsAt: "2027-01-17T16:30:00Z",
				Eligibility: "High School Students Only", SourceStatus: "pending",
			},
		},
		{
			id: "01a233ae-6e4a-c3b4-6ba8-07f304ed628b", // LeedsHack 2027 (EMEA)
			want: model.Hackathon{
				Source: "mlh", SourceID: "01a233ae-6e4a-c3b4-6ba8-07f304ed628b", Kind: model.KindHackathon,
				Name: "LeedsHack 2027", URL: "https://leedshack.com/",
				Format: model.FormatInPerson, Location: "Leeds, West Yorkshire", CountryCode: "GB",
				StartsAt: "2027-01-30T15:00:00Z", EndsAt: "2027-01-31T22:30:00Z",
				SourceStatus: "pending",
			},
		},
		{
			id: "019f05ae-0ce1-0a7a-a677-8325eefc77d9", // WEHack: duas restrições
			want: model.Hackathon{
				Source: "mlh", SourceID: "019f05ae-0ce1-0a7a-a677-8325eefc77d9", Kind: model.KindHackathon,
				Name: "WEHack", URL: "https://www.wehackutd.com/",
				Format: model.FormatInPerson, Location: "Richardson, TX", CountryCode: "US",
				StartsAt: "2027-04-10T01:11:11Z", EndsAt: "2027-04-11T23:59:59Z",
				Eligibility:  "Women Only; Underrepresented genders in tech",
				SourceStatus: "pending",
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

func TestEventURL(t *testing.T) {
	site := "https://hackcanada.org"
	bad := "hackcanada.org"
	tests := []struct {
		website *string
		want    string
	}{
		{&site, "https://hackcanada.org"},
		{nil, "https://www.mlh.com/events/hack-canada-2027"},
		{&bad, "https://www.mlh.com/events/hack-canada-2027"},
	}
	for _, tt := range tests {
		if got := eventURL(tt.website, "hack-canada-2027"); got != tt.want {
			t.Errorf("eventURL = %q, want %q", got, tt.want)
		}
	}
}

func listAll(t *testing.T) []sources.Raw {
	t.Helper()
	raws, err := newTestSource(t, 10).List(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	return raws
}

func dump(h model.Hackathon) string {
	b, _ := json.Marshal(h)
	return string(b)
}
