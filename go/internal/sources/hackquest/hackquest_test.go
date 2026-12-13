package hackquest

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/ingest"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/runs"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/store"
)

// As fixtures (testdata/*.html) são as páginas reais de www.hackquest.io,
// gravadas a 13/12/2026 com o User-Agent do projeto, e cortadas antes do git:
//   - ficaram só os scripts self.__next_f.push com as linhas do RSC que o
//     adaptador lê (a lista de ativos, a de passados, os destaques e as linhas de
//     texto entre elas, com o texto trocado por "<p>[cortado]</p>");
//   - saíram as descrições, as regras, os júris, os membros, os links de contacto,
//     as imagens e os nomes dos prémios. O resto é o JSON tal como veio.
//
// list_p1.html é /hackathons: 2 ativos (total 2) e 3 dos 113 passados.
// detail_*.html são as páginas dos 2 ativos e a do BNB Bangkok (já passou; é o
// único com modo HYBRID e morada).
var fixedNow = time.Date(2026, 12, 13, 14, 0, 0, 0, time.UTC)

const (
	aliasArbitrum  = "Arbitrum-Open-House-Sao-Paulo-Online-Buildathon"
	aliasBittensor = "2026-Bittensor-Global-Hackathon"
	aliasBNB       = "BNB-Bangkok"
	idArbitrum     = "39c0c303-d485-4d36-ada0-356b988f0618"
	idBittensor    = "1ca13dd3-92b5-424a-ac58-77d2a4083b11"
	idBNB          = "e986077f-9e93-4815-ab49-24ece185fae3"
)

func fixture(name string) string { return filepath.Join("testdata", name) }

func routes(aliases ...string) map[string]string {
	r := map[string]string{"/hackathons": fixture("list_p1.html")}
	for _, a := range aliases {
		r["/hackathons/"+a] = fixture("detail_" + a + ".html")
	}
	return r
}

func newTestSource(base string, now time.Time) *Source {
	return &Source{SiteURL: base, MaxPages: 5, Now: func() time.Time { return now }}
}

func TestList(t *testing.T) {
	tests := []struct {
		name    string
		now     time.Time
		details []string // as páginas que o servidor tem; um pedido a outra falha o teste
		want    []string
	}{
		{name: "13 dez: os 2 ativos", now: fixedNow,
			details: []string{aliasArbitrum, aliasBittensor}, want: []string{idArbitrum, idBittensor}},
		{name: "20 jan: as inscrições do Bittensor fecharam a 12 jan e nem se pede a página",
			now: time.Date(2027, 1, 20, 0, 0, 0, 0, time.UTC), details: []string{aliasArbitrum}, want: []string{idArbitrum}},
		{name: "5 mar: nenhum aberto, 0 itens e nenhuma página pedida",
			now: time.Date(2027, 3, 5, 0, 0, 0, 0, time.UTC)},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			srv := sourcetest.Server(t, routes(tc.details...))
			s := newTestSource(srv.URL, tc.now)
			raws, err := s.List(context.Background(), sourcetest.Client())
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, r := range raws {
				ids = append(ids, r.SourceID)
				for _, bad := range []string{`"description"`, `"intro"`, `"members"`, `"judge"`, `"rule"`,
					`"links"`, `"participants"`, `"image"`, `USER_`} {
					if strings.Contains(string(r.Body), bad) {
						t.Errorf("%s: o Body tem %s", r.SourceID, bad)
					}
				}
				if !strings.HasPrefix(string(r.Volatile), `{"participants":`) {
					t.Errorf("%s: Volatile = %s, quero os inscritos", r.SourceID, r.Volatile)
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

// Uma página de hackathon que falha (aqui, 404) tira só esse item; se falharem
// todas, é erro. O sourcetest.Server trata um pedido sem fixture como erro do
// teste, por isso aqui usa-se um servidor próprio.
func TestListDetailFails(t *testing.T) {
	tests := []struct {
		name    string
		missing []string
		want    []string
		failed  int  // falhas no *sources.PartialError
		fatal   bool // erro normal, sem itens
	}{
		{name: "uma falha", missing: []string{aliasBittensor}, want: []string{idArbitrum}, failed: 1},
		{name: "todas falham", missing: []string{aliasArbitrum, aliasBittensor}, fatal: true},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			r := routes(aliasArbitrum, aliasBittensor)
			missing := map[string]bool{}
			for _, a := range tc.missing {
				delete(r, "/hackathons/"+a)
				missing["/hackathons/"+a] = true
			}
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
				f, ok := r[req.URL.RequestURI()]
				if !ok {
					if req.URL.Path != "/robots.txt" && !missing[req.URL.Path] {
						t.Errorf("pedido inesperado: %s", req.URL.RequestURI())
					}
					http.NotFound(w, req)
					return
				}
				http.ServeFile(w, req, f)
			}))
			defer srv.Close()
			raws, err := newTestSource(srv.URL, fixedNow).List(context.Background(), sourcetest.Client())
			var pe *sources.PartialError
			switch {
			case tc.fatal:
				if err == nil || errors.As(err, &pe) || len(raws) != 0 {
					t.Fatalf("err = %v, %d itens; quero um erro normal e 0 itens", err, len(raws))
				}
				return
			case !errors.As(err, &pe) || pe.Failed != tc.failed:
				t.Fatalf("err = %v, quero um *sources.PartialError com %d falha(s)", err, tc.failed)
			}
			var ids []string
			for _, raw := range raws {
				ids = append(ids, raw.SourceID)
			}
			if !slices.Equal(ids, tc.want) {
				t.Errorf("ids = %v, quero %v", ids, tc.want)
			}
		})
	}
}

