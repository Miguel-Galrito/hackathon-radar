package tecnico

import (
	"context"
	"encoding/json"
	"encoding/xml"
	"reflect"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/sourcetest"
)

// As fixtures são as páginas 1 e 2 reais do feed (8/12/2026), cortadas: ficaram
// 10 dos 18 itens da página 1 e 4 dos 18 da página 2. Saíram os itens com
// nomes de oradores, os <dc:creator> (utilizadores do backoffice), os emails e
// um nome próprio no texto. A ordem e as datas são as originais.
var routes = map[string]string{
	"/pt/eventos/feed/":         "testdata/feed_p1.xml",
	"/pt/eventos/feed/?paged=2": "testdata/feed_p2.xml",
}

const tecStormID = "240678"

func TestList(t *testing.T) {
	tests := []struct {
		name     string
		now      time.Time
		maxPages int
		wantIDs  []string
		wantReqs int // robots.txt + páginas
	}{
		{
			// A página 2 começa a 9/12 e acaba a 24/11 (mais de 7 dias antes):
			// para aí. A feira de 5 a 8/12 ainda está a decorrer, mas não é um
			// hackathon; só fica o TecStorm.
			name: "duas páginas e para nos eventos antigos", maxPages: 5,
			now:     time.Date(2026, 12, 8, 14, 0, 0, 0, time.UTC),
			wantIDs: []string{tecStormID}, wantReqs: 3,
		},
		{
			name: "teto de páginas", maxPages: 1,
			now:     time.Date(2026, 12, 8, 14, 0, 0, 0, time.UTC),
			wantIDs: []string{tecStormID}, wantReqs: 2,
		},
		{
			// A 17/4 o TecStorm (16 a 18/4) já começou mas ainda não acabou.
			name: "evento de vários dias a decorrer", maxPages: 5,
			now:     time.Date(2027, 4, 17, 10, 0, 0, 0, time.UTC),
			wantIDs: []string{tecStormID}, wantReqs: 2,
		},
		{
			name: "depois do TecStorm não sobra nenhum hackathon", maxPages: 5,
			now:     time.Date(2027, 4, 19, 10, 0, 0, 0, time.UTC),
			wantIDs: nil, wantReqs: 2,
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			srv := sourcetest.Server(t, routes)
			c := sourcetest.Client()
			s := &Source{FeedURL: srv.URL + "/pt/eventos/feed/", MaxPages: tt.maxPages,
				Now: func() time.Time { return tt.now }}
			raws, err := s.List(context.Background(), c)
			if err != nil {
				t.Fatal(err)
			}
			var ids []string
			for _, r := range raws {
				ids = append(ids, r.SourceID)
			}
			if !reflect.DeepEqual(ids, tt.wantIDs) {
				t.Errorf("ids = %q, want %q", ids, tt.wantIDs)
			}
			if got := c.Stats().Requests; got != tt.wantReqs {
				t.Errorf("pedidos = %d, want %d", got, tt.wantReqs)
			}
		})
	}
	if !New().AllowEmpty() {
		t.Error("o Técnico pode ficar sem hackathons: AllowEmpty devia ser verdadeiro")
	}
}

