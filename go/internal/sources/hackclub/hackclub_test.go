package hackclub

import (
	"context"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// testdata/upcoming.json é a resposta real de 8 dez 2026 (14 eventos),
// gravada com `radar fetch`, tal e qual (16 KB, sem dados pessoais).

func newTestSource(t *testing.T) *Source {
	t.Helper()
	srv := sourcetest.Server(t, map[string]string{"/api/events/upcoming/": "testdata/upcoming.json"})
	return &Source{URL: srv.URL + "/api/events/upcoming/"}
}

func TestList(t *testing.T) {
	c := sourcetest.Client()
	raws, err := newTestSource(t).List(context.Background(), c)
	if err != nil {
		t.Fatal(err)
	}
	if len(raws) != 14 {
		t.Fatalf("itens = %d, want 14", len(raws))
	}
	if got := c.Stats().Requests; got != 2 { // robots.txt + a lista
		t.Errorf("pedidos = %d, want 2", got)
	}
	seen := map[string]bool{}
	for _, r := range raws {
		if seen[r.SourceID] {
			t.Errorf("id repetido %s", r.SourceID)
		}
		seen[r.SourceID] = true
		if !strings.HasPrefix(r.URL, "https://") {
			t.Errorf("%s: url %q", r.SourceID, r.URL)
		}
		for _, k := range []string{`"logo"`, `"banner"`} {
			if strings.Contains(string(r.Body), k) {
				t.Errorf("%s: o Body tem o campo volátil %s", r.SourceID, k)
			}
		}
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
			id: "pMkIJX", // online
			want: model.Hackathon{
				Source: "hackclub", SourceID: "pMkIJX", Kind: model.KindHackathon,
				Name: "Syntax Hacks 2026", URL: "https://www.syntaxhacks.org",
				Format:   model.FormatRemote,
				StartsAt: "2026-12-14T05:00:00Z", EndsAt: "2027-01-17T22:00:00Z",
				Eligibility: "high school",
			},
		},
		{
			id: "pmyIlv", // presencial nos EUA
			want: model.Hackathon{
				Source: "hackclub", SourceID: "pmyIlv", Kind: model.KindHackathon,
				Name: "Earth Hacks 2027", URL: "https://earthhacks.dev",
				Format: model.FormatInPerson, Location: "San Francisco, California, United States", CountryCode: "US",
				StartsAt: "2027-01-23T17:00:00Z", EndsAt: "2027-01-24T05:30:00Z",
				Eligibility: "high school",
			},
		},
		{
			id: "01xIOo", // nomes com acentos
			want: model.Hackathon{
				Source: "hackclub", SourceID: "01xIOo", Kind: model.KindHackathon,
				Name: "checkpoint journeys — hanoi", URL: "https://hanoi.checkpointhacks.org/",
				Format: model.FormatInPerson, Location: "Hà Đông, Hà Nội, Vietnam", CountryCode: "VN",
				StartsAt: "2027-03-20T02:00:00Z", EndsAt: "2027-03-20T11:00:00Z",
				Eligibility: "high school",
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

func TestFormat(t *testing.T) {
	tests := []struct {
		body string
		want model.Format
	}{
		{`{"id":"a","name":"x","website":"https://x","virtual":true,"hybrid":false}`, model.FormatRemote},
		{`{"id":"a","name":"x","website":"https://x","virtual":false,"hybrid":true}`, model.FormatHybrid},
		{`{"id":"a","name":"x","website":"https://x","virtual":true,"hybrid":true}`, model.FormatHybrid},
		{`{"id":"a","name":"x","website":"https://x","virtual":false,"hybrid":false}`, model.FormatInPerson},
	}
	for _, tt := range tests {
		h, err := New().Normalize(sources.Raw{Body: json.RawMessage(tt.body)})
		if err != nil {
			t.Fatal(err)
		}
		if h.Format != tt.want {
			t.Errorf("%s: format = %q, want %q", tt.body, h.Format, tt.want)
		}
	}
}

func listAll(t *testing.T) []sources.Raw {
	t.Helper()
	raws, err := newTestSource(t).List(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	return raws
}

func dump(h model.Hackathon) string {
	b, _ := json.Marshal(h)
	return string(b)
}
