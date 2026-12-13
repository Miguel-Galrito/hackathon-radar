package kaggle

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// As fixtures (testdata/list_p*.json) são as respostas reais de
// /api/v1/competitions/list?group=general&sortBy=latestDeadline, gravadas a
// 13/12/2026 com a chave do Miguel. Foram cortadas antes de entrar no git: sem
// as descrições (da competição e das tags) e sem os campos da conta
// (userHasEntered, userRank) nem a miniatura, porque os termos do Kaggle não
// deixam republicar o conteúdo (D59). O resto é o JSON tal como veio.
var fixedNow = time.Date(2026, 12, 13, 13, 0, 0, 0, time.UTC)

func listRoutes(pages ...int) map[string]string {
	r := map[string]string{}
	for _, n := range pages {
		uri := "/competitions/list?group=general&page=" + strconv.Itoa(n) + "&sortBy=latestDeadline"
		r[uri] = filepath.Join("testdata", "list_p"+strconv.Itoa(n)+".json")
	}
	return r
}

func newTestSource(base string, now time.Time) *Source {
	return &Source{
		APIURL: base, SiteURL: "https://www.kaggle.com", MaxPages: 10,
		Creds: func() (Credentials, error) { return Credentials{Token: "t"}, nil },
		Now:   func() time.Time { return now },
	}
}

func TestList(t *testing.T) {
	tests := []struct {
		name  string
		now   time.Time
		pages []int // as páginas que o servidor tem; um pedido a outra falha o teste
		want  []string
	}{
		{
			// 22 abertas (20 + 2); as 11 Getting Started saem. A página 2 ainda
			// tem abertas, por isso pede a 3, que vem vazia.
			name: "13 dez: tira as Getting Started", now: fixedNow, pages: []int{1, 2, 3},
			want: []string{
				"squares-in-squares", "generalist-gaming-agent",
				"5-day-ai-evaluation-intensive-course-with-google", "santa-2026",
				"google-verifiable-quantum-circuit-compilation", "name-that-llm",
				"the-pokemon-company-ptcg-ai-battle-challenge-playground",
				"nfl-big-data-bowl-2027", "physical-engineerings-last-exam",
				"playground-series-s6e12", "enveda-CASMI26-molecule-id-mass-spectra",
			},
		},
		{
			// A 10 jan as duas da página 2 já fecharam: pára aí, sem pedir a 3.
			name: "10 jan: pára na página sem abertas", now: time.Date(2027, 1, 10, 0, 0, 0, 0, time.UTC),
			pages: []int{1, 2},
			want: []string{
				"squares-in-squares", "generalist-gaming-agent",
				"5-day-ai-evaluation-intensive-course-with-google", "santa-2026",
				"google-verifiable-quantum-circuit-compilation", "name-that-llm",
			},
		},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			srv := sourcetest.Server(t, listRoutes(tc.pages...))
			s := newTestSource(srv.URL, tc.now)
			raws, err := s.List(context.Background(), sourcetest.Client())
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, r := range raws {
				ids = append(ids, r.SourceID)
				for _, bad := range []string{`"teamCount"`, `"teams"`, `"userRank"`, `"description"`} {
					if strings.Contains(string(r.Body), bad) {
						t.Errorf("%s: o Body tem %s", r.SourceID, bad)
					}
				}
				if !strings.HasPrefix(string(r.Volatile), `{"teams":`) {
					t.Errorf("%s: Volatile = %s, quero as equipas", r.SourceID, r.Volatile)
				}
				h, err := s.Normalize(r)
				if err != nil {
					t.Fatalf("%s: %v", r.SourceID, err)
				}
				sourcetest.MustValidate(t, h)
			}
			if !slices.Equal(ids, tc.want) {
				t.Errorf("ids = %v\nquero %v", ids, tc.want)
			}
		})
	}
}

