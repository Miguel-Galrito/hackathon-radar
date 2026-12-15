package luma

import (
	"context"
	"encoding/json"
	"errors"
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

// Fixtures (8/12/2026), todas cortadas:
//   - discover.json: a pesquisa real "hackathon" em Lisboa, com 6 das 35
//     entradas e sem anfitriões, convidados nem ids de utilizadores;
//   - discover_all_p1/p2.json: duas páginas reais da cidade sem pesquisa
//     (pagination_limit=5), com 2 entradas cada e o next_cursor original;
//   - event_<slug>.html: as páginas dos eventos só com o JSON-LD (sem o
//     __NEXT_DATA__) e com os nomes de pessoas trocados por "[nome removido]".
const discoverQuery = "/discover/get-paginated-events?discover_place_api_id=discplace-mgGFFo5EDdyekyE"

var routes = map[string]string{
	discoverQuery + "&pagination_limit=100&query=hackathon": "testdata/discover.json",
	discoverQuery + "&pagination_limit=5":                   "testdata/discover_all_p1.json",
	discoverQuery + "&pagination_limit=5&pagination_cursor=eyJzdiI6IjIwMjYtMTItMTAgMTg6MDA6MDArMDAiLCJmYiI6ImV2dC1DNWZIQk52MmlTZGk0dE0ifQ": "testdata/discover_all_p2.json",
	"/sqd3h383":  "testdata/event_sqd3h383.html",
	"/w3g9utv9":  "testdata/event_w3g9utv9.html",
	"/awup45hs":  "testdata/event_awup45hs.html",
	"/lis-jan27": "testdata/event_lis-jan27.html",
	// Pesquisa global (12/12/2026): 4 das 50 entradas reais de "hackathon" sem
	// cidade, cortadas aos campos usados. A 1.ª (Nova AI Night) também está na
	// pesquisa de Lisboa.
	"/discover/get-paginated-events?pagination_limit=100&query=hackathon": "testdata/discover_global_hackathon.json",
	"/9j6zoc6n": "testdata/event_9j6zoc6n.html",
	"/2iwa7ioo": "testdata/event_2iwa7ioo.html",
	"/et79hqx3": "testdata/event_et79hqx3.html",
}

const (
	novaAINight     = "evt-qAg545PPVHpnlaH"
	aiBuildersJan27 = "evt-MOH3x0I81O80EUB"
	sudoCrime       = "evt-1PW6s9ZKYch5ZmH" // "1.º Torneio SudoCrime": sem termo de hackathon
	coworking       = "evt-a8B1YpmkXGu3d0M" // "Co-working for Developers": idem
)

func TestList(t *testing.T) {
	tests := []struct {
		name     string
		query    string
		pageSize int
		maxPages int
		now      time.Time
		wantIDs  []string
		wantRej  []string // os que o filtro deitou fora (D63)
		wantReqs int      // robots.txt + pesquisa + páginas de eventos
	}{
		{
			// 2 dos 6 já acabaram a 10/12 e nem se pede a página. Dos 4 que
			// sobram, o filtro por regras deixa 2: o Nova AI Night ("AI security
			// hackathon" na descrição) e o AI Builders Lisbon, um meetup cuja
			// descrição diz que a comunidade organiza "meetups and hackathons".
			// Este falso positivo fica de propósito: é a base para medir o
			// classificador da Fase 3. Os outros 2 ficam nos rejeitados; os 2
			// passados não (não chegam ao filtro).
			name: "pesquisa, eventos passados e filtro", query: "hackathon", pageSize: 100, maxPages: 3,
			now:     time.Date(2026, 12, 11, 0, 0, 0, 0, time.UTC),
			wantIDs: []string{novaAINight, aiBuildersJan27}, wantRej: []string{sudoCrime, coworking},
			wantReqs: 1 + 1 + 4,
		},
		{
			// A 2.ª página ainda diz has_more, mas o teto de 2 páginas pára aí.
			// Todos os eventos já passaram a 31/12, por isso não há páginas de eventos.
			name: "paginação por cursor e teto de páginas", query: "", pageSize: 5, maxPages: 2,
			now:     time.Date(2026, 12, 31, 0, 0, 0, 0, time.UTC),
			wantIDs: nil, wantReqs: 1 + 2,
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			srv := sourcetest.Server(t, routes)
			c := sourcetest.Client()
			s := &Source{APIURL: srv.URL, EventURL: srv.URL, PlaceID: "discplace-mgGFFo5EDdyekyE",
				Query: tt.query, PageSize: tt.pageSize, MaxPages: tt.maxPages,
				Now: func() time.Time { return tt.now }}
			raws, err := s.List(context.Background(), c)
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, r := range raws {
				ids = append(ids, r.SourceID)
				if !strings.HasPrefix(r.URL, srv.URL+"/") {
					t.Errorf("%s: url = %s", r.SourceID, r.URL)
				}
			}
			if !reflect.DeepEqual(ids, tt.wantIDs) {
				t.Errorf("ids = %q, want %q", ids, tt.wantIDs)
			}
			if got := rejectedIDs(t, s); !reflect.DeepEqual(got, tt.wantRej) {
				t.Errorf("rejeitados = %q, want %q", got, tt.wantRej)
			}
			if got := c.Stats().Requests; got != tt.wantReqs {
				t.Errorf("pedidos = %d, want %d", got, tt.wantReqs)
			}
		})
	}
	if !New().AllowEmpty() {
		t.Error("o Luma pode ficar sem hackathons: AllowEmpty devia ser verdadeiro")
	}
}

