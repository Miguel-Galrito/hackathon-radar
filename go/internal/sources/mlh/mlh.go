package mlh

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const (
	name = "mlh"
	// publicBase é o site para os links (não para os pedidos, que usam BaseURL).
	publicBase = "https://www.mlh.com"
)

// Source lê a lista de eventos de cada temporada do MLH, no JSON do Inertia
// que vem dentro do HTML (<script data-page="app">).
type Source struct {
	BaseURL  string           // por omissão https://www.mlh.com
	MaxPages int              // teto de páginas por temporada
	Now      func() time.Time // para escolher as temporadas
}

// New devolve a fonte com os URLs reais.
func New() *Source {
	return &Source{BaseURL: publicBase, MaxPages: 10, Now: time.Now}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// seasons são as temporadas a ler. A temporada N vai de cerca de agosto de
// N-1 a julho de N, por isso um evento futuro visto no ano Y está na
// temporada Y ou Y+1. A seguinte só existe quando o MLH a publica (até lá dá
// 404, o que não é erro).
func (s *Source) seasons() []int {
	y := s.Now().Year()
	return []int{y, y + 1}
}

// inertiaPage é a parte do JSON do Inertia que interessa.
type inertiaPage struct {
	Props struct {
		UpcomingEvents []json.RawMessage `json:"upcomingEvents"`
	} `json:"props"`
	ScrollProps struct {
		UpcomingEvents struct {
			NextPage *int `json:"nextPage"`
		} `json:"upcomingEvents"`
	} `json:"scrollProps"`
}

// head são os campos de um evento de que o List precisa.
type head struct {
	ID         string  `json:"id"`
	Slug       string  `json:"slug"`
	WebsiteURL *string `json:"websiteUrl"`
}

// List lê os eventos futuros (upcomingEvents) das temporadas Y e Y+1,
// 24 por página (upcoming_page=N), até nextPage vir a null.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	var out []sources.Raw
	found := 0
	for _, season := range s.seasons() {
		raws, ok, err := s.listSeason(ctx, c, season)
		if err != nil {
			return nil, err
		}
		if !ok {
			slog.Info("mlh: temporada ainda sem página (404)", "season", season)
			continue
		}
		found++
		out = append(out, raws...)
	}
	if found == 0 {
		return nil, fmt.Errorf("mlh: nenhuma temporada encontrada (%v)", s.seasons())
	}
	return out, nil
}

// listSeason devolve ok=false se a temporada não existir (404 na página 1).
func (s *Source) listSeason(ctx context.Context, c *httpx.Client, season int) ([]sources.Raw, bool, error) {
	var out []sources.Raw
	for page := 1; page <= s.MaxPages; page++ {
		u := fmt.Sprintf("%s/seasons/%d/events", s.BaseURL, season)
		if page > 1 {
			u += fmt.Sprintf("?upcoming_page=%d", page)
		}
		resp, err := c.Get(ctx, u, http.Header{"Accept": {"text/html"}})
		var se *httpx.StatusError
		if page == 1 && errors.As(err, &se) && se.Status == http.StatusNotFound {
			return nil, false, nil
		}
		if err != nil {
			return nil, false, fmt.Errorf("mlh: temporada %d, página %d: %w", season, page, err)
		}
		script, ok := extract.ScriptText(resp.Body, "data-page", "app")
		if !ok {
			return nil, false, fmt.Errorf("mlh: temporada %d, página %d: sem <script data-page=\"app\">", season, page)
		}
		var ip inertiaPage
		if err := json.Unmarshal([]byte(script), &ip); err != nil {
			return nil, false, fmt.Errorf("mlh: temporada %d, página %d: JSON do Inertia: %w", season, page, err)
		}
		for i, ev := range ip.Props.UpcomingEvents {
			var h head
			if err := json.Unmarshal(ev, &h); err != nil {
				return nil, false, fmt.Errorf("mlh: temporada %d, página %d, evento %d: %w", season, page, i, err)
			}
			if h.ID == "" {
				return nil, false, fmt.Errorf("mlh: temporada %d, página %d, evento %d sem id", season, page, i)
			}
			body, err := cleanBody(ev)
			if err != nil {
				return nil, false, fmt.Errorf("mlh: %s: %w", h.ID, err)
			}
			out = append(out, sources.Raw{SourceID: h.ID, URL: eventURL(h.WebsiteURL, h.Slug), Body: body})
		}
		if len(ip.Props.UpcomingEvents) == 0 || ip.ScrollProps.UpcomingEvents.NextPage == nil {
			break
		}
		if page == s.MaxPages {
			slog.Warn("mlh: limite de páginas atingido", "season", season, "max_pages", s.MaxPages)
		}
	}
	return out, true, nil
}