// TestNormalizeFixtures confere o Normalize sobre itens reais.
func TestNormalizeFixtures(t *testing.T) {
	srv := sourcetest.Server(t, listRoutes(1, 2, 3))
	s := newTestSource(srv.URL, fixedNow)
	raws, err := s.List(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	byID := map[string]model.Hackathon{}
	for _, r := range raws {
		h, err := s.Normalize(r)
		if err != nil {
			t.Fatal(err)
		}
		byID[h.SourceID] = h
	}
	type want struct {
		prize          *int64
		cur            string
		teams, teamMax int
		orgs           []string
		starts, ends   string
		themes         []string
	}
	tests := map[string]want{
		// "400,000 Usd": o código em minúsculas também é moeda.
		"physical-engineerings-last-exam": {prize: model.Ptr(int64(400_000)), cur: "USD", teams: 257, teamMax: 5,
			orgs: []string{"Google"}, starts: "2026-11-09T19:19:06Z", ends: "2027-01-05T23:59:59Z",
			themes: []string{"Featured", "engineering", "nlp", "model comparison", "agentic"}},
		// Prazo com milissegundos.
		"name-that-llm": {prize: model.Ptr(int64(50_000)), cur: "USD", teams: 9346, teamMax: 5,
			orgs: []string{"Kaggle"}, starts: "2026-10-14T13:15:00Z", ends: "2027-01-14T23:59:00Z",
			themes: []string{"Featured", "classification", "balanced accuracy score"}},
		// "3 Swag" tem um número, mas não é dinheiro.
		"playground-series-s6e12": {teams: 1654, teamMax: 3, orgs: []string{"Kaggle"},
			starts: "2026-12-01T00:00:00Z", ends: "2026-12-31T23:59:00Z",
			themes: []string{"Playground", "beginner", "tabular", "roc auc score"}},
		// "Kudos" e 0 equipas (acabou de abrir).
		"5-day-ai-evaluation-intensive-course-with-google": {teams: 0, teamMax: 1, orgs: []string{"Google"},
			starts: "2026-12-07T16:15:28Z", ends: "2027-01-29T12:59:59Z",
			themes: []string{"Featured", "learn", "evaluation"}},
	}
	for id, w := range tests {
		t.Run(id, func(t *testing.T) {
			h, ok := byID[id]
			if !ok {
				t.Fatalf("%s não saiu do List", id)
			}
			if h.Kind != model.KindMLCompetition || h.Format != model.FormatRemote || h.SourceStatus != "open" {
				t.Errorf("kind/format/status = %s/%s/%s", h.Kind, h.Format, h.SourceStatus)
			}
			if !equalPtr(h.PrizeTotal, w.prize) || h.PrizeCurrency != w.cur {
				t.Errorf("prémio = %v %q, quero %v %q", deref(h.PrizeTotal), h.PrizeCurrency, deref(w.prize), w.cur)
			}
			if h.Participants == nil || *h.Participants != w.teams || h.TeamMax == nil || *h.TeamMax != w.teamMax {
				t.Errorf("equipas/team_max = %v/%v", h.Participants, h.TeamMax)
			}
			if !slices.Equal(h.Organizers, w.orgs) || !slices.Equal(h.Themes, w.themes) {
				t.Errorf("orgs = %v, temas = %v", h.Organizers, h.Themes)
			}
			if h.StartsAt != w.starts || h.EndsAt != w.ends || h.SubmissionDeadline != w.ends {
				t.Errorf("datas = %s / %s / %s", h.StartsAt, h.EndsAt, h.SubmissionDeadline)
			}
			if h.RegistrationDeadline != "" {
				t.Errorf("registration_deadline = %s, quero vazio (a API não o dá)", h.RegistrationDeadline)
			}
			if want := "https://www.kaggle.com/competitions/" + id; h.URL != want {
				t.Errorf("URL = %s", h.URL)
			}
		})
	}
}

func equalPtr(a, b *int64) bool { return (a == nil && b == nil) || (a != nil && b != nil && *a == *b) }

func deref(p *int64) any {
	if p == nil {
		return nil
	}
	return *p
}

func clearEnv(t *testing.T) {
	t.Helper()
	for _, k := range []string{"KAGGLE_API_TOKEN", "KAGGLE_USERNAME", "KAGGLE_KEY"} {
		t.Setenv(k, "")
	}
	t.Setenv("KAGGLE_CONFIG_DIR", t.TempDir()) // vazio: sem kaggle.json
}

func TestEnvCredentials(t *testing.T) {
	tests := []struct {
		name    string
		env     map[string]string
		json    string // conteúdo do kaggle.json ("" = não existe)
		token   string // conteúdo do access_token ("" = não existe)
		want    Credentials
		wantErr error
	}{
		{name: "sem nada", wantErr: ErrNoCredentials},
		{name: "token novo", env: map[string]string{"KAGGLE_API_TOKEN": " KGAT_x "},
			want: Credentials{Token: "KGAT_x"}},
		{name: "par no ambiente", env: map[string]string{"KAGGLE_USERNAME": "u", "KAGGLE_KEY": "k"},
			want: Credentials{Username: "u", Key: "k"}},
		{name: "só o utilizador não chega", env: map[string]string{"KAGGLE_USERNAME": "u"},
			wantErr: ErrNoCredentials},
		{name: "kaggle.json", json: `{"username":"u","key":"k"}`,
			want: Credentials{Username: "u", Key: "k"}},
		{name: "o token ganha ao ficheiro", env: map[string]string{"KAGGLE_API_TOKEN": "t"},
			json: `{"username":"u","key":"k"}`, want: Credentials{Token: "t"}},
		{name: "access_token", token: "KGAT_f\n", want: Credentials{Token: "KGAT_f"}},
		{name: "access_token com BOM e CRLF", token: "\ufeffKGAT_f\r\n", want: Credentials{Token: "KGAT_f"}},
		{name: "access_token ganha ao kaggle.json", token: "KGAT_f",
			json: `{"username":"u","key":"k"}`, want: Credentials{Token: "KGAT_f"}},
		{name: "access_token vazio cai no kaggle.json", token: "  \n",
			json: `{"username":"u","key":"k"}`, want: Credentials{Username: "u", Key: "k"}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			clearEnv(t)
			for k, v := range tt.env {
				t.Setenv(k, v)
			}
			dir := t.TempDir()
			t.Setenv("KAGGLE_CONFIG_DIR", dir)
			for file, body := range map[string]string{"kaggle.json": tt.json, "access_token": tt.token} {
				if body == "" {
					continue
				}
				if err := os.WriteFile(filepath.Join(dir, file), []byte(body), 0o600); err != nil {
					t.Fatal(err)
				}
			}
			got, err := EnvCredentials()
			if !errors.Is(err, tt.wantErr) {
				t.Fatalf("erro = %v, want %v", err, tt.wantErr)
			}
			if got != tt.want {
				t.Errorf("got %+v, want %+v", got, tt.want)
			}
		})
	}
}

