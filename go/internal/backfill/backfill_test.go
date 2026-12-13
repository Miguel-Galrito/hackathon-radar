package backfill

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/store"
)

// Fixtures gravadas a 13/12/2026 com o User-Agent do projeto e cortadas
// (trim.py, fora do repo):
//   - topcoder_p1.json: os 5 primeiros desafios reais de
//     /v6/challenges?status=COMPLETED&sortBy=endDate&sortOrder=desc&perPage=100;
//     topcoder_p2.json: 2 mais abaixo na mesma página (um First2Finish e um de
//     Design) e um Marathon Match de 2008 sem contagens. Ficam só os campos
//     lidos: sem descrições, vencedores, revisores nem quem criou.
//   - hackster_{id}.html: a página real de /contests/{id}, cortada ao título,
//     ao h1, aos separadores Submissions/Participants e ao ContestBriefPage (o
//     resto tem nomes de vencedores). O 450 é um rascunho de teste.

var now = time.Date(2026, 12, 13, 14, 0, 0, 0, time.UTC)

func tcServer(t *testing.T) string {
	t.Helper()
	q := "/v6/challenges?status=COMPLETED&sortBy=endDate&sortOrder=desc&perPage=5&page="
	return sourcetest.Server(t, map[string]string{
		q + "1": filepath.Join("testdata", "topcoder_p1.json"),
		q + "2": filepath.Join("testdata", "topcoder_p2.json"),
	}).URL
}

func TestTopcoderFetch(t *testing.T) {
	base := tcServer(t)
	tc := &Topcoder{APIURL: base, SiteURL: "https://www.topcoder.com", PerPage: 5, Pages: 10}
	evs, skipped, err := tc.Fetch(context.Background(), sourcetest.Client())
	if err != nil {
		t.Fatal(err)
	}
	// 8 desafios: 7 entram; o Marathon Match de 2008 não tem inscritos.
	if len(evs) != 7 || skipped["sem inscritos"] != 1 {
		t.Fatalf("eventos = %d, fora = %v", len(evs), skipped)
	}
	byName := map[string]model.PastEvent{}
	for _, e := range evs {
		if err := e.Validate(); err != nil {
			t.Errorf("%s: %v", e.Name, err)
		}
		byName[e.Name] = e
	}
	tests := []struct {
		name                  string
		kind                  model.Kind
		category              string
		reg, submitters, subs int
		prize                 int64
		prizes                int
		ends                  string
	}{
		{"Marathon Match 168", model.KindMLCompetition, "Data Science/Marathon Match", 87, 52, 52, 0, 0, "2026-12-03T15:01:41Z"},
		{"Combinator: Build the Best-of-All Submission Agent", model.KindHackathon, "Development/Challenge", 67, 35, 35, 600, 3, "2026-11-28T08:01:11Z"},
		// Design: 29 pessoas fizeram 56 entregas.
		{"FAST - Premium Fashion Storefront Design Challenge (48 hrs)", model.KindHackathon, "Design/Challenge", 59, 29, 56, 1050, 3, "2026-11-09T17:26:13Z"},
		{"Member Profile Processor Enhancement Get RoundId Bug Fix", model.KindHackathon, "Development/First2Finish", 18, 5, 5, -1, -1, "2026-02-20T07:14:11Z"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			e, ok := byName[tt.name]
			if !ok {
				t.Fatal("em falta")
			}
			if e.Kind != tt.kind || e.Category != tt.category || e.EndsAt != tt.ends {
				t.Errorf("kind/category/ends = %s / %s / %s", e.Kind, e.Category, e.EndsAt)
			}
			if e.Registrants != tt.reg || *e.Submitters != tt.submitters || *e.Submissions != tt.subs {
				t.Errorf("contagens = %d / %d / %d", e.Registrants, *e.Submitters, *e.Submissions)
			}
			switch {
			case tt.prize == 0 && e.PrizeTotal != nil:
				t.Errorf("prémio = %d, want vazio", *e.PrizeTotal)
			case tt.prize > 0 && (e.PrizeTotal == nil || *e.PrizeTotal != tt.prize || *e.PrizeCount != tt.prizes || e.PrizeCurrency != "USD"):
				t.Errorf("prémio = %v %s (%v), want %d USD (%d)", e.PrizeTotal, e.PrizeCurrency, e.PrizeCount, tt.prize, tt.prizes)
			}
			if !strings.HasPrefix(e.URL, "https://www.topcoder.com/challenges/") {
				t.Errorf("URL = %q", e.URL)
			}
		})
	}
}

