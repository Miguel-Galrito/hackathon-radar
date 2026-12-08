package topcoder

import (
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "topcoder"

// minPrizeUSD: abaixo disto o prémio é um valor de enchimento (os rascunhos
// e os testes vêm com prémios de $1), não um prémio a sério.
const minPrizeUSD = 10

// Source lê GET /v6/challenges?status=ACTIVE, página a página.
type Source struct {
	APIURL   string // por omissão https://api.topcoder.com
	SiteURL  string // base das páginas públicas, por omissão https://www.topcoder.com
	PerPage  int
	MaxPages int
}

// New devolve a fonte com os URLs reais.
func New() *Source {
	return &Source{
		APIURL:   "https://api.topcoder.com",
		SiteURL:  "https://www.topcoder.com",
		PerPage:  100,
		MaxPages: 10,
	}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// AllowEmpty implementa sources.EmptyOK: sem login, pode não haver nenhum
// desafio ativo público (foi o que se viu a 8/12/2026).
func (s *Source) AllowEmpty() bool { return true }

// challenge são os campos da API que interessam. Ficam de fora os que mudam
// sem o desafio mudar (numOfSubmissions, updated, numOfPosts…) e os que têm
// dados pessoais (createdBy, updatedBy, winners, approvalApprovedBy).
type challenge struct {
	ID                  string            `json:"id"`
	Name                string            `json:"name"`
	Status              string            `json:"status"`
	StartDate           string            `json:"startDate"`
	EndDate             string            `json:"endDate"`
	RegistrationEndDate string            `json:"registrationEndDate"`
	SubmissionEndDate   string            `json:"submissionEndDate"`
	NumOfRegistrants    *int              `json:"numOfRegistrants"`
	Tags                []string          `json:"tags"`
	Groups              []json.RawMessage `json:"groups"`
	FunChallenge        bool              `json:"funChallenge"`
	Type                struct {
		Name string `json:"name"`
	} `json:"type"`
	Track struct {
		Name string `json:"name"`
	} `json:"track"`
	Task struct {
		IsTask bool `json:"isTask"`
	} `json:"task"`
	Metadata []struct {
		Name  string          `json:"name"`
		Value json.RawMessage `json:"value"`
	} `json:"metadata"`
	Skills []struct {
		Name string `json:"name"`
	} `json:"skills"`
	PrizeSets []struct {
		Type   string `json:"type"`
		Prizes []struct {
			Type  string  `json:"type"`
			Value float64 `json:"value"`
		} `json:"prizes"`
	} `json:"prizeSets"`
}

// volatile é o Raw.Volatile: os inscritos, que crescem ao longo do dia.
type volatile struct {
	Participants *int `json:"participants,omitempty"`
}

// body é o Raw.Body: só factos do desafio (os inscritos vão para o Volatile). Os prémios ficam só os de
// classificação (PLACEMENT) em USD; os de COPILOT e de revisão não são para
// quem compete.
type body struct {
	ID                  string   `json:"id"`
	Name                string   `json:"name"`
	Status              string   `json:"status"`
	Type                string   `json:"type"`
	Track               string   `json:"track"`
	StartDate           string   `json:"start_date"`
	EndDate             string   `json:"end_date"`
	RegistrationEndDate string   `json:"registration_end_date"`
	SubmissionEndDate   string   `json:"submission_end_date"`
	PlacementPrizesUSD  []int64  `json:"placement_prizes_usd"`
	Tags                []string `json:"tags,omitempty"`
	Skills              []string `json:"skills,omitempty"`
}

func (c challenge) placementUSD() []int64 {
	var out []int64
	for _, ps := range c.PrizeSets {
		if !strings.EqualFold(ps.Type, "PLACEMENT") {
			continue
		}
		for _, p := range ps.Prizes {
			if strings.EqualFold(p.Type, "USD") && p.Value > 0 {
				out = append(out, int64(p.Value))
			}
		}
	}
	return out
}

func sum(xs []int64) int64 {
	var t int64
	for _, x := range xs {
		t += x
	}
	return t
}

var reTestName = regexp.MustCompile(`(?i)^\s*(test|sanity test|dummy)\b`)

// junk diz porque é que um desafio fica de fora ("" se fica dentro).
func (c challenge) junk() string {
	switch {
	case !strings.EqualFold(c.Status, "ACTIVE"):
		return "estado " + c.Status
	case c.Task.IsTask:
		return "tarefa atribuída"
	case len(c.Groups) > 0:
		return "grupo privado"
	case reTestName.MatchString(c.Name):
		return "nome de teste"
	case sum(c.placementUSD()) < minPrizeUSD:
		return "sem prémio em dinheiro"
	}
	for _, m := range c.Metadata {
		if m.Name == "is_test_challenge" && strings.EqualFold(strings.Trim(string(m.Value), `"`), "true") {
			return "is_test_challenge"
		}
	}
	return ""
}

func (c challenge) body() body {
	b := body{
		ID: c.ID, Name: strings.TrimSpace(c.Name), Status: c.Status,
		Type: c.Type.Name, Track: c.Track.Name,
		StartDate: c.StartDate, EndDate: c.EndDate,
		RegistrationEndDate: c.RegistrationEndDate, SubmissionEndDate: c.SubmissionEndDate,
		PlacementPrizesUSD: c.placementUSD(),
		Tags:               c.Tags,
	}
	for _, sk := range c.Skills {
		b.Skills = append(b.Skills, sk.Name)
	}
	return b
}

// List percorre as páginas de desafios ACTIVE até não haver próxima (Link
// rel=next, X-Total-Pages ou uma página incompleta) ou até MaxPages.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	var out []sources.Raw
	dropped := map[string]int{}
	for page := 1; ; page++ {
		if page > s.MaxPages {
			slog.Warn("topcoder: limite de páginas atingido", "max_pages", s.MaxPages)
			break
		}
		u := fmt.Sprintf("%s/v6/challenges?status=ACTIVE&perPage=%d&page=%d", s.APIURL, s.PerPage, page)
		resp, err := c.Get(ctx, u, http.Header{"Accept": {"application/json"}})
		if err != nil {
			return nil, fmt.Errorf("topcoder: página %d: %w", page, err)
		}
		var items []challenge
		if err := json.Unmarshal(resp.Body, &items); err != nil {
			return nil, fmt.Errorf("topcoder: página %d: JSON inválido: %w", page, err)
		}
		for _, ch := range items {
			if ch.ID == "" {
				return nil, fmt.Errorf("topcoder: página %d: desafio sem id", page)
			}
			if why := ch.junk(); why != "" {
				dropped[why]++
				continue
			}
			raw, err := s.raw(ch)
			if err != nil {
				return nil, err
			}
			out = append(out, raw)
		}
		if !hasNext(resp.Header, page, len(items), s.PerPage) {
			break
		}
	}
	if len(dropped) > 0 {
		slog.Info("topcoder: desafios filtrados", "porquê", dropped, "dentro", len(out))
	}
	return out, nil
}

// raw monta o registo: os factos no Body, os inscritos no Volatile.
func (s *Source) raw(ch challenge) (sources.Raw, error) {
	r := sources.Raw{SourceID: ch.ID, URL: s.SiteURL + "/challenges/" + url.PathEscape(ch.ID)}
	var err error
	if r.Body, err = json.Marshal(ch.body()); err != nil {
		return sources.Raw{}, fmt.Errorf("topcoder: %s: %w", ch.ID, err)
	}
	if ch.NumOfRegistrants != nil {
		if r.Volatile, err = json.Marshal(volatile{Participants: ch.NumOfRegistrants}); err != nil {
			return sources.Raw{}, fmt.Errorf("topcoder: %s: %w", ch.ID, err)
		}
	}
	return r, nil
}

// hasNext decide se há outra página: primeiro o Link (rel="next"), depois o
// X-Total-Pages e, sem cabeçalhos, se a página veio cheia.
func hasNext(h http.Header, page, n, perPage int) bool {
	if n == 0 {
		return false
	}
	if link := h.Get("Link"); link != "" {
		return strings.Contains(link, `rel="next"`)
	}
	if tp, err := strconv.Atoi(h.Get("X-Total-Pages")); err == nil {
		return page < tp
	}
	return n >= perPage
}

// Normalize implementa sources.Source. É pura: só lê r.Body.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var b body
	if err := json.Unmarshal(r.Body, &b); err != nil {
		return model.Hackathon{}, fmt.Errorf("topcoder: body inválido: %w", err)
	}
	var v volatile
	if len(r.Volatile) > 0 {
		if err := json.Unmarshal(r.Volatile, &v); err != nil {
			return model.Hackathon{}, fmt.Errorf("topcoder: volatile inválido: %w", err)
		}
	}
	h := model.Hackathon{
		Source:       name,
		SourceID:     b.ID,
		Kind:         model.KindHackathon,
		Name:         b.Name,
		URL:          r.URL,
		Participants: v.Participants,
		Themes:       themes(b.Tags, b.Skills),
		SourceStatus: b.Status,
	}
	if strings.EqualFold(b.Track, "Data Science") || strings.EqualFold(b.Type, "Marathon Match") {
		h.Kind = model.KindMLCompetition
	}
	var err error
	for _, f := range []struct {
		dst      *string
		src, col string
	}{
		{&h.StartsAt, b.StartDate, "startDate"},
		{&h.EndsAt, b.EndDate, "endDate"},
		{&h.RegistrationDeadline, b.RegistrationEndDate, "registrationEndDate"},
		{&h.SubmissionDeadline, b.SubmissionEndDate, "submissionEndDate"},
	} {
		if *f.dst, err = timestamp(f.src); err != nil {
			return model.Hackathon{}, fmt.Errorf("topcoder: %s: %s: %w", b.ID, f.col, err)
		}
	}
	if len(b.PlacementPrizesUSD) > 0 {
		h.PrizeTotal = model.Ptr(sum(b.PlacementPrizesUSD))
		h.PrizeCurrency = "USD"
		h.PrizeCashCount = model.Ptr(len(b.PlacementPrizesUSD))
	}
	return h, nil
}

func timestamp(s string) (string, error) {
	s = strings.TrimSpace(s)
	if s == "" {
		return "", nil
	}
	t, err := time.Parse(time.RFC3339, s)
	if err != nil {
		return "", err
	}
	return model.Timestamp(t), nil
}

// themes junta as etiquetas e as competências, sem repetidos.
func themes(lists ...[]string) []string {
	var out []string
	seen := map[string]bool{}
	for _, l := range lists {
		for _, t := range l {
			t = strings.TrimSpace(t)
			k := strings.ToLower(t)
			if t == "" || seen[k] {
				continue
			}
			seen[k] = true
			out = append(out, t)
		}
	}
	return out
}
