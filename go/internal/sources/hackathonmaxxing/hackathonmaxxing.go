package hackathonmaxxing

import (
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/url"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const sourceName = "hackathonmaxxing"

// Source lê os eventos de uma cidade do hackathonmaxxing.
type Source struct {
	BaseURL  string // https://www.hackathonmaxxing.com
	City     string // slug da cidade na API (lisbon)
	PageSize int    // eventos por página; a API aceita até 500
	MaxPages int    // teto de páginas por run, contra ciclos na paginação
	Now      func() time.Time
}

// New devolve a fonte com os URLs reais, para Lisboa.
func New() *Source {
	return &Source{
		BaseURL:  "https://www.hackathonmaxxing.com",
		City:     "lisbon",
		PageSize: 100,
		MaxPages: 5,
		Now:      time.Now,
	}
}

func init() { sources.Register(New()) }

// Name devolve o nome curto da fonte.
func (s *Source) Name() string { return sourceName }

// AllowEmpty: a cidade traz sobretudo meetups e workshops, por isso pode haver
// semanas sem nenhum hackathon depois do filtro. A falha a sério (a API não
// devolver eventos nenhuns) é apanhada no List, que aí devolve erro.
func (s *Source) AllowEmpty() bool { return true }

// page é uma página da API /{cidade}.json.
type page struct {
	Total  int               `json:"total"`
	Count  int               `json:"count"`
	Events []json.RawMessage `json:"events"`
	Links  struct {
		Next string `json:"next"`
	} `json:"links"`
}

// event são os campos de um evento que o adaptador usa.
type event struct {
	ID          string          `json:"id"`
	Title       string          `json:"title"`
	Start       string          `json:"start"`
	End         string          `json:"end"`
	RegDeadline string          `json:"reg_deadline"`
	Mode        string          `json:"mode"`
	Venue       string          `json:"venue"`
	Location    string          `json:"location"`
	Country     string          `json:"country"`
	City        string          `json:"city"`
	Kind        string          `json:"kind"`
	Organizer   string          `json:"organizer"`
	Prize       json.RawMessage `json:"prize"`
	Themes      []string        `json:"themes"`
	Summary     string          `json:"summary"`
	PageURL     string          `json:"page_url"`
}

// volatile são os campos que mudam sem o evento mudar: contagem decrescente,
// inscritos, estado derivado da hora, URL da imagem e do feed, e metadados do
// próprio agregador (destaque, outras plataformas, primeira vez visto). Saem do
// Body; os inscritos passam para o Raw.Volatile.
var volatile = []string{
	"starts_in_days", "participants", "status", "image", "url",
	"also_on", "featured", "first_seen",
}

// List percorre as páginas da cidade e devolve os eventos futuros que parecem
// hackathons.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	now := s.Now()
	next := fmt.Sprintf("%s/%s.json?limit=%d", s.BaseURL, url.PathEscape(s.City), s.PageSize)
	var out []sources.Raw
	seen, past, dropped := 0, 0, 0
	for n := 1; next != ""; n++ {
		if n > s.MaxPages {
			slog.Warn("limite de páginas atingido", "source", sourceName, "max_pages", s.MaxPages)
			break
		}
		var pg page
		if err := c.GetJSON(ctx, next, &pg); err != nil {
			return nil, fmt.Errorf("%s: página %d: %w", sourceName, n, err)
		}
		for _, raw := range pg.Events {
			seen++
			var ev event
			if err := json.Unmarshal(raw, &ev); err != nil {
				return nil, fmt.Errorf("%s: evento inválido na página %d: %w", sourceName, n, err)
			}
			if ended(ev, now) {
				past++
				continue
			}
			if !isHackathon(ev) {
				dropped++
				continue
			}
			r, err := toRaw(ev, raw)
			if err != nil {
				return nil, err
			}
			out = append(out, r)
		}
		var err error
		if next, err = s.resolve(pg.Links.Next); err != nil {
			return nil, err
		}
	}
	if seen == 0 {
		return nil, fmt.Errorf("%s: a API não devolveu eventos para %q", sourceName, s.City)
	}
	slog.Info("filtro de hackathons", "source", sourceName, "vistos", seen,
		"passados", past, "fora_do_filtro", dropped, "ficaram", len(out))
	return out, nil
}

// resolve aplica o caminho e a query de links.next ao BaseURL, para a
// paginação seguir o mesmo host (e o servidor de fixtures nos testes).
func (s *Source) resolve(next string) (string, error) {
	if next == "" {
		return "", nil
	}
	u, err := url.Parse(next)
	if err != nil {
		return "", fmt.Errorf("%s: links.next inválido %q: %w", sourceName, next, err)
	}
	return s.BaseURL + u.RequestURI(), nil
}

// isHackathon aceita o que a fonte já marca como hackathon e, nos outros
// eventos (workshops, build days, meetups), aplica o filtro por regras ao
// título, ao resumo e aos temas.
func isHackathon(ev event) bool {
	if ev.Kind == "hackathon" {
		return true
	}
	return extract.LooksLikeHackathon(append([]string{ev.Title, ev.Summary}, ev.Themes...)...)
}