func TestTopcoderSkip(t *testing.T) {
	n := func(v int) *int { return &v }
	ok := tcChallenge{ID: "x", Name: "Real", Status: "COMPLETED", EndDate: "2026-01-01T00:00:00Z",
		NumOfRegistrants: n(10), NumOfSubmitters: n(0)}
	tests := []struct {
		name string
		mut  func(*tcChallenge)
		want string
	}{
		{"entra (0 submissões também é um resultado)", func(*tcChallenge) {}, ""},
		{"tarefa", func(c *tcChallenge) { c.Task.IsTask = true }, "tarefa atribuída"},
		{"grupo privado", func(c *tcChallenge) { c.Groups = append(c.Groups, []byte(`"g"`)) }, "grupo privado"},
		{"teste pelo nome", func(c *tcChallenge) { c.Name = "Test challenge 3" }, "nome de teste"},
		{"sem inscritos", func(c *tcChallenge) { c.NumOfRegistrants = n(0) }, "sem inscritos"},
		{"sem contagens", func(c *tcChallenge) { c.NumOfSubmitters = nil }, "sem contagem de submissões"},
		{"cancelado", func(c *tcChallenge) { c.Status = "CANCELLED_ZERO_SUBMISSIONS" }, "estado CANCELLED_ZERO_SUBMISSIONS"},
		{"sem fim", func(c *tcChallenge) { c.EndDate = "" }, "sem data de fim"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			c := ok
			tt.mut(&c)
			if got := c.skip(); got != tt.want {
				t.Errorf("skip = %q, want %q", got, tt.want)
			}
		})
	}
}

// hsServer serve as páginas como o Hackster: /contests/{id} → 302 → /contests/{slug}.
// Um id sem fixture dá 404.
func hsServer(t *testing.T) string {
	t.Helper()
	pages := map[string]string{"513": "modern-java-in-the-wild", "100": "onion", "300": "2022chinausyoungmakercompetition", "450": "brooke-test"}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p := strings.TrimPrefix(r.URL.Path, "/contests/")
		if slug, ok := pages[p]; ok {
			http.Redirect(w, r, "/contests/"+slug, http.StatusFound)
			return
		}
		for id, slug := range pages {
			if p == slug {
				b, err := os.ReadFile(filepath.Join("testdata", "hackster_"+id+".html"))
				if err != nil {
					t.Error(err)
				}
				w.Header().Set("Content-Type", "text/html; charset=utf-8")
				_, _ = w.Write(b)
				return
			}
		}
		http.NotFound(w, r)
	}))
	t.Cleanup(srv.Close)
	return srv.URL
}

func TestHacksterFetch(t *testing.T) {
	base := hsServer(t)
	// 99 e 101 não existem (404); 100 é o Omega-thon da Onion, de 2017.
	hs := &Hackster{BaseURL: base, IDs: []int{99, 100, 101}, Now: func() time.Time { return now }}
	evs, skipped, err := hs.Fetch(context.Background(), sourcetest.Client())
	if err != nil || len(evs) != 1 || skipped["404"] != 2 {
		t.Fatalf("eventos = %d, fora = %v, erro = %v", len(evs), skipped, err)
	}
	e := evs[0]
	want := model.PastEvent{
		Source: "hackster", SourceID: "100", Kind: model.KindHackathon, Category: "competition",
		Name: "Onion.io Presents the Summer '17 Omega-thon", URL: base + "/contests/onion",
		StartsAt: "2017-07-01T17:00:00Z", EndsAt: "2017-09-08T01:00:00Z",
		Registrants: 93, Submissions: model.Ptr(9), SourceStatus: "JUDGED",
	}
	if e.Name != want.Name || e.URL != want.URL || e.StartsAt != want.StartsAt || e.EndsAt != want.EndsAt ||
		e.Registrants != want.Registrants || *e.Submissions != *want.Submissions || e.Submitters != nil ||
		e.Category != want.Category || e.SourceStatus != want.SourceStatus || e.PrizeTotal != nil {
		t.Errorf("evento =\n%+v\nwant\n%+v", e, want)
	}
}

