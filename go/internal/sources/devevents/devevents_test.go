package devevents

import (
	"context"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// Fixtures (12/12/2026): as páginas reais 1, 2 e 3 de /hackathons, só com os
// blocos JSON-LD (31, 17 e 1 nós). O 1.º nó de cada página é o anúncio
// "The Principal Dev – Masterclass for Tech Leads", que não é um hackathon.
var routes = map[string]string{
	"/hackathons":        "testdata/hackathons_p1.html",
	"/hackathons?page=2": "testdata/hackathons_p2.html",
	"/hackathons?page=3": "testdata/hackathons_p3.html",
}

func TestList(t *testing.T) {
	srv := sourcetest.Server(t, routes)
	c := sourcetest.Client()
	s := &Source{BaseURL: srv.URL, MaxPages: 6,
		Now: func() time.Time { return time.Date(2026, 12, 12, 12, 0, 0, 0, time.UTC) }}
	raws, err := s.List(context.Background(), c)
	if err != nil {
		t.Fatal(err)
	}
	// 30 na página 1 + 16 na 2; a 3 não traz nenhum novo e a paginação pára.
	if len(raws) != 46 {
		t.Fatalf("itens = %d, want 46", len(raws))
	}
	if got := c.Stats().Requests; got != 1+3 {
		t.Errorf("pedidos = %d, want 4 (robots + 3 páginas)", got)
	}
	if raws[0].SourceID != "grain-zap-global-innovation-challenge-2026-4xlavo1f" ||
		raws[len(raws)-1].SourceID != "hack-xplore-2027-yu5evoic" {
		t.Errorf("primeiro %s, último %s", raws[0].SourceID, raws[len(raws)-1].SourceID)
	}
	byID := map[string]sources.Raw{}
	for _, r := range raws {
		if _, dup := byID[r.SourceID]; dup {
			t.Errorf("repetido: %s", r.SourceID)
		}
		byID[r.SourceID] = r
	}
	tests := []struct {
		id      string
		want    model.Hackathon
		wantOrg bool
	}{
		{
			id: "anthropic-x-microsoft-x-durable-intelligence-jcwdmlgo",
			want: model.Hackathon{
				Source: sourceName, SourceID: "anthropic-x-microsoft-x-durable-intelligence-jcwdmlgo",
				Kind: model.KindHackathon, Name: "Anthropic x Microsoft x Durable Intelligence",
				URL:    "https://dev.events/conferences/anthropic-x-microsoft-x-durable-intelligence-jcwdmlgo",
				Format: model.FormatInPerson, Location: "Mountain View, United States", CountryCode: "US",
				StartsAt: "2026-12-12", EndsAt: "2026-12-12",
			},
		},
		{
			id: "grain-zap-global-innovation-challenge-2026-4xlavo1f",
			want: model.Hackathon{
				Source: sourceName, SourceID: "grain-zap-global-innovation-challenge-2026-4xlavo1f",
				Kind: model.KindHackathon, Name: "GrainZap Global Innovation Challenge 2026",
				URL:      "https://dev.events/conferences/grain-zap-global-innovation-challenge-2026-4xlavo1f",
				Format:   model.FormatRemote,
				StartsAt: "2026-12-12", EndsAt: "2026-12-12",
			},
		},
	}
	for _, tt := range tests {
		t.Run(tt.id, func(t *testing.T) {
			h, err := s.Normalize(byID[tt.id])
			if err != nil {
				t.Fatal(err)
			}
			// O organizador igual ao nome do evento não conta.
			if len(h.Organizers) != 0 {
				t.Errorf("organizers = %q", h.Organizers)
			}
			h.Organizers = nil
			if h.Source != tt.want.Source || h.SourceID != tt.want.SourceID || h.Name != tt.want.Name ||
				h.URL != tt.want.URL || h.Format != tt.want.Format || h.Location != tt.want.Location ||
				h.CountryCode != tt.want.CountryCode || h.StartsAt != tt.want.StartsAt || h.EndsAt != tt.want.EndsAt {
				t.Errorf("got  %+v\nwant %+v", h, tt.want)
			}
		})
	}
}

func TestEndedUsesWholeDay(t *testing.T) {
	it := item{StartDate: "2026-12-12T00:00:00.000+00:00", EndDate: "2026-12-12T00:00:00.000+00:00"}
	if ended(it, time.Date(2026, 12, 12, 23, 0, 0, 0, time.UTC)) {
		t.Error("no próprio dia ainda não acabou")
	}
	if !ended(it, time.Date(2026, 12, 13, 1, 0, 0, 0, time.UTC)) {
		t.Error("no dia seguinte já acabou")
	}
}