// ended diz se o evento já acabou. Sem datas legíveis, o evento fica (e o
// Normalize decide).
func ended(ev event, now time.Time) bool {
	end := ev.End
	if end == "" {
		end = ev.Start
	}
	t, err := time.Parse(time.RFC3339, end)
	return err == nil && t.Before(now)
}

// counts é o Raw.Volatile: os números que mudam sem o evento mudar.
type counts struct {
	Participants *int `json:"participants,omitempty"`
}

// toRaw tira os campos voláteis ao objeto original do evento e passa os
// inscritos para o Raw.Volatile. A API dá participants a null quando não os
// sabe (ou quando são zero ou negativos), e aí o Volatile fica vazio.
func toRaw(ev event, raw json.RawMessage) (sources.Raw, error) {
	var obj map[string]json.RawMessage
	if err := json.Unmarshal(raw, &obj); err != nil {
		return sources.Raw{}, fmt.Errorf("%s %s: %w", sourceName, ev.ID, err)
	}
	var vol json.RawMessage
	if p, ok := obj["participants"]; ok {
		var n *int
		if err := json.Unmarshal(p, &n); err != nil {
			return sources.Raw{}, fmt.Errorf("%s %s: participants %s: %w", sourceName, ev.ID, p, err)
		}
		if n != nil && *n > 0 {
			b, err := json.Marshal(counts{Participants: n})
			if err != nil {
				return sources.Raw{}, fmt.Errorf("%s %s: %w", sourceName, ev.ID, err)
			}
			vol = b
		}
	}
	for _, k := range volatile {
		delete(obj, k)
	}
	body, err := json.Marshal(obj)
	if err != nil {
		return sources.Raw{}, fmt.Errorf("%s %s: %w", sourceName, ev.ID, err)
	}
	return sources.Raw{SourceID: ev.ID, URL: ev.PageURL, Body: body, Volatile: vol}, nil
}

// Normalize transforma um evento num hackathon. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var ev event
	if err := json.Unmarshal(r.Body, &ev); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: JSON inválido: %w", sourceName, r.SourceID, err)
	}
	h := model.Hackathon{
		Source:      sourceName,
		SourceID:    ev.ID,
		Kind:        model.KindHackathon,
		Name:        strings.TrimSpace(ev.Title),
		URL:         ev.PageURL,
		Format:      format(ev.Mode),
		Location:    firstNonEmpty(ev.Location, ev.Venue),
		CountryCode: countryCode(ev),
		Themes:      ev.Themes,
	}
	if o := strings.TrimSpace(ev.Organizer); o != "" {
		h.Organizers = []string{o}
	}
	if len(r.Volatile) > 0 {
		var vc counts
		if err := json.Unmarshal(r.Volatile, &vc); err != nil {
			return model.Hackathon{}, fmt.Errorf("%s %s: Volatile inválido: %w", sourceName, r.SourceID, err)
		}
		h.Participants = vc.Participants
	}
	var err error
	if h.StartsAt, err = timestamp(ev.Start); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: start: %w", sourceName, ev.ID, err)
	}
	if h.EndsAt, err = timestamp(ev.End); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: end: %w", sourceName, ev.ID, err)
	}
	if h.RegistrationDeadline, err = timestamp(ev.RegDeadline); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: reg_deadline: %w", sourceName, ev.ID, err)
	}
	// O prize vem sempre a null nas respostas medidas; se vier em texto, lê-se
	// o valor, e só se guarda com moeda conhecida.
	var prize string
	if json.Unmarshal(ev.Prize, &prize) == nil && prize != "" {
		if amount, cur, ok := extract.Money(prize); ok && cur != "" {
			h.PrizeTotal, h.PrizeCurrency = model.Ptr(amount), cur
		}
	}
	return h, nil
}

// timestamp converte o ISO 8601 da API para UTC; "" fica "".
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

func format(mode string) model.Format {
	switch strings.ToLower(mode) {
	case "in-person":
		return model.FormatInPerson
	case "hybrid":
		return model.FormatHybrid
	case "online", "remote", "virtual":
		return model.FormatRemote
	}
	return model.FormatUnknown
}

// countries são os países das cidades que a API tem ao vivo (llms.txt, 8/12/2026).
var countries = map[string]string{
	"portugal": "PT", "spain": "ES", "france": "FR", "germany": "DE",
	"ireland": "IE", "united kingdom": "GB", "netherlands": "NL", "sweden": "SE",
	"switzerland": "CH", "united states": "US", "canada": "CA", "india": "IN",
	"singapore": "SG",
}

// cityCountry dá o país pelo slug da cidade, para os eventos que vêm sem
// country (a própria API diz que a cidade "lisbon" é em Portugal).
var cityCountry = map[string]string{"lisbon": "PT"}

func countryCode(ev event) string {
	if cc, ok := countries[strings.ToLower(strings.TrimSpace(ev.Country))]; ok {
		return cc
	}
	return cityCountry[ev.City]
}

func firstNonEmpty(vs ...string) string {
	for _, v := range vs {
		if v = strings.TrimSpace(v); v != "" {
			return v
		}
	}
	return ""
}