func TestHacksterParse(t *testing.T) {
	hs := &Hackster{}
	tests := []struct {
		id   string
		now  time.Time
		reg  int
		subs int
		why  string
		name string
	}{
		{"513", now, 141, 19, "", "Modern Java in the Wild"},
		{"300", now, 171, 76, "", "2022 China-US Young Maker Competition"},
		{"450", now, 0, 0, "rascunho", ""},
		// Antes do fim (16/8/2026, 23:59 PDT) ainda não serve para o histórico.
		{"513", time.Date(2026, 8, 1, 0, 0, 0, 0, time.UTC), 0, 0, "ainda não acabou", ""},
	}
	for _, tt := range tests {
		t.Run(tt.id+"/"+tt.why, func(t *testing.T) {
			doc := sourcetest.ReadFile(t, filepath.Join("testdata", "hackster_"+tt.id+".html"))
			e, why, err := hs.parseHackster(doc, "https://www.hackster.io/contests/x", tt.now)
			if err != nil {
				t.Fatal(err)
			}
			if why != tt.why {
				t.Fatalf("motivo = %q, want %q", why, tt.why)
			}
			if why != "" {
				return
			}
			if e.Registrants != tt.reg || *e.Submissions != tt.subs || e.Name != tt.name || e.SourceID != tt.id {
				t.Errorf("evento = %+v", e)
			}
			if err := e.Validate(); err != nil {
				t.Error(err)
			}
		})
	}
	if _, _, err := hs.parseHackster([]byte("<html></html>"), "u", now); err == nil {
		t.Error("uma página sem ContestBriefPage devia dar erro (a página mudou)")
	}
}

// fakeSource devolve eventos fixos, para testar o Run sem rede.
type fakeSource struct {
	evs []model.PastEvent
	err error
}

func (f fakeSource) Name() string { return "fake" }
func (f fakeSource) Fetch(context.Context, *httpx.Client) ([]model.PastEvent, map[string]int, error) {
	return f.evs, map[string]int{}, f.err
}

func TestRunIdempotentAndGuard(t *testing.T) {
	ctx := context.Background()
	db, err := store.Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()
	if _, err := store.Migrate(ctx, db); err != nil {
		t.Fatal(err)
	}
	tc := &Topcoder{APIURL: tcServer(t), SiteURL: "https://www.topcoder.com", PerPage: 5, Pages: 10}
	clock := func() time.Time { return now }

	r1, err := Run(ctx, db, tc, sourcetest.Client(), clock)
	if err != nil || r1.New != 7 || r1.Same != 0 {
		t.Fatalf("1.º run = %+v, erro = %v", r1, err)
	}
	r2, err := Run(ctx, db, tc, sourcetest.Client(), clock)
	if err != nil || r2.New != 0 || r2.Changed != 0 || r2.Same != 7 {
		t.Fatalf("2.º run devia dar 0 mudanças: %+v, erro = %v", r2, err)
	}
	if _, err := Run(ctx, db, fakeSource{}, sourcetest.Client(), clock); !errors.Is(err, ErrNoItems) {
		t.Errorf("0 eventos: erro = %v, want ErrNoItems", err)
	}
	var n int
	if err := db.QueryRowContext(ctx, `SELECT count(*) FROM past_events`).Scan(&n); err != nil || n != 7 {
		t.Errorf("linhas = %d (%v), want 7", n, err)
	}
}

func TestParseIDs(t *testing.T) {
	tests := []struct {
		in      string
		want    []int
		wantErr bool
	}{
		{"1-3", []int{1, 2, 3}, false},
		{"67-68, 144-144,556-557", []int{67, 68, 144, 556, 557}, false},
		{"5-3", nil, true},
		{"0-2", nil, true},
		{"abc", nil, true},
		{"", nil, true},
	}
	for _, tt := range tests {
		t.Run(tt.in, func(t *testing.T) {
			got, err := ParseIDs(tt.in)
			if (err != nil) != tt.wantErr {
				t.Fatalf("erro = %v", err)
			}
			if !tt.wantErr && !slices.Equal(got, tt.want) {
				t.Errorf("ids = %v, want %v", got, tt.want)
			}
		})
	}
}