// rawFor passa uma página gravada pelo parseDetail e pelo raw, como o List.
func rawFor(t *testing.T, alias string) sources.Raw {
	t.Helper()
	h, err := parseDetail(sourcetest.ReadFile(t, fixture("detail_"+alias+".html")))
	if err != nil {
		t.Fatal(err)
	}
	r, err := New().raw(h)
	if err != nil {
		t.Fatal(err)
	}
	return r
}

func TestNormalize(t *testing.T) {
	type want struct {
		id, name, url string
		format        model.Format
		location      string
		orgs, themes  []string
		starts, ends  string
		reg           string
		prize         *int64
		cur           string
		participants  int
		status        string
	}
	tests := map[string]want{
		// Online, prémios em USD (11 000 + 3 000 + 3 000), teachStack "All" sai.
		aliasBittensor: {id: idBittensor, name: "2026 Bittensor Global Hackathon",
			url: "https://www.hackquest.io/hackathons/2026-Bittensor-Global-Hackathon", format: model.FormatRemote,
			orgs: []string{"Federation"}, themes: []string{"Federation"},
			starts: "2026-11-26T16:00:00Z", ends: "2027-01-12T15:59:00Z", reg: "2027-01-12T15:59:00Z",
			prize: model.Ptr(int64(17_000)), cur: "USD", participants: 404, status: "REGISTER,SUBMIT,VOTE_NOT_OPEN"},
		// Prémios só em USDG (stablecoin de dólar): contam como USD 1:1 (D62). Começa
		// na abertura das submissões (8 fev), não na das inscrições (2 nov).
		aliasArbitrum: {id: idArbitrum, name: "Arbitrum Open House São Paulo: Online Buildathon",
			url: "https://www.hackquest.io/hackathons/" + aliasArbitrum, format: model.FormatRemote,
			orgs: []string{"Arbitrum Foundation"}, themes: []string{"Arbitrum", "Solidity", "Rust"},
			starts: "2027-02-08T03:01:00Z", ends: "2027-03-01T02:59:00Z", reg: "2027-03-01T02:59:00Z",
			prize: model.Ptr(int64(100_000)), cur: "USD",
			participants: 257, status: "REGISTER,SUBMIT_NOT_OPEN,VOTE_NOT_OPEN"},
		// Híbrido com morada. USD: 10 000 + 10 000 + 10 000 + 2 000 + 10 000; os
		// 130 000 em "Other" (créditos AWS, viagens) ficam de fora.
		aliasBNB: {id: idBNB, name: "BNB Bangkok", url: "https://www.hackquest.io/hackathons/BNB-Bangkok",
			format: model.FormatHybrid, location: "Park Hyatt Bangkok",
			orgs: []string{"BNB Chain"}, themes: []string{"Solidity"},
			starts: "2026-11-25T07:00:00Z", ends: "2026-11-27T02:00:00Z", reg: "2026-11-27T02:00:00Z",
			prize: model.Ptr(int64(42_000)), cur: "USD", participants: 122, status: "REGISTER_CLOSE,VOTING_CLOSE"},
	}
	for alias, w := range tests {
		t.Run(alias, func(t *testing.T) {
			h, err := New().Normalize(rawFor(t, alias))
			if err != nil {
				t.Fatal(err)
			}
			sourcetest.MustValidate(t, h)
			if h.SourceID != w.id || h.Name != w.name || h.URL != w.url || h.Kind != model.KindHackathon {
				t.Errorf("id/nome/url/kind = %s / %s / %s / %s", h.SourceID, h.Name, h.URL, h.Kind)
			}
			if h.Format != w.format || h.Location != w.location || h.CountryCode != "" {
				t.Errorf("formato/local/país = %q / %q / %q", h.Format, h.Location, h.CountryCode)
			}
			if !slices.Equal(h.Organizers, w.orgs) || !slices.Equal(h.Themes, w.themes) {
				t.Errorf("orgs = %v, temas = %v", h.Organizers, h.Themes)
			}
			if h.StartsAt != w.starts || h.EndsAt != w.ends || h.SubmissionDeadline != w.ends || h.RegistrationDeadline != w.reg {
				t.Errorf("datas = %s / %s / sub %s / insc %s", h.StartsAt, h.EndsAt, h.SubmissionDeadline, h.RegistrationDeadline)
			}
			if !equalPtr(h.PrizeTotal, w.prize) || h.PrizeCurrency != w.cur || h.PrizeCashCount != nil {
				t.Errorf("prémio = %v %q (%v)", h.PrizeTotal, h.PrizeCurrency, h.PrizeCashCount)
			}
			if h.Participants == nil || *h.Participants != w.participants {
				t.Errorf("inscritos = %v, quero %d", h.Participants, w.participants)
			}
			if h.SourceStatus != w.status {
				t.Errorf("source_status = %q, quero %q", h.SourceStatus, w.status)
			}
			if h.TeamMin != nil || h.TeamMax != nil || h.Eligibility != "" {
				t.Errorf("equipa/elegibilidade inventadas: %v %v %q", h.TeamMin, h.TeamMax, h.Eligibility)
			}
		})
	}
}

