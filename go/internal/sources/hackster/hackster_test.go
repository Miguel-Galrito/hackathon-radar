package hackster

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// Fixtures gravadas a 8/12/2026 com `radar fetch`:
//   - contests.html é a página real, só com o csrf-token substituído por
//     "removido";
//   - contest_*.html foram cortadas: ficam o banner do prémio, o separador
//     "Participants" e o JSON ContestBriefPage (o resto da página tem perfis
//     de utilizadores e não é lido).
var slugs = []string{
	"autodesk-university-2027-product", "infineon-boss-battle", "junkdrawer26",
	"sustain-the-system", "emotion-in-motion",
}

func server(t *testing.T, skip ...string) string {
	t.Helper()
	r := map[string]string{"/contests": filepath.Join("testdata", "contests.html")}
	for _, s := range slugs {
		if !slices.Contains(skip, s) {
			r["/contests/"+s] = filepath.Join("testdata", "contest_"+s+".html")
		}
	}
	return sourcetest.Server(t, r).URL
}

func TestList(t *testing.T) {
	tests := []struct {
		name    string
		now     time.Time
		wantIDs []string
	}{
		// Os 5 concursos "competition" estão ativos; os 3 "recent" (julgados)
		// e o sorteio ficam de fora.
		{"todos ativos", time.Date(2026, 12, 8, 14, 0, 0, 0, time.UTC), []string{"510", "516", "517", "519", "554"}},
		// Depois de 21/12/2026 08:00 UTC acaba o da Autodesk (510).
		{"um já acabou", time.Date(2026, 12, 22, 0, 0, 0, 0, time.UTC), []string{"516", "517", "519", "554"}},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			var skip []string
			if !tc.now.Before(time.Date(2026, 12, 21, 8, 0, 0, 0, time.UTC)) {
				// Não se pede a página de um concurso filtrado: sem fixture,
				// o servidor falharia o teste.
				skip = []string{"autodesk-university-2027-product"}
			}
			base := server(t, skip...)
			s := &Source{BaseURL: base, Now: func() time.Time { return tc.now }}
			raws, err := s.List(context.Background(), sourcetest.Client())
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, r := range raws {
				ids = append(ids, r.SourceID)
				if !strings.HasPrefix(r.URL, base+"/contests/") {
					t.Errorf("URL = %q", r.URL)
				}
				for _, vol := range []string{"imgix", "submissions", "twitter", "csrf", "participants"} {
					if strings.Contains(string(r.Body), vol) {
						t.Errorf("%s: Body tem %q", r.SourceID, vol)
					}
				}
				h, err := s.Normalize(r)
				if err != nil {
					t.Fatal(err)
				}
				sourcetest.MustValidate(t, h)
				if !strings.HasPrefix(string(r.Volatile), `{"participants":`) {
					t.Errorf("%s: Volatile = %s, quero os inscritos", r.SourceID, r.Volatile)
				}
				if h.PrizeTotal == nil || h.Participants == nil {
					t.Errorf("%s: sem prémio ou sem inscritos: %+v", r.SourceID, h)
				}
			}
			slices.Sort(ids)
			if !slices.Equal(ids, tc.wantIDs) {
				t.Errorf("ids = %v, quero %v", ids, tc.wantIDs)
			}
		})
	}
}

func TestNormalize(t *testing.T) {
	base := server(t)
	s := &Source{BaseURL: base, Now: func() time.Time { return time.Date(2026, 12, 8, 14, 0, 0, 0, time.UTC) }}
	raws, err := s.List(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	byID := map[string]sources.Raw{}
	for _, r := range raws {
		byID[r.SourceID] = r
	}
	tests := []model.Hackathon{
		{
			Source: "hackster", SourceID: "519", Kind: model.KindHackathon,
			Name: "Emotion in Motion", URL: base + "/contests/emotion-in-motion",
			Organizers:         []string{"Arduino", "Renesas"},
			StartsAt:           "2026-11-06T20:00:00Z",
			EndsAt:             "2027-06-28T06:59:00Z",
			SubmissionDeadline: "2027-06-28T06:59:00Z",
			PrizeTotal:         model.Ptr[int64](14000), PrizeCurrency: "USD",
			Participants: model.Ptr(528), SourceStatus: "IN_PROGRESS",
		},
		{
			// Sem patrocinadores; o nome do prémio em destaque vem com &amp;.
			Source: "hackster", SourceID: "554", Kind: model.KindHackathon,
			Name: "Junk Drawer Competition", URL: base + "/contests/junkdrawer26",
			StartsAt:           "2026-11-16T20:00:00Z",
			EndsAt:             "2027-01-11T07:59:00Z",
			SubmissionDeadline: "2027-01-11T07:59:00Z",
			PrizeTotal:         model.Ptr[int64](1000), PrizeCurrency: "USD",
			Participants: model.Ptr(134), SourceStatus: "IN_PROGRESS",
		},
	}
	for _, want := range tests {
		t.Run(want.SourceID, func(t *testing.T) {
			r, ok := byID[want.SourceID]
			if !ok {
				t.Fatalf("%s não veio no List", want.SourceID)
			}
			got, err := s.Normalize(r)
			if err != nil {
				t.Fatal(err)
			}
			sourcetest.MustValidate(t, got)
			gb, _ := json.Marshal(got)
			wb, _ := json.Marshal(want)
			if string(gb) != string(wb) {
				t.Errorf("Normalize:\n tenho %s\n quero %s", gb, wb)
			}
			var b body
			if err := json.Unmarshal(r.Body, &b); err != nil {
				t.Fatal(err)
			}
			if want.SourceID == "554" && b.TopPrizeName != "Game & Fame" {
				t.Errorf("top_prize_name = %q, quero sem entidades HTML", b.TopPrizeName)
			}
		})
	}
}

// Uma página de concurso em falta (404) tira só esse concurso. O
// sourcetest.Server trata um pedido sem fixture como erro do teste; como aqui
// o 404 é o que se quer simular, este teste usa um servidor próprio.
func TestListDetailFails(t *testing.T) {
	const missing = "/contests/junkdrawer26"
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.URL.Path == "/contests":
			http.ServeFile(w, r, filepath.Join("testdata", "contests.html"))
		case strings.HasPrefix(r.URL.Path, "/contests/") && r.URL.Path != missing:
			http.ServeFile(w, r, filepath.Join("testdata", "contest_"+strings.TrimPrefix(r.URL.Path, "/contests/")+".html"))
		default:
			if r.URL.Path != "/robots.txt" && r.URL.Path != missing {
				t.Errorf("pedido inesperado: %s", r.URL.RequestURI())
			}
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()
	s := &Source{BaseURL: srv.URL, Now: func() time.Time { return time.Date(2026, 12, 8, 14, 0, 0, 0, time.UTC) }}
	raws, err := s.List(context.Background(), sourcetest.Client())
	var pe *sources.PartialError
	if !errors.As(err, &pe) || pe.Failed != 1 {
		t.Fatalf("err = %v, quero um *sources.PartialError com 1 falha", err)
	}
	if len(raws) != 4 {
		t.Fatalf("%d concursos, quero 4", len(raws))
	}
	for _, r := range raws {
		if r.SourceID == "554" {
			t.Error("o concurso sem página não devia vir")
		}
	}
}
