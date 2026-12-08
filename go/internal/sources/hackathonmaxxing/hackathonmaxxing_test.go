package hackathonmaxxing

import (
	"context"
	"encoding/json"
	"reflect"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// As fixtures são respostas reais de /lisbon.json com limit=20 (8/12/2026),
// em duas páginas de 20 eventos. Só se trocaram dois nomes de oradores num
// resumo por "[nomes removidos]".
var routes = map[string]string{
	"/lisbon.json?limit=20":           "testdata/lisbon_p1.json",
	"/lisbon.json?limit=20&offset=20": "testdata/lisbon_p2.json",
}

var measuredAt = time.Date(2026, 12, 8, 14, 0, 0, 0, time.UTC)

func newTestSource(base string, maxPages int, now time.Time) *Source {
	return &Source{BaseURL: base, City: "lisbon", PageSize: 20, MaxPages: maxPages,
		Now: func() time.Time { return now }}
}

func TestList(t *testing.T) {
	tests := []struct {
		name     string
		maxPages int
		now      time.Time
		wantIDs  []string
		wantReqs int // robots.txt + páginas
	}{
		{
			name: "duas páginas, filtro de hackathons", maxPages: 5, now: measuredAt,
			wantIDs: []string{
				"luma:evt-RRzEFpkNEpHTnLY", // kind=hackathon
				"meetup:317314092",         // o mesmo evento, vindo do Meetup
				"luma:evt-qAg545PPVHpnlaH", // kind=event, mas o resumo diz "hackathon"
				"ethglobal:lisbon2027",
			},
			wantReqs: 3,
		},
		{
			name: "teto de páginas", maxPages: 1, now: measuredAt,
			wantIDs:  []string{"luma:evt-RRzEFpkNEpHTnLY", "meetup:317314092", "luma:evt-qAg545PPVHpnlaH"},
			wantReqs: 2,
		},
		{
			name: "os que já acabaram ficam de fora", maxPages: 5,
			now:      time.Date(2026, 12, 12, 0, 0, 0, 0, time.UTC),
			wantIDs:  []string{"luma:evt-qAg545PPVHpnlaH", "ethglobal:lisbon2027"},
			wantReqs: 3,
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			srv := sourcetest.Server(t, routes)
			c := sourcetest.Client()
			s := newTestSource(srv.URL, tt.maxPages, tt.now)
			raws, err := s.List(context.Background(), c)
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, r := range raws {
				ids = append(ids, r.SourceID)
			}
			if !reflect.DeepEqual(ids, tt.wantIDs) {
				t.Errorf("ids = %q\nwant %q", ids, tt.wantIDs)
			}
			if got := c.Stats().Requests; got != tt.wantReqs {
				t.Errorf("pedidos = %d, want %d", got, tt.wantReqs)
			}
			for _, r := range raws {
				var obj map[string]any
				if err := json.Unmarshal(r.Body, &obj); err != nil {
					t.Fatal(err)
				}
				for _, k := range volatile {
					if _, ok := obj[k]; ok {
						t.Errorf("%s: o Body ainda tem o campo volátil %q", r.SourceID, k)
					}
				}
			}
			// Os inscritos vão no Volatile; null na API quer dizer "não se sabe".
			wantVol := map[string]string{
				"luma:evt-RRzEFpkNEpHTnLY": `{"participants":11}`,
				"meetup:317314092":         `{"participants":33}`,
			}
			for _, r := range raws {
				if got := string(r.Volatile); got != wantVol[r.SourceID] {
					t.Errorf("%s: Volatile = %q, want %q", r.SourceID, got, wantVol[r.SourceID])
				}
			}
		})
	}
}

// empty.json é uma resposta real sem eventos (gravada com after=2031-01-01),
// servida aqui no URL normal para simular a API a devolver 0 eventos.
func TestListSemEventos(t *testing.T) {
	srv := sourcetest.Server(t, map[string]string{"/lisbon.json?limit=20": "testdata/empty.json"})
	_, err := newTestSource(srv.URL, 5, measuredAt).List(context.Background(), sourcetest.Client())
	if err == nil {
		t.Fatal("esperava erro: a API não devolveu eventos")
	}
}