func TestNormalize(t *testing.T) {
	byID := fixtureRaws(t)
	tests := []struct {
		id   string
		want model.Hackathon
	}{
		{novaAINight, model.Hackathon{
			Source: "luma", SourceID: novaAINight, Kind: model.KindHackathon,
			Name: "Nova AI Night: Build & Break", URL: "https://luma.com/w3g9utv9",
			Organizers: []string{"Nova SBE AI CLUB"}, Format: model.FormatInPerson,
			Location: "Carcavelos, Portugal", CountryCode: "PT",
			StartsAt: "2026-12-14T12:00:00Z", EndsAt: "2026-12-14T22:00:00Z",
		}},
		{"evt-a8B1YpmkXGu3d0M", model.Hackathon{ // um organizador é pessoa: fica de fora
			Source: "luma", SourceID: "evt-a8B1YpmkXGu3d0M", Kind: model.KindHackathon,
			Name: "Co-working for Developers", URL: "https://luma.com/awup45hs",
			Organizers: []string{"LisboaJS"}, Format: model.FormatInPerson,
			Location: "Lisboa, Lisboa", CountryCode: "PT",
			StartsAt: "2026-12-11T09:30:00Z", EndsAt: "2026-12-11T18:00:00Z",
		}},
		{"evt-0JuzvFqGa3hxCUs", model.Hackathon{ // sem página: só o que a pesquisa diz
			Source: "luma", SourceID: "evt-0JuzvFqGa3hxCUs", Kind: model.KindHackathon,
			Name: "Lightning Talks #6: The part AI doesn't do for you @ Kübe", URL: "https://luma.com/gawrili6",
			Format: model.FormatInPerson, Location: "Lisboa, Portugal", CountryCode: "PT",
			StartsAt: "2026-12-10T19:30:00Z", EndsAt: "2026-12-10T22:00:00Z",
			Participants: model.Ptr(67), // lista pública: guest_count=67, no Raw.Volatile
		}},
	}
	s := New()
	for _, tt := range tests {
		t.Run(tt.id, func(t *testing.T) {
			got, err := s.Normalize(byID[tt.id])
			if err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(got, tt.want) {
				t.Errorf("got  %+v\nwant %+v", got, tt.want)
			}
		})
	}
}

// TestNormalizeTodos passa as 6 entradas da pesquisa pelo Normalize e pelo
// Validate, e confirma que o Body não tem campos voláteis nem pessoas.
func TestNormalizeTodos(t *testing.T) {
	byID := fixtureRaws(t)
	if len(byID) != 6 {
		t.Fatalf("entradas = %d, want 6", len(byID))
	}
	s := New()
	for _, r := range byID {
		h, err := s.Normalize(r)
		if err != nil {
			t.Fatalf("%s: %v", r.SourceID, err)
		}
		sourcetest.MustValidate(t, h)
		var obj map[string]any
		if err := json.Unmarshal(r.Body, &obj); err != nil {
			t.Fatal(err)
		}
		for _, k := range []string{"guest_count", "ticket_count", "ticket_info", "hosts",
			"featured_guests", "cover_url", "cover_image", "image", "offers", "registration_availability"} {
			if _, ok := obj[k]; ok {
				t.Errorf("%s: o Body tem o campo volátil ou pessoal %q", r.SourceID, k)
			}
		}
		for _, o := range h.Organizers {
			if strings.Contains(o, "nome removido") {
				t.Errorf("%s: uma pessoa ficou nos organizadores", r.SourceID)
			}
		}
	}
}

