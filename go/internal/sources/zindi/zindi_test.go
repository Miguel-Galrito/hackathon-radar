package zindi

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// As fixtures foram gravadas a 8/12/2026 com `radar fetch`. As de detalhe
// (detail_*.json) foram cortadas: tirei rules, pages, datafiles e as imagens
// (cada detalhe real tinha ~100 KB, quase tudo regras e descrição), e o JSON
// continua válido.
var fixedNow = time.Date(2026, 12, 8, 14, 0, 0, 0, time.UTC)

// openIDs são as 10 competições abertas na fixture list_p0_pp50.json.
var openIDs = []string{
	"amd-global-physical-ai-safety-challenge",
	"hotosm-african-highway-segmentation",
	"dischem-product-data-entichment-challenge",
	"french-embassy-underwater-vessel-noise-challenge",
	"frugal-tonal-asr-challenge-for-fongbe",
	"GenAI-for-Good-Challenge",
	"telcoretrieve-challenge-unlocking-telco-knowledge",
	"ai-agents-for-ran-challenge",
	"green-rising-methane-innovation-challenge",
	"farmedge-tinyml-challenge",
}

func routes(list map[string]string) map[string]string {
	r := map[string]string{}
	for uri, f := range list {
		r[uri] = filepath.Join("testdata", f)
	}
	for _, id := range openIDs {
		r["/v1/competitions/"+id] = filepath.Join("testdata", "detail_"+id+".json")
	}
	return r
}

func newTestSource(base string, perPage int) *Source {
	return &Source{
		APIURL: base, SiteURL: "https://zindi.world",
		PerPage: perPage, MaxPages: 5,
		Now: func() time.Time { return fixedNow },
	}
}

func TestList(t *testing.T) {
	tests := []struct {
		name    string
		perPage int
		list    map[string]string
	}{
		{
			// Uma página com as 10 abertas e 40 fechadas: as fechadas saem e,
			// com open_count atingido, não se pede a página 1.
			name: "uma página, filtra as fechadas", perPage: 50,
			list: map[string]string{"/v1/competitions?page=0&per_page=50": "list_p0_pp50.json"},
		},
		{
			// 5 por página: as 10 abertas ocupam as páginas 0 e 1; pára aí por
			// causa do open_count, sem pedir a página 2 (o servidor falharia o
			// teste com um pedido sem fixture).
			name: "paginação pára no open_count", perPage: 5,
			list: map[string]string{
				"/v1/competitions?page=0&per_page=5": "list_p0_pp5.json",
				"/v1/competitions?page=1&per_page=5": "list_p1_pp5.json",
			},
		},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			srv := sourcetest.Server(t, routes(tc.list))
			s := newTestSource(srv.URL, tc.perPage)
			raws, err := s.List(context.Background(), sourcetest.Client())
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, r := range raws {
				ids = append(ids, r.SourceID)
				if want := "https://zindi.world/competitions/" + r.SourceID; r.URL != want {
					t.Errorf("URL = %q, quero %q", r.URL, want)
				}
				for _, vol := range []string{`"image"`, `"is_participant"`, `"rules"`, `"pages"`, `participations_count"`, `"max_rank"`} {
					if strings.Contains(string(r.Body), vol) {
						t.Errorf("%s: Body tem o campo volátil ou pesado %s", r.SourceID, vol)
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
				if h.Participants == nil {
					t.Errorf("%s: Participants vazio", r.SourceID)
				}
			}
			slices.Sort(ids)
			want := slices.Clone(openIDs)
			slices.Sort(want)
			if !slices.Equal(ids, want) {
				t.Errorf("ids = %v\nquero %v", ids, want)
			}
		})
	}
}

// Um detalhe que falha (aqui, 404) tira só esse item. O sourcetest.Server
// trata um pedido sem fixture como erro do teste; como aqui o 404 é o que se
// quer simular, este teste usa um servidor próprio.
func TestListDetailFails(t *testing.T) {
	r := routes(map[string]string{"/v1/competitions?page=0&per_page=50": "list_p0_pp50.json"})
	const missing = "/v1/competitions/farmedge-tinyml-challenge"
	delete(r, missing)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		f, ok := r[req.URL.RequestURI()]
		if !ok {
			if req.URL.Path != "/robots.txt" && req.URL.Path != missing {
				t.Errorf("pedido inesperado: %s", req.URL.RequestURI())
			}
			http.NotFound(w, req)
			return
		}
		http.ServeFile(w, req, f)
	}))
	defer srv.Close()
	raws, err := newTestSource(srv.URL, 50).List(context.Background(), sourcetest.Client())
	var pe *sources.PartialError
	if !errors.As(err, &pe) || pe.Failed != 1 {
		t.Fatalf("err = %v, quero um *sources.PartialError com 1 falha", err)
	}
	if len(raws) != len(openIDs)-1 {
		t.Fatalf("%d itens, quero %d", len(raws), len(openIDs)-1)
	}
	for _, raw := range raws {
		if raw.SourceID == "farmedge-tinyml-challenge" {
			t.Error("o item com o detalhe em falta não devia vir")
		}
	}
}