// Os inscritos ficam fora do Body: o mesmo hackathon com outro número de
// inscritos dá o mesmo content_hash.
func TestVolatile(t *testing.T) {
	a := rawFor(t, aliasBittensor)
	h, err := parseDetail(sourcetest.ReadFile(t, fixture("detail_"+aliasBittensor+".html")))
	if err != nil {
		t.Fatal(err)
	}
	h.Participants = model.Ptr(9999)
	b, err := New().raw(h)
	if err != nil {
		t.Fatal(err)
	}
	if string(a.Body) != string(b.Body) {
		t.Errorf("o Body mudou com os inscritos:\n%s\n%s", a.Body, b.Body)
	}
	if string(b.Volatile) != `{"participants":9999}` {
		t.Errorf("Volatile = %s", b.Volatile)
	}
}

func TestParseErrors(t *testing.T) {
	tests := []struct {
		name, file string
		parse      func([]byte) error
		want       string
	}{
		{"a página de um hackathon não tem a lista de ativos", "detail_BNB-Bangkok.html",
			func(b []byte) error { _, err := parseList(b); return err }, "0 candidatas"},
		{"a lista não tem findUniqueHackathon", "list_p1.html",
			func(b []byte) error { _, err := parseDetail(b); return err }, "findUniqueHackathon"},
		{"sem RSC", "",
			func([]byte) error { _, err := parseList([]byte("<html><body>Not found</body></html>")); return err },
			"não tem RSC"},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			var b []byte
			if tc.file != "" {
				b = sourcetest.ReadFile(t, fixture(tc.file))
			}
			err := tc.parse(b)
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Errorf("err = %v, quero algo com %q", err, tc.want)
			}
		})
	}
}