// TestVolatile: os inscritos só contam com a lista pública e um número positivo.
func TestVolatile(t *testing.T) {
	var pg discoverPage
	if err := json.Unmarshal(sourcetest.ReadFile(t, "testdata/discover.json"), &pg); err != nil {
		t.Fatal(err)
	}
	want := map[string]string{
		"sqd3h383":  "",                    // lista escondida, guest_count=0 (esgotado)
		"w3g9utv9":  "",                    // lista escondida
		"lis-jan27": "",                    // lista escondida
		"gawrili6":  `{"participants":67}`, // lista pública
		"awup45hs":  "",                    // lista pública, mas 0
		"ps2i54pn":  "",                    // lista pública, mas 0
	}
	for _, e := range pg.Entries {
		got, err := volatileOf(e)
		if err != nil {
			t.Fatal(err)
		}
		if string(got) != want[e.Event.Slug] {
			t.Errorf("%s: Volatile = %q, want %q", e.Event.Slug, got, want[e.Event.Slug])
		}
	}
}

func TestFormat(t *testing.T) {
	tests := []struct {
		attendance, locationType string
		want                     model.Format
	}{
		{"https://schema.org/OfflineEventAttendanceMode", "", model.FormatInPerson},
		{"https://schema.org/OnlineEventAttendanceMode", "offline", model.FormatRemote},
		{"https://schema.org/MixedEventAttendanceMode", "", model.FormatHybrid},
		{"", "online", model.FormatRemote},
		{"", "", model.FormatUnknown},
	}
	for _, tt := range tests {
		if got := format(tt.attendance, tt.locationType); got != tt.want {
			t.Errorf("format(%q, %q) = %q, want %q", tt.attendance, tt.locationType, got, tt.want)
		}
	}
}

// fixtureRaws monta o Raw de cada entrada de discover.json com a página do
// evento, quando há fixture dela.
func fixtureRaws(t *testing.T) map[string]sources.Raw {
	t.Helper()
	var pg discoverPage
	if err := json.Unmarshal(sourcetest.ReadFile(t, "testdata/discover.json"), &pg); err != nil {
		t.Fatal(err)
	}
	out := map[string]sources.Raw{}
	for _, e := range pg.Entries {
		page, err := os.ReadFile("testdata/event_" + e.Event.Slug + ".html")
		if err != nil && !os.IsNotExist(err) {
			t.Fatal(err)
		}
		it, err := buildItem(e, page)
		if err != nil {
			t.Fatal(err)
		}
		body, err := json.Marshal(it)
		if err != nil {
			t.Fatal(err)
		}
		vol, err := volatileOf(e)
		if err != nil {
			t.Fatal(err)
		}
		out[it.ID] = sources.Raw{SourceID: it.ID, URL: "https://luma.com/" + it.Slug, Body: body, Volatile: vol}
	}
	return out
}

// TestListGlobal: a pesquisa de Lisboa e uma global. O Nova AI Night aparece nas
// duas e só se lê uma vez (sem pedir a página de novo); os outros 3 são novos.
func TestListGlobal(t *testing.T) {
	srv := sourcetest.Server(t, routes)
	s := &Source{APIURL: srv.URL, EventURL: srv.URL, PlaceID: "discplace-mgGFFo5EDdyekyE",
		Query: "hackathon", Global: []string{"hackathon"}, PageSize: 100, MaxPages: 3,
		Now: func() time.Time { return time.Date(2026, 12, 11, 0, 0, 0, 0, time.UTC) }}
	c := sourcetest.Client()
	raws, err := s.List(context.Background(), c)
	if err != nil {
		t.Fatal(err)
	}
	var ids []string
	for _, r := range raws {
		ids = append(ids, r.SourceID)
	}
	want := []string{novaAINight, aiBuildersJan27,
		"evt-8N9NKfEpC6pLNNN", "evt-Y1YqlFj9k7O7wkR", "evt-SNobK27K72BUWEC"}
	if !reflect.DeepEqual(ids, want) {
		t.Errorf("ids = %q, want %q", ids, want)
	}
	// Os 3 globais passam; os rejeitados são os 2 de Lisboa, uma vez cada.
	if got := rejectedIDs(t, s); !reflect.DeepEqual(got, []string{sudoCrime, coworking}) {
		t.Errorf("rejeitados = %q", got)
	}
	// robots + 2 pesquisas + 4 páginas de Lisboa + 3 páginas novas (o repetido não).
	if got := c.Stats().Requests; got != 1+2+4+3 {
		t.Errorf("pedidos = %d, want %d", got, 1+2+4+3)
	}
	byID := map[string]sources.Raw{}
	for _, r := range raws {
		byID[r.SourceID] = r
	}
	h, err := s.Normalize(byID["evt-Y1YqlFj9k7O7wkR"])
	if err != nil {
		t.Fatal(err)
	}
	if h.Name != "Kaoly Hackathon" || h.CountryCode != "FR" || h.Format != model.FormatInPerson {
		t.Errorf("Kaoly: %+v", h)
	}
}