func rawFor(t *testing.T, id string) sources.Raw {
	t.Helper()
	var lp listPage
	if err := json.Unmarshal(sourcetest.ReadFile(t, filepath.Join("testdata", "list_p0_pp50.json")), &lp); err != nil {
		t.Fatal(err)
	}
	var d struct {
		Data detail `json:"data"`
	}
	b, err := os.ReadFile(filepath.Join("testdata", "detail_"+id+".json"))
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(b, &d); err != nil {
		t.Fatal(err)
	}
	for _, it := range lp.Data {
		if it.ID == id {
			r, err := New().raw(it, d.Data)
			if err != nil {
				t.Fatal(err)
			}
			return r
		}
	}
	t.Fatalf("%s não está na fixture", id)
	return sources.Raw{}
}

func TestNormalize(t *testing.T) {
	tests := []struct {
		id   string
		want model.Hackathon
	}{
		{
			id: "telcoretrieve-challenge-unlocking-telco-knowledge",
			want: model.Hackathon{
				Source: "zindi", SourceID: "telcoretrieve-challenge-unlocking-telco-knowledge",
				Kind: model.KindMLCompetition, Name: "TelcoRetrieve Challenge: Unlocking Telco Knowledge",
				URL:                  "https://zindi.world/competitions/telcoretrieve-challenge-unlocking-telco-knowledge",
				Organizers:           []string{"ITU"},
				StartsAt:             "2026-11-13T12:00:00Z",
				EndsAt:               "2027-01-13T22:55:00Z",
				RegistrationDeadline: "2027-01-06T23:59:00Z",
				SubmissionDeadline:   "2027-01-13T22:25:00Z",
				PrizeTotal:           model.Ptr[int64](25000), PrizeCurrency: "EUR",
				Participants: model.Ptr(891), TeamMax: model.Ptr(3),
				Themes:       []string{"Telecommunication", "Retrieval-Augmented Generation (RAG)", "NLP", "LLM fine-tuning"},
				SourceStatus: "open",
			},
		},
		{
			id: "GenAI-for-Good-Challenge",
			want: model.Hackathon{
				Source: "zindi", SourceID: "GenAI-for-Good-Challenge",
				Kind: model.KindMLCompetition, Name: "GenAI for Good Challenge: Cities Edition (Phase 1 Technical Assessment)",
				URL:                "https://zindi.world/competitions/GenAI-for-Good-Challenge",
				Organizers:         []string{"IEEE Humanitarian Technologies x UNDP"},
				StartsAt:           "2026-11-05T16:30:00Z",
				EndsAt:             "2026-12-14T04:59:00Z",
				SubmissionDeadline: "2026-12-14T04:29:00Z",
				PrizeTotal:         model.Ptr[int64](40000), PrizeCurrency: "USD",
				Participants: model.Ptr(1130), TeamMax: model.Ptr(10),
				Themes: []string{"Transportation", "Environment", "Energy", "Urban planning",
					"Natural Language Processing", "Generative AI", "Questioning and Answering"},
				SourceStatus: "open",
			},
		},
	}
	s := New()
	for _, tc := range tests {
		t.Run(tc.id, func(t *testing.T) {
			got, err := s.Normalize(rawFor(t, tc.id))
			if err != nil {
				t.Fatal(err)
			}
			sourcetest.MustValidate(t, got)
			gb, _ := json.Marshal(got)
			wb, _ := json.Marshal(tc.want)
			if string(gb) != string(wb) {
				t.Errorf("Normalize:\n tenho %s\n quero %s", gb, wb)
			}
		})
	}
}

func TestKeep(t *testing.T) {
	future := "2027-01-01T00:00:00.000Z"
	past := "2026-01-01T00:00:00.000Z"
	tests := []struct {
		name string
		it   item
		want bool
	}{
		{"aberta", item{Open: true, StartTime: &past}, true},
		{"fechada, já começou", item{Open: false, StartTime: &past}, false},
		{"ainda por abrir", item{Open: false, StartTime: &future}, true},
		{"fechada, sem início", item{Open: false}, false},
	}
	for _, tc := range tests {
		if got := tc.it.keep(fixedNow); got != tc.want {
			t.Errorf("%s: keep = %v, quero %v", tc.name, got, tc.want)
		}
	}
}

// Os inscritos vêm do Volatile: o mesmo Body com contagens diferentes dá o
// mesmo Body (e por isso o mesmo content_hash), e sem Volatile fica vazio.
func TestVolatile(t *testing.T) {
	r := rawFor(t, "telcoretrieve-challenge-unlocking-telco-knowledge")
	other := r
	other.Volatile = json.RawMessage(`{"participants":999}`)
	none := r
	none.Volatile = nil
	tests := []struct {
		name string
		raw  sources.Raw
		want *int
	}{
		{"fixture", r, model.Ptr(891)},
		{"outra contagem", other, model.Ptr(999)},
		{"sem volatile", none, nil},
	}
	s := New()
	for _, tc := range tests {
		h, err := s.Normalize(tc.raw)
		if err != nil {
			t.Fatal(err)
		}
		if (h.Participants == nil) != (tc.want == nil) || (h.Participants != nil && *h.Participants != *tc.want) {
			t.Errorf("%s: Participants = %v, quero %v", tc.name, h.Participants, tc.want)
		}
	}
}