func TestHeaderNeverLeaksIntoBody(t *testing.T) {
	h := Credentials{Username: "u", Key: "segredo"}.header()
	if got := h.Get("Authorization"); got != "Basic dTpzZWdyZWRv" {
		t.Errorf("Authorization = %q", got)
	}
	if got := (Credentials{Token: "t"}).header().Get("Authorization"); got != "Bearer t" {
		t.Errorf("Authorization = %q", got)
	}
	s := New()
	r, err := s.raw("titanic", apiItem{Ref: "titanic", Title: "Titanic"})
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(r.Body), "segredo") {
		t.Error("a chave foi parar ao Body")
	}
}

func TestConfiguredWithoutKey(t *testing.T) {
	clearEnv(t)
	var s sources.Source = New()
	c, ok := s.(sources.Configured)
	if !ok {
		t.Fatal("o Kaggle tem de implementar sources.Configured")
	}
	if ready, why := c.Configured(); ready || why == "" {
		t.Errorf("Configured() = %v, %q; want false com motivo", ready, why)
	}
}

func TestSlugOf(t *testing.T) {
	tests := []struct {
		it   apiItem
		want string
	}{
		{apiItem{Ref: "titanic"}, "titanic"},
		{apiItem{Ref: "https://www.kaggle.com/competitions/titanic/"}, "titanic"},
		{apiItem{URL: "https://www.kaggle.com/c/arc-prize-2027"}, "arc-prize-2027"},
		{apiItem{}, ""},
	}
	for _, tt := range tests {
		if got := slugOf(tt.it); got != tt.want {
			t.Errorf("slugOf(%+v) = %q, want %q", tt.it, got, tt.want)
		}
	}
}