func TestNormalize(t *testing.T) {
	byID := fixtureRaws(t)
	tests := []struct {
		id   string
		want model.Hackathon
	}{
		{"luma:evt-RRzEFpkNEpHTnLY", model.Hackathon{
			Source: "hackathonmaxxing", SourceID: "luma:evt-RRzEFpkNEpHTnLY", Kind: model.KindHackathon,
			Name:       "AI Hacking Lisbon: 2 Challenges. Win $15 Gift Cards!",
			URL:        "https://www.hackathonmaxxing.com/event/lisbon-dec10-ai-hacking",
			Organizers: []string{"AI Security Engineers"}, Format: model.FormatInPerson,
			Location: "Lisbon, Portugal", CountryCode: "PT", // sem country: vem do slug da cidade
			StartsAt: "2026-12-10T18:00:00Z", EndsAt: "2026-12-10T20:30:00Z", Themes: []string{},
			Participants: model.Ptr(11), // do Raw.Volatile
		}},
		{"meetup:317314092", model.Hackathon{
			Source: "hackathonmaxxing", SourceID: "meetup:317314092", Kind: model.KindHackathon,
			Name:       "AI Hacking Lisbon",
			URL:        "https://www.hackathonmaxxing.com/event/lisbon-dec10-ai-hacking-2",
			Organizers: []string{"AI Security Engineers - Lisbon, PT"}, Format: model.FormatInPerson,
			Location: "Lisbon", CountryCode: "PT",
			StartsAt: "2026-12-10T18:00:00Z", EndsAt: "2026-12-10T20:30:00Z", Themes: []string{},
			Participants: model.Ptr(33),
		}},
		{"luma:evt-qAg545PPVHpnlaH", model.Hackathon{
			Source: "hackathonmaxxing", SourceID: "luma:evt-qAg545PPVHpnlaH", Kind: model.KindHackathon,
			Name:       "Nova AI Night: Build & Break",
			URL:        "https://www.hackathonmaxxing.com/event/lisbon-dec14-nova-ai-2",
			Organizers: []string{"Nova SBE AI CLUB"}, Format: model.FormatInPerson,
			Location: "Carcavelos, Portugal", CountryCode: "PT",
			StartsAt: "2026-12-14T12:00:00Z", EndsAt: "2026-12-14T22:00:00Z", Themes: []string{},
		}},
		{"ethglobal:lisbon2027", model.Hackathon{
			Source: "hackathonmaxxing", SourceID: "ethglobal:lisbon2027", Kind: model.KindHackathon,
			Name:       "ETHGlobal Lisbon 2027",
			URL:        "https://www.hackathonmaxxing.com/event/lisbon-oct14-ethglobal-lisbon",
			Organizers: []string{"ETHGlobal"}, Format: model.FormatInPerson,
			Location: "Lisbon, Portugal", CountryCode: "PT",
			StartsAt: "2027-10-14T00:00:00Z", EndsAt: "2027-10-16T23:59:00Z", Themes: []string{"Web3"},
		}},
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
				t.Errorf("got  %+v\nwant %+v", got, tt.want)
			}
		})
	}
}

// TestNormalizeTodas passa todos os eventos das fixtures (também os que o
// filtro deixa de fora) pelo Normalize e pelo Validate.
func TestNormalizeTodas(t *testing.T) {
	byID := fixtureRaws(t)
	if len(byID) != 40 {
		t.Fatalf("eventos nas fixtures = %d, want 40", len(byID))
	}
	s := New()
	for _, r := range byID {
		h, err := s.Normalize(r)
		if err != nil {
			t.Fatalf("%s: %v", r.SourceID, err)
		}
		sourcetest.MustValidate(t, h)
	}
}

func TestFormat(t *testing.T) {
	tests := map[string]model.Format{
		"in-person": model.FormatInPerson, "hybrid": model.FormatHybrid,
		"online": model.FormatRemote, "": model.FormatUnknown, "outro": model.FormatUnknown,
	}
	for in, want := range tests {
		if got := format(in); got != want {
			t.Errorf("format(%q) = %q, want %q", in, got, want)
		}
	}
}

// fixtureRaws devolve todos os eventos das duas páginas, já sem campos voláteis.
func fixtureRaws(t *testing.T) map[string]sources.Raw {
	t.Helper()
	out := map[string]sources.Raw{}
	for _, f := range []string{"testdata/lisbon_p1.json", "testdata/lisbon_p2.json"} {
		var pg page
		if err := json.Unmarshal(sourcetest.ReadFile(t, f), &pg); err != nil {
			t.Fatal(err)
		}
		for _, raw := range pg.Events {
			var ev event
			if err := json.Unmarshal(raw, &ev); err != nil {
				t.Fatal(err)
			}
			r, err := toRaw(ev, raw)
			if err != nil {
				t.Fatal(err)
			}
			out[r.SourceID] = r
		}
	}
	return out
}
