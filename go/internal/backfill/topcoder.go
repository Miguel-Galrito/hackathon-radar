package backfill

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Topcoder lê os desafios COMPLETED da API pública v6, do fim mais recente para
// o mais antigo: GET /v6/challenges?status=COMPLETED&sortBy=endDate&sortOrder=desc.
// A 13/12/2026 havia 34 017 [M]; cada página de 100 tem 1,3–1,8 MB (a API não
// deixa escolher os campos), por isso lê-se só até Pages páginas.
//
// Termos (docs/TERMOS.md): ler = cinzento, a favor (uso pessoal); publicar =
// cinzento, contra. O histórico só alimenta o modelo, nunca a página pública.
type Topcoder struct {
	APIURL  string // por omissão https://api.topcoder.com
	SiteURL string // por omissão https://www.topcoder.com
	PerPage int
	Pages   int
}

// NewTopcoder devolve a fonte com os URLs reais.
func NewTopcoder(pages int) *Topcoder {
	return &Topcoder{APIURL: "https://api.topcoder.com", SiteURL: "https://www.topcoder.com", PerPage: 100, Pages: pages}
}

// Name implementa Source.
func (t *Topcoder) Name() string { return "topcoder" }

// tcChallenge são os campos lidos. Ficam de fora as descrições, os vencedores
// (handles de pessoas), os revisores e quem criou o desafio.
type tcChallenge struct {
	ID               string            `json:"id"`
	Name             string            `json:"name"`
	Status           string            `json:"status"`
	StartDate        string            `json:"startDate"`
	EndDate          string            `json:"endDate"`
	NumOfRegistrants *int              `json:"numOfRegistrants"`
	NumOfSubmitters  *int              `json:"numOfSubmitters"`
	NumOfSubmissions *int              `json:"numOfSubmissions"`
	Groups           []json.RawMessage `json:"groups"`
	Track            struct {
		Name string `json:"name"`
	} `json:"track"`
	Type struct {
		Name string `json:"name"`
	} `json:"type"`
	Task struct {
		IsTask bool `json:"isTask"`
	} `json:"task"`
	Metadata []struct {
		Name  string          `json:"name"`
		Value json.RawMessage `json:"value"`
	} `json:"metadata"`
	PrizeSets []struct {
		Type   string `json:"type"`
		Prizes []struct {
			Type  string  `json:"type"`
			Value float64 `json:"value"`
		} `json:"prizes"`
	} `json:"prizeSets"`
}

var reTCTest = regexp.MustCompile(`(?i)^\s*(test|sanity test|dummy)\b`)

// skip diz porque é que um desafio fica de fora ("" se entra). Os "fun
// challenges" entram: são os Marathon Matches sem prémio em dinheiro, que valem
// pontos de rating, e também têm inscritos e submissões a sério.
func (c tcChallenge) skip() string {
	switch {
	case !strings.EqualFold(c.Status, "COMPLETED"):
		return "estado " + c.Status
	case c.Task.IsTask:
		return "tarefa atribuída"
	case len(c.Groups) > 0:
		return "grupo privado"
	case reTCTest.MatchString(c.Name):
		return "nome de teste"
	case c.NumOfRegistrants == nil || *c.NumOfRegistrants <= 0:
		return "sem inscritos"
	case c.NumOfSubmitters == nil && c.NumOfSubmissions == nil:
		return "sem contagem de submissões"
	}
	for _, m := range c.Metadata {
		if m.Name == "is_test_challenge" && strings.EqualFold(strings.Trim(string(m.Value), `"`), "true") {
			return "nome de teste"
		}
	}
	if _, err := time.Parse(time.RFC3339, c.EndDate); err != nil {
		return "sem data de fim"
	}
	return ""
}

// placement são os prémios de classificação em USD (os de copiloto e de
// revisão não são para quem compete).
func (c tcChallenge) placement() []float64 {
	var out []float64
	for _, ps := range c.PrizeSets {
		if !strings.EqualFold(ps.Type, "PLACEMENT") {
			continue
		}
		for _, p := range ps.Prizes {
			if strings.EqualFold(p.Type, "USD") && p.Value > 0 {
				out = append(out, p.Value)
			}
		}
	}
	return out
}

func (t *Topcoder) event(c tcChallenge) model.PastEvent {
	e := model.PastEvent{
		Source: t.Name(), SourceID: c.ID, Kind: model.KindHackathon,
		Category: c.Track.Name + "/" + c.Type.Name, Name: strings.TrimSpace(c.Name),
		URL:          t.SiteURL + "/challenges/" + url.PathEscape(c.ID),
		Registrants:  *c.NumOfRegistrants,
		Submitters:   c.NumOfSubmitters,
		Submissions:  c.NumOfSubmissions,
		SourceStatus: c.Status,
	}
	if strings.EqualFold(c.Track.Name, "Data Science") || strings.EqualFold(c.Type.Name, "Marathon Match") {
		e.Kind = model.KindMLCompetition
	}
	e.StartsAt, _ = utc(c.StartDate)
	e.EndsAt, _ = utc(c.EndDate)
	if p := c.placement(); len(p) > 0 {
		var sum float64
		for _, v := range p {
			sum += v
		}
		e.PrizeTotal, e.PrizeCurrency, e.PrizeCount = model.Ptr(int64(sum)), "USD", model.Ptr(len(p))
	}
	return e
}

// Fetch implementa Source: lê até Pages páginas, ou até uma página incompleta.
func (t *Topcoder) Fetch(ctx context.Context, c *httpx.Client) ([]model.PastEvent, map[string]int, error) {
	skipped := map[string]int{}
	var out []model.PastEvent
	for page := 1; page <= t.Pages; page++ {
		u := fmt.Sprintf("%s/v6/challenges?status=COMPLETED&sortBy=endDate&sortOrder=desc&perPage=%d&page=%d",
			t.APIURL, t.PerPage, page)
		resp, err := c.Get(ctx, u, http.Header{"Accept": {"application/json"}})
		if err != nil {
			return nil, skipped, fmt.Errorf("topcoder: página %d: %w", page, err)
		}
		var items []tcChallenge
		if err := json.Unmarshal(resp.Body, &items); err != nil {
			return nil, skipped, fmt.Errorf("topcoder: página %d: JSON inválido: %w", page, err)
		}
		for _, ch := range items {
			if ch.ID == "" {
				return nil, skipped, fmt.Errorf("topcoder: página %d: desafio sem id", page)
			}
			if why := ch.skip(); why != "" {
				skipped[why]++
				continue
			}
			out = append(out, t.event(ch))
		}
		if len(items) < t.PerPage {
			break
		}
	}
	return out, skipped, nil
}

// utc converte RFC 3339 (com fração de segundos ou fuso) para RFC 3339 em UTC.
func utc(s string) (string, bool) {
	s = strings.TrimSpace(s)
	if s == "" {
		return "", false
	}
	t, err := time.Parse(time.RFC3339, s)
	if err != nil {
		return "", false
	}
	return model.Timestamp(t), true
}