// listHTML monta uma página com a lista de ativos no formato do site. As
// fixtures reais só têm 2 ativos (uma página); isto testa a paginação.
func listHTML(t *testing.T, page, total int, ids ...string) string {
	t.Helper()
	var data []map[string]any
	for _, id := range ids {
		data = append(data, map[string]any{"id": id, "alias": "h-" + id, "name": "Hack " + id})
	}
	if data == nil {
		data = []map[string]any{}
	}
	row, err := json.Marshal(map[string]any{"data": data, "total": total})
	if err != nil {
		t.Fatal(err)
	}
	stream := fmt.Sprintf(`16:["$","$L29",null,{"hackathonPromise":"$@2a","page":%d,"limit":2,"recommend":true}]`+"\n", page) +
		`17:["$","$L29",null,{"hackathonPromise":"$@2c"}]` + "\n" +
		"3e:T3,abc2a:" + string(row) + "\n" +
		`2c:{"data":[{"id":"velho","alias":"velho"}],"total":113}` + "\n"
	push, err := json.Marshal([]any{1, stream})
	if err != nil {
		t.Fatal(err)
	}
	return "<script>(self.__next_f=self.__next_f||[]).push([0])</script><script>self.__next_f.push(" +
		string(push) + ")</script>"
}

func TestActivePages(t *testing.T) {
	tests := []struct {
		name     string
		pages    map[string]string // URI → página
		maxPages int
		want     []string
	}{
		{name: "duas páginas até ao total", maxPages: 5, want: []string{"a", "b", "c"},
			pages: map[string]string{
				"/hackathons":        listHTML(t, 1, 3, "a", "b"),
				"/hackathons?page=2": listHTML(t, 2, 3, "c"),
			}},
		{name: "o site ignora ?page: pára quando não há nada de novo", maxPages: 5, want: []string{"a", "b"},
			pages: map[string]string{
				"/hackathons":        listHTML(t, 1, 3, "a", "b"),
				"/hackathons?page=2": listHTML(t, 1, 3, "a", "b"),
			}},
		{name: "teto de páginas", maxPages: 1, want: []string{"a", "b"},
			pages: map[string]string{"/hackathons": listHTML(t, 1, 3, "a", "b")}},
		{name: "total 0", maxPages: 5, want: nil,
			pages: map[string]string{"/hackathons": listHTML(t, 1, 0)}},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
				p, ok := tc.pages[req.URL.RequestURI()]
				if !ok {
					if req.URL.Path != "/robots.txt" {
						t.Errorf("pedido inesperado: %s", req.URL.RequestURI())
					}
					http.NotFound(w, req)
					return
				}
				w.Header().Set("Content-Type", "text/html; charset=utf-8")
				_, _ = io.WriteString(w, p)
			}))
			defer srv.Close()
			s := newTestSource(srv.URL, fixedNow)
			s.MaxPages = tc.maxPages
			got, err := s.active(context.Background(), sourcetest.Client())
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, h := range got {
				ids = append(ids, h.ID)
			}
			if !slices.Equal(ids, tc.want) {
				t.Errorf("ids = %v, quero %v", ids, tc.want)
			}
		})
	}
}

func TestRSCRows(t *testing.T) {
	tests := []struct {
		name, stream string
		want         map[string]string
		wantErr      bool
	}{
		{name: "texto seguido de JSON sem \\n", stream: "1:T5,hello2:{\"a\":1}\n3:[1]\n",
			want: map[string]string{"1": "hello", "2": `{"a":1}`, "3": "[1]"}},
		// O tamanho do texto é em bytes: "çã" são 4.
		{name: "tamanho em bytes", stream: "a:T4,çãb:null\n", want: map[string]string{"a": "çã", "b": "null"}},
		{name: "linha que não começa por id é saltada", stream: "lixo sem id\n4:\"x\"\n", want: map[string]string{"4": `"x"`}},
		{name: "texto mais curto do que o tamanho", stream: "1:Tff,abc", wantErr: true},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			got, err := rscRows(tc.stream)
			if (err != nil) != tc.wantErr {
				t.Fatalf("err = %v", err)
			}
			if tc.wantErr {
				return
			}
			if len(got) != len(tc.want) {
				t.Errorf("linhas = %v, quero %v", got, tc.want)
			}
			for k, v := range tc.want {
				if got[k] != v {
					t.Errorf("linha %s = %q, quero %q", k, got[k], v)
				}
			}
		})
	}
}

func TestRSCText(t *testing.T) {
	for in, want := range map[string]string{
		"BNB Chain": "BNB Chain", " x ": "x", "$$100k Hack": "$100k Hack", "$undefined": "", "$33": "",
	} {
		if got := rscText(in); got != want {
			t.Errorf("rscText(%q) = %q, quero %q", in, got, want)
		}
	}
	if got := rscDate("$D2027-01-12T15:59:00.000Z"); got != "2027-01-12T15:59:00.000Z" {
		t.Errorf("rscDate = %q", got)
	}
}

