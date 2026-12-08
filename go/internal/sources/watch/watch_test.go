package watch

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// Fixtures gravadas a 8/12/2026 com `radar fetch`. Cortes:
//   - em todas, os emails foram trocados por removido@example.invalid;
//   - actinspace.html: tirei o script window.__PRELOADED_STATE__ (tinha um
//     email pessoal); o <main> está intacto;
//   - hackupc.html: só o <head> (o bloco é o <title>).
//
// A NASA Space Apps não tem fixture: o TLS falhou na gravação (ver doc.go).
var fixtures = map[string]string{
	"cassini":          "cassini.html",
	"actinspace":       "actinspace.html",
	"junction":         "junction_events.json",
	"junctionx-lisbon": "junctionx_lisbon_news.html",
	"hackupc":          "hackupc.html",
}

func page(t *testing.T, key string) Page {
	t.Helper()
	for _, p := range DefaultPages() {
		if p.Key == key {
			return p
		}
	}
	t.Fatalf("página %q não existe", key)
	return Page{}
}

func TestBlocks(t *testing.T) {
	tests := []struct {
		key     string
		want    []string
		notWant []string
	}{
		{"cassini", []string{"Registrations are now open for the 12th CASSINI Hackathon!", "27-29 November 2026", "Organised by: Ultrahack Espoo, Finland"}, []string{"Cookie", "@"}},
		{"actinspace", []string{"Preparations for the 2028 edition are in full swing", "from January 28 to 29"}, []string{"__PRELOADED_STATE__", "@"}},
		{"junction", []string{"Junction 2027 Pre-registration (junction2027-prere)", "local Helsinki", "início -"}, []string{"created_at", "display_priority"}},
		{"junctionx-lisbon", []string{"Registrations open for JunctionX Lisbon 2026", "No Other Choice wins JunctionX Lisbon 2026"}, []string{"Skip to content", "@"}},
		{"hackupc", []string{"HackUPC 2026 | April 24-26 | Student hackathon in Barcelona"}, []string{"2024"}},
	}
	for _, tc := range tests {
		t.Run(tc.key, func(t *testing.T) {
			p := page(t, tc.key)
			b := sourcetest.ReadFile(t, filepath.Join("testdata", fixtures[tc.key]))
			got, err := p.Block(b)
			if err != nil {
				t.Fatal(err)
			}
			got = Stabilize(got)
			for _, w := range tc.want {
				if !strings.Contains(got, w) {
					t.Errorf("falta %q no bloco:\n%.600s", w, got)
				}
			}
			for _, w := range tc.notWant {
				if strings.Contains(got, w) {
					t.Errorf("o bloco não devia ter %q", w)
				}
			}
			// O mesmo HTML dá sempre o mesmo bloco.
			again, _ := p.Block(b)
			if Stabilize(again) != got {
				t.Error("o bloco não é determinístico")
			}
		})
	}
}

func TestStabilize(t *testing.T) {
	tests := []struct{ in, want string }{
		{"Edição 2027 — atualizado há 3 dias", "Edição 2027 —"},
		{"News (updated 5 hours ago) Registrations open", "News ( ) Registrations open"},
		{"Only 12 days left to register", "Only to register"},
		{"Contacto: someone@example.org.", "Contacto: ."},
		{"token a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8 fim", "token fim"},
		{"  Registrations   are\n open  ", "Registrations are open"},
		{"27-29 November 2026, 1700 participants", "27-29 November 2026, 1700 participants"},
	}
	for _, tc := range tests {
		if got := Stabilize(tc.in); got != tc.want {
			t.Errorf("Stabilize(%q) = %q, quero %q", tc.in, got, tc.want)
		}
	}
}

// servers põe cada página no seu servidor de teste (várias têm o caminho /).
func servers(t *testing.T) []Page {
	t.Helper()
	var pages []Page
	for _, p := range DefaultPages() {
		f, ok := fixtures[p.Key]
		if !ok {
			continue
		}
		u, err := url.Parse(p.URL)
		if err != nil {
			t.Fatal(err)
		}
		srv := sourcetest.Server(t, map[string]string{u.RequestURI(): filepath.Join("testdata", f)})
		p.URL = srv.URL + u.RequestURI()
		if p.Link != "" {
			p.Link = srv.URL + "/"
		}
		pages = append(pages, p)
	}
	return pages
}

// deadPage é uma página num servidor já fechado: falha na rede, como a NASA
// com o TLS.
func deadPage(t *testing.T) Page {
	t.Helper()
	srv := httptest.NewServer(http.NotFoundHandler())
	srv.Close()
	p := page(t, "nasa-space-apps")
	p.URL = srv.URL + "/"
	return p
}

func TestList(t *testing.T) {
	tests := []struct {
		name    string
		pages   func(t *testing.T) []Page
		want    int
		wantErr bool
		partial int // falhas esperadas num *sources.PartialError
	}{
		{"todas respondem", servers, 5, false, 0},
		{"uma falha, as outras continuam", func(t *testing.T) []Page { return append(servers(t), deadPage(t)) }, 5, true, 1},
		{"falham todas", func(t *testing.T) []Page { return []Page{deadPage(t), deadPage(t)} }, 0, true, 0},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			s := &Source{Pages: tc.pages(t)}
			raws, err := s.List(context.Background(), sourcetest.Client())
			if (err != nil) != tc.wantErr {
				t.Fatalf("err = %v, quero erro: %v", err, tc.wantErr)
			}
			var pe *sources.PartialError
			switch {
			case errors.As(err, &pe):
				if pe.Failed != tc.partial {
					t.Fatalf("PartialError com %d falhas, quero %d", pe.Failed, tc.partial)
				}
			case tc.partial > 0:
				t.Fatalf("err = %v, quero um *sources.PartialError", err)
			}
			if len(raws) != tc.want {
				t.Fatalf("%d itens, quero %d", len(raws), tc.want)
			}
			for _, r := range raws {
				h, err := s.Normalize(r)
				if err != nil {
					t.Fatal(err)
				}
				sourcetest.MustValidate(t, h)
				if h.Kind != model.KindWatch || h.SourceID != r.SourceID || h.Name == "" {
					t.Errorf("%s: %+v", r.SourceID, h)
				}
				if !strings.Contains(string(r.Body), `"url":`) || !strings.Contains(string(r.Body), `"text":`) {
					t.Errorf("%s: Body sem url/text: %s", r.SourceID, r.Body)
				}
			}
		})
	}
}

func TestNormalizeUnknown(t *testing.T) {
	if _, err := New().Normalize(sources.Raw{SourceID: "nao-existe", URL: "https://example.org/", Body: []byte(`{"url":"https://example.org/","text":"x"}`)}); err == nil {
		t.Error("uma chave desconhecida devia dar erro")
	}
}

func TestKeysUnique(t *testing.T) {
	seen := map[string]bool{}
	for _, p := range DefaultPages() {
		if seen[p.Key] {
			t.Errorf("chave repetida %q", p.Key)
		}
		seen[p.Key] = true
		if p.Name == "" || p.Block == nil || !strings.HasPrefix(p.URL, "https://") {
			t.Errorf("página incompleta: %+v", p)
		}
	}
}