// rejectedIDs devolve os ids que o último List deitou fora, e confirma que cada
// rejeitado tem a regra, um excerto dentro do limite e um Raw que normaliza
// (o ingest tira dele os factos para a tabela rejected).
func rejectedIDs(t *testing.T, s *Source) []string {
	t.Helper()
	var ids []string
	for _, r := range s.Rejected() {
		ids = append(ids, r.Raw.SourceID)
		if r.Rule != sources.RuleNoHackTerm {
			t.Errorf("%s: regra %q", r.Raw.SourceID, r.Rule)
		}
		if n := len([]rune(r.Excerpt)); n > sources.ExcerptMax || r.Raw.Volatile != nil {
			t.Errorf("%s: excerto com %d caracteres, Volatile %s", r.Raw.SourceID, n, r.Raw.Volatile)
		}
		h, err := s.Normalize(r.Raw)
		if err != nil {
			t.Fatalf("%s: %v", r.Raw.SourceID, err)
		}
		sourcetest.MustValidate(t, h)
	}
	return ids
}

// TestRejectedResets: cada List recomeça a lista dos rejeitados.
func TestRejectedResets(t *testing.T) {
	srv := sourcetest.Server(t, routes)
	s := &Source{APIURL: srv.URL, EventURL: srv.URL, PlaceID: "discplace-mgGFFo5EDdyekyE",
		Query: "hackathon", PageSize: 100, MaxPages: 3,
		Now: func() time.Time { return time.Date(2026, 12, 11, 0, 0, 0, 0, time.UTC) }}
	for range 2 {
		if _, err := s.List(context.Background(), sourcetest.Client()); err != nil {
			t.Fatal(err)
		}
	}
	if got := rejectedIDs(t, s); !reflect.DeepEqual(got, []string{sudoCrime, coworking}) {
		t.Errorf("rejeitados depois de 2 List = %q", got)
	}
	// O excerto é o início da descrição do JSON-LD, que o filtro leu.
	for i, prefix := range []string{"Olá, detetives!", "If you are new to Lisbon"} {
		if ex := s.Rejected()[i].Excerpt; !strings.HasPrefix(ex, prefix) {
			t.Errorf("excerto %d = %.40q…, want %q…", i, ex, prefix)
		}
	}
}

// Uma página de evento que falha tira só esse evento (PartialError); as outras
// entram. Antes de 15/12/2026, um 429 numa página fazia falhar o Luma inteiro.
func TestListEventPageFails(t *testing.T) {
	const broken = "/2iwa7ioo" // o Kaoly Hackathon (evt-Y1YqlFj9k7O7wkR)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == broken {
			http.Error(w, "fora", http.StatusNotFound)
			return
		}
		file, ok := routes[r.URL.RequestURI()]
		if !ok {
			http.NotFound(w, r)
			return
		}
		b, err := os.ReadFile(file)
		if err != nil {
			t.Error(err)
		}
		_, _ = w.Write(b)
	}))
	defer srv.Close()
	s := &Source{APIURL: srv.URL, EventURL: srv.URL, PlaceID: "discplace-mgGFFo5EDdyekyE",
		Query: "hackathon", Global: []string{"hackathon"}, PageSize: 100, MaxPages: 3,
		Now: func() time.Time { return time.Date(2026, 12, 11, 0, 0, 0, 0, time.UTC) }}
	raws, err := s.List(context.Background(), sourcetest.Client())
	var pe *sources.PartialError
	if !errors.As(err, &pe) || pe.Failed != 1 {
		t.Fatalf("erro = %v, quero um PartialError com 1 falha", err)
	}
	var ids []string
	for _, r := range raws {
		ids = append(ids, r.SourceID)
	}
	want := []string{novaAINight, aiBuildersJan27, "evt-8N9NKfEpC6pLNNN", "evt-SNobK27K72BUWEC"}
	if !reflect.DeepEqual(ids, want) {
		t.Errorf("ids = %q, want %q", ids, want)
	}
}