func TestNormalize(t *testing.T) {
	byID := fixtureRaws(t)
	tests := []struct {
		id   string
		want model.Hackathon
	}{
		{tecStormID, model.Hackathon{
			Source: "tecnico", SourceID: tecStormID, Kind: model.KindHackathon,
			Name:     "Maratona Tecnológica TecStorm’27",
			URL:      "https://tecnico.ulisboa.pt/pt/eventos/maratona-tecnologica-tecstorm27/",
			Format:   model.FormatInPerson,
			Location: "Sede da Fidelidade, Lisboa",
			StartsAt: "2027-04-16", EndsAt: "2027-04-18", // "Data: De 16 a 18 de abril"
		}},
		{"232667", model.Hackathon{ // cabeçalho com "Data:" dentro do <strong>
			Source: "tecnico", SourceID: "232667", Kind: model.KindHackathon,
			Name:     "Sessão Solene do XVIII Dia da Graduação do Técnico",
			URL:      "https://tecnico.ulisboa.pt/pt/eventos/sessao-solene-do-xviii-dia-da-graduacao-do-tecnico/",
			Format:   model.FormatInPerson,
			Location: "Aula Magna – Reitoria da Universidade de Lisboa",
			StartsAt: "2027-04-03",
		}},
		{"240395", model.Hackathon{
			Source: "tecnico", SourceID: "240395", Kind: model.KindHackathon,
			Name:     "Participação do Técnico na Feira Internacional de Minerais, Gemas e Fósseis de Lisboa",
			URL:      "https://tecnico.ulisboa.pt/pt/eventos/participacao-do-tecnico-na-feira-internacional-de-minerais-gemas-e-fosseis-de-lisboa/",
			Format:   model.FormatInPerson,
			Location: "Museu Nacional de História Natural e da Ciência da Universidade de Lisboa",
			StartsAt: "2026-12-05", EndsAt: "2026-12-08",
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

	var it item
	if err := json.Unmarshal(byID[tecStormID].Body, &it); err != nil {
		t.Fatal(err)
	}
	if want := []string{"https://www.tecstorm.pt/"}; !reflect.DeepEqual(it.MoreInfo, want) {
		t.Errorf("more_info = %q, want %q", it.MoreInfo, want)
	}
}

// TestNormalizeTodos passa todos os itens das fixtures pelo Normalize e pelo
// Validate, também os que o filtro deixa de fora.
func TestNormalizeTodos(t *testing.T) {
	byID := fixtureRaws(t)
	if len(byID) != 14 {
		t.Fatalf("itens nas fixtures = %d, want 14", len(byID))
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

func TestEndDate(t *testing.T) {
	tests := []struct {
		data, start, want string
	}{
		{"De 16 a 18 de abril", "2027-04-16", "2027-04-18"},
		{"De 30 de abril a 2 de maio", "2027-04-30", "2027-05-02"},
		{"De 28 de dezembro a 3 de janeiro", "2026-12-28", "2027-01-03"},
		{"De 5 a 8 de dezembro de 2026", "2026-12-05", "2026-12-08"},
		{"21 de maio", "2027-05-21", ""},
		{"9 e 23 de janeiro, 13 e 27 de fevereiro", "2027-01-09", ""},
		{"De 30 a 31 de fevereiro", "2027-02-30", ""}, // dia impossível
	}
	for _, tt := range tests {
		it := item{Date: tt.start, Fields: map[string]string{"data": tt.data}}
		if got := endDate(it); got != tt.want {
			t.Errorf("endDate(%q, %s) = %q, want %q", tt.data, tt.start, got, tt.want)
		}
	}
}

func TestSoldOut(t *testing.T) {
	body, _ := json.Marshal(item{ID: "1", Title: "Explica-me como se tivesse 5 anos [Esgotado]",
		Link: "https://tecnico.ulisboa.pt/pt/eventos/x/", Date: "2027-05-12"})
	h, err := New().Normalize(sources.Raw{SourceID: "1", Body: body})
	if err != nil {
		t.Fatal(err)
	}
	if h.Name != "Explica-me como se tivesse 5 anos" || h.SourceStatus != "esgotado" {
		t.Errorf("nome %q, estado %q", h.Name, h.SourceStatus)
	}
}

func fixtureRaws(t *testing.T) map[string]sources.Raw {
	t.Helper()
	out := map[string]sources.Raw{}
	for _, f := range []string{"testdata/feed_p1.xml", "testdata/feed_p2.xml"} {
		var feed rss
		if err := xml.Unmarshal(sourcetest.ReadFile(t, f), &feed); err != nil {
			t.Fatal(err)
		}
		for _, ri := range feed.Items {
			it, err := parseItem(ri)
			if err != nil {
				t.Fatal(err)
			}
			body, err := json.Marshal(it)
			if err != nil {
				t.Fatal(err)
			}
			out[it.ID] = sources.Raw{SourceID: it.ID, URL: it.Link, Body: body}
		}
	}
	return out
}