// volatile: distance depende de quem pede; as imagens não se usam (regra 7)
// e os nomes dos ficheiros mudam quando são trocadas.
var volatile = []string{"distance", "backgroundUrl", "logoUrl"}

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

// eventURL é o site do próprio evento. Os termos do MLH não deixam
// republicar a seleção deles, por isso o link público vai para o organizador;
// só sem site se usa a página do MLH.
func eventURL(website *string, slug string) string {
	if website != nil {
		w := strings.TrimSpace(*website)
		if strings.HasPrefix(w, "https://") || strings.HasPrefix(w, "http://") {
			return w
		}
	}
	return publicBase + "/events/" + slug
}

// event são os campos que o Normalize lê do Body.
type event struct {
	ID           string  `json:"id"`
	Slug         string  `json:"slug"`
	Name         string  `json:"name"`
	Status       string  `json:"status"`
	StartsAt     string  `json:"startsAt"`
	EndsAt       string  `json:"endsAt"`
	Location     string  `json:"location"`
	FormatType   string  `json:"formatType"`
	WebsiteURL   *string `json:"websiteUrl"`
	CustomFields struct {
		Underserved []string `json:"underserved_types"`
		Focus       []string `json:"hackathon_focus"`
	} `json:"customFields"`
	Venue *struct {
		City    string `json:"city"`
		State   string `json:"state"`
		Country string `json:"country"`
	} `json:"venueAddress"`
	OrganizationName *string `json:"organizationName"`
}

// Normalize implementa sources.Source. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var ev event
	if err := json.Unmarshal(r.Body, &ev); err != nil {
		return model.Hackathon{}, fmt.Errorf("mlh: %s: %w", r.SourceID, err)
	}
	h := model.Hackathon{
		Source:       name,
		SourceID:     ev.ID,
		Kind:         model.KindHackathon,
		Name:         strings.TrimSpace(ev.Name),
		URL:          eventURL(ev.WebsiteURL, ev.Slug),
		SourceStatus: ev.Status,
	}
	switch ev.FormatType {
	case "physical":
		h.Format = model.FormatInPerson
	case "digital", "online", "virtual":
		h.Format = model.FormatRemote
	case "hybrid":
		h.Format = model.FormatHybrid
	}
	if h.Format != model.FormatRemote {
		h.Location = strings.TrimSpace(ev.Location)
		if ev.Venue != nil {
			if h.Location == "" {
				h.Location = joinNonEmpty(ev.Venue.City, ev.Venue.State)
			}
			if cc := strings.ToUpper(strings.TrimSpace(ev.Venue.Country)); len(cc) == 2 {
				h.CountryCode = cc
			}
		}
	}
	if ev.OrganizationName != nil && strings.TrimSpace(*ev.OrganizationName) != "" {
		h.Organizers = []string{strings.TrimSpace(*ev.OrganizationName)}
	}
	var err error
	if h.StartsAt, err = timestamp(ev.StartsAt); err != nil {
		return model.Hackathon{}, fmt.Errorf("mlh: %s: startsAt: %w", ev.ID, err)
	}
	if h.EndsAt, err = timestamp(ev.EndsAt); err != nil {
		return model.Hackathon{}, fmt.Errorf("mlh: %s: endsAt: %w", ev.ID, err)
	}
	// underserved_types são restrições ou focos de público ("Women Only",
	// "High School Students Only"): vão para a elegibilidade, tal como vêm.
	h.Eligibility = strings.Join(trimAll(ev.CustomFields.Underserved), "; ")
	h.Themes = trimAll(ev.CustomFields.Focus)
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

func trimAll(ss []string) []string {
	var out []string
	for _, s := range ss {
		if s = strings.TrimSpace(s); s != "" {
			out = append(out, s)
		}
	}
	return out
}

func joinNonEmpty(parts ...string) string {
	return strings.Join(trimAll(parts), ", ")
}