func TestPrizeTotal(t *testing.T) {
	tests := []struct {
		name string
		in   []reward
		want *int64
		cur  string
	}{
		{"só USD", []reward{{Currency: "USD", Amount: "1500"}, {Currency: "USD", Amount: "1000.4"}}, model.Ptr(int64(2500)), "USD"},
		{"stablecoins de dólar contam como USD", []reward{{Currency: "USDC", Amount: "70000"}, {Currency: "USDT", Amount: "5"}}, model.Ptr(int64(70_005)), "USD"},
		{"USD e USDG somam-se", []reward{{Currency: "USD", Amount: "100"}, {Currency: "usdg", Amount: "50"}}, model.Ptr(int64(150)), "USD"},
		{"outros tokens ficam de fora", []reward{{Currency: "ETH", Amount: "3"}}, nil, ""},
		{"Other fica de fora", []reward{{Currency: "Other", Amount: "120000"}, {Currency: "usd", Amount: "10"}}, model.Ptr(int64(10)), "USD"},
		{"duas moedas fiat: não se soma", []reward{{Currency: "USD", Amount: "10"}, {Currency: "EUR", Amount: "10"}}, nil, ""},
		{"zero e inválido", []reward{{Currency: "USD", Amount: "0"}, {Currency: "USD", Amount: ""}}, nil, ""},
		{"sem prémios", nil, nil, ""},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			got, cur := prizeTotal(tc.in)
			if !equalPtr(got, tc.want) || cur != tc.cur {
				t.Errorf("prizeTotal = %v %q, quero %v %q", got, cur, tc.want, tc.cur)
			}
		})
	}
}

func TestFormat(t *testing.T) {
	for in, want := range map[string]model.Format{
		"ONLINE": model.FormatRemote, "HYBRID": model.FormatHybrid, "OFFLINE": model.FormatInPerson, "": model.FormatUnknown,
		"METAVERSE": model.FormatUnknown,
	} {
		if got := format(in); got != want {
			t.Errorf("format(%q) = %q, quero %q", in, got, want)
		}
	}
}

// A fonte implementa sources.EmptyOK: um dia com 0 abertos não falha o run (D62).
// Corre o ingest de ponta a ponta sobre as fixtures, numa base temporária.
func TestIngestIdempotentAndEmpty(t *testing.T) {
	if e, ok := any(New()).(sources.EmptyOK); !ok || !e.AllowEmpty() {
		t.Fatal("o hackquest tem de aceitar 0 itens (sources.EmptyOK)")
	}
	ctx := context.Background()
	db, err := store.Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()
	if _, err := store.Migrate(ctx, db); err != nil {
		t.Fatal(err)
	}
	srv := sourcetest.Server(t, routes(aliasArbitrum, aliasBittensor))
	cfg := ingest.Config{Logger: slog.New(slog.NewTextHandler(io.Discard, nil))}
	steps := []struct {
		now  time.Time
		want runs.Result
	}{
		{fixedNow, runs.Result{Status: runs.StatusOK, ItemsSeen: 2, ItemsNew: 2}},
		{fixedNow, runs.Result{Status: runs.StatusOK, ItemsSeen: 2, ItemsUnchanged: 2}},
		{time.Date(2027, 3, 5, 0, 0, 0, 0, time.UTC), runs.Result{Status: runs.StatusOK}},
	}
	for i, st := range steps {
		got, err := ingest.Run(ctx, db, newTestSource(srv.URL, st.now), sourcetest.Client(), fmt.Sprintf("run%d", i), cfg)
		if err != nil {
			t.Fatal(err)
		}
		if got.Status != st.want.Status || got.ItemsSeen != st.want.ItemsSeen || got.ItemsNew != st.want.ItemsNew ||
			got.ItemsChanged != 0 || got.ItemsUnchanged != st.want.ItemsUnchanged || got.Errors != 0 {
			t.Errorf("run %d = %+v, quero %+v", i+1, got, st.want)
		}
	}
}

func equalPtr(a, b *int64) bool { return (a == nil && b == nil) || (a != nil && b != nil && *a == *b) }