func TestNormalize(t *testing.T) {
	s := New()
	now := time.Date(2026, 12, 12, 12, 0, 0, 0, time.UTC)
	tests := []struct {
		name string
		it   apiItem
		want model.Hackathon
	}{
		{
			name: "prémio em dinheiro, equipas e prazos",
			it: apiItem{Ref: "arc-prize-2027", Title: " ARC Prize 2027 ", OrganizationName: "ARC Prize",
				Category: "Featured", Reward: "$1,000,000", Tags: []tag{{"reasoning"}, {"Featured"}},
				EnabledDate: "2026-11-01T00:00:00Z", Deadline: "2027-11-03T23:59:00Z",
				MaxTeamSize: model.Ptr(5),
				TeamCount:   model.Ptr(812)},
			want: model.Hackathon{Source: name, SourceID: "arc-prize-2027", Kind: model.KindMLCompetition,
				Name: "ARC Prize 2027", URL: "https://www.kaggle.com/competitions/arc-prize-2027",
				Organizers: []string{"ARC Prize"}, Format: model.FormatRemote,
				StartsAt: "2026-11-01T00:00:00Z", EndsAt: "2027-11-03T23:59:00Z",
				SubmissionDeadline: "2027-11-03T23:59:00Z",
				PrizeTotal:         model.Ptr(int64(1_000_000)), PrizeCurrency: "USD", Participants: model.Ptr(812),
				TeamMax: model.Ptr(5), Themes: []string{"Featured", "reasoning"}, SourceStatus: "open"},
		},
		{
			name: "Knowledge não é dinheiro",
			it: apiItem{Ref: "titanic", Title: "Titanic", Category: "Getting Started", Reward: "Knowledge",
				Deadline: "2030-01-07T23:59:00Z"},
			want: model.Hackathon{Source: name, SourceID: "titanic", Kind: model.KindMLCompetition,
				Name: "Titanic", URL: "https://www.kaggle.com/competitions/titanic",
				Format: model.FormatRemote, EndsAt: "2030-01-07T23:59:00Z",
				SubmissionDeadline: "2030-01-07T23:59:00Z", Themes: []string{"Getting Started"},
				SourceStatus: "open"},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if !isOpen(tt.it, now) {
				t.Fatal("devia estar aberta")
			}
			r, err := s.raw(slugOf(tt.it), tt.it)
			if err != nil {
				t.Fatal(err)
			}
			h, err := s.Normalize(r)
			if err != nil {
				t.Fatal(err)
			}
			if err := h.Validate(); err != nil {
				t.Fatal(err)
			}
			got, _ := json.Marshal(h)
			want, _ := json.Marshal(tt.want)
			if string(got) != string(want) {
				t.Errorf("\n got %s\nwant %s", got, want)
			}
		})
	}
}

func TestIsOpen(t *testing.T) {
	now := time.Date(2026, 12, 12, 12, 0, 0, 0, time.UTC)
	tests := []struct {
		it   apiItem
		want bool
	}{
		{apiItem{Deadline: "2026-12-13T00:00:00Z"}, true},
		{apiItem{Deadline: "2026-12-12T11:59:00Z"}, false},
		{apiItem{Deadline: ""}, false},
		{apiItem{Deadline: "2027-01-01T00:00:00Z", SubmissionsOff: true}, false},
	}
	for _, tt := range tests {
		if got := isOpen(tt.it, now); got != tt.want {
			t.Errorf("isOpen(%q, off=%v) = %v", tt.it.Deadline, tt.it.SubmissionsOff, got)
		}
	}
}
