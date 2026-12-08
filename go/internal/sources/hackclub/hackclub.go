package hackclub

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "hackclub"

// eligibility: o Hack Club apresenta a lista como "high school hackathons"
// (hackathons.hackclub.com). É o que a fonte diz de todos os eventos dela.
const eligibility = "high school"

// Source lê a API pública de eventos do Hack Club.
type Source struct {
	URL string // por omissão https://hackathons.hackclub.com/api/events/upcoming/
}

// New devolve a fonte com o URL real. Usa a barra final: sem ela, o servidor
// responde com um redirect para este URL (um pedido a mais).
func New() *Source {
	return &Source{URL: "https://hackathons.hackclub.com/api/events/upcoming/"}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// head são os campos de um evento de que o List precisa.
type head struct {
	ID      string `json:"id"`
	Website string `json:"website"`
}

// List lê os eventos futuros. A API devolve tudo de uma vez (sem paginação).
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	var events []json.RawMessage
	if err := c.GetJSON(ctx, s.URL, &events); err != nil {
		return nil, fmt.Errorf("hackclub: %w", err)
	}
	out := make([]sources.Raw, 0, len(events))
	for i, ev := range events {
		var h head
		if err := json.Unmarshal(ev, &h); err != nil {
			return nil, fmt.Errorf("hackclub: evento %d: %w", i, err)
		}
		if h.ID == "" {
			return nil, fmt.Errorf("hackclub: evento %d sem id", i)
		}
		body, err := cleanBody(ev)
		if err != nil {
			return nil, fmt.Errorf("hackclub: %s: %w", h.ID, err)
		}
		out = append(out, sources.Raw{SourceID: h.ID, URL: strings.TrimSpace(h.Website), Body: body})
	}
	return out, nil
}

// volatile: logo e banner são URLs assinados do Active Storage (e as imagens
// não se usam, regra 7).
var volatile = []string{"logo", "banner"}

func cleanBody(ev json.RawMessage) (json.RawMessage, error) {
	dec := json.NewDecoder(bytes.NewReader(ev))
	dec.UseNumber()
	var m map[string]any
	if err := dec.Decode(&m); err != nil {
		return nil, err
	}
	if m == nil {
		return nil, fmt.Errorf("esperava um objeto JSON")
	}
	for _, k := range volatile {
		delete(m, k)
	}
	return json.Marshal(m) // as chaves de um map saem ordenadas
}

// event são os campos que o Normalize lê do Body.
type event struct {
	ID          string  `json:"id"`
	Name        string  `json:"name"`
	Website     string  `json:"website"`
	Start       string  `json:"start"`
	End         string  `json:"end"`
	City        *string `json:"city"`
	State       *string `json:"state"`
	Country     *string `json:"country"`
	CountryCode *string `json:"countryCode"`
	Virtual     bool    `json:"virtual"`
	Hybrid      bool    `json:"hybrid"`
}

// Normalize implementa sources.Source. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var ev event
	if err := json.Unmarshal(r.Body, &ev); err != nil {
		return model.Hackathon{}, fmt.Errorf("hackclub: %s: %w", r.SourceID, err)
	}
	h := model.Hackathon{
		Source:      name,
		SourceID:    ev.ID,
		Kind:        model.KindHackathon,
		Name:        strings.TrimSpace(ev.Name),
		URL:         strings.TrimSpace(ev.Website),
		Eligibility: eligibility,
	}
	switch {
	case ev.Hybrid:
		h.Format = model.FormatHybrid
	case ev.Virtual:
		h.Format = model.FormatRemote
	default:
		h.Format = model.FormatInPerson
	}
	if h.Format != model.FormatRemote {
		h.Location = joinNonEmpty(str(ev.City), str(ev.State), str(ev.Country))
		if cc := strings.ToUpper(strings.TrimSpace(str(ev.CountryCode))); len(cc) == 2 {
			h.CountryCode = cc
		}
	}
	var err error
	if h.StartsAt, err = timestamp(ev.Start); err != nil {
		return model.Hackathon{}, fmt.Errorf("hackclub: %s: start: %w", ev.ID, err)
	}
	if h.EndsAt, err = timestamp(ev.End); err != nil {
		return model.Hackathon{}, fmt.Errorf("hackclub: %s: end: %w", ev.ID, err)
	}
	return h, nil
}

func timestamp(s string) (string, error) {
	if s == "" {
		return "", nil
	}
	t, err := time.Parse(time.RFC3339, s)
	if err != nil {
		return "", err
	}
	return model.Timestamp(t), nil
}

func str(p *string) string {
	if p == nil {
		return ""
	}
	return *p
}

func joinNonEmpty(parts ...string) string {
	var keep []string
	for _, p := range parts {
		if p = strings.TrimSpace(p); p != "" {
			keep = append(keep, p)
		}
	}
	return strings.Join(keep, ", ")
}
