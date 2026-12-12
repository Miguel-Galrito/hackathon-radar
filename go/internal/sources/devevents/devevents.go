package devevents

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/url"
	"path"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const sourceName = "devevents"

// Source lê as páginas /hackathons do dev.events (JSON-LD Event em cada cartão).
type Source struct {
	BaseURL  string // https://dev.events
	MaxPages int
	Now      func() time.Time
}

// New devolve a fonte com o URL real.
func New() *Source {
	return &Source{BaseURL: "https://dev.events", MaxPages: 6, Now: time.Now}
}

func init() { sources.Register(New()) }

// Name devolve o nome curto da fonte.
func (s *Source) Name() string { return sourceName }

// ldEvent é o nó JSON-LD de cada evento (o dev.events usa EducationEvent).
type ldEvent struct {
	Type           string          `json:"@type"`
	Name           string          `json:"name"`
	Description    string          `json:"description"` // "Tech hackathon Online", "Microsoft hackathon in Mountain View, United States"
	AttendanceMode string          `json:"eventAttendanceMode"`
	StartDate      string          `json:"startDate"`
	EndDate        string          `json:"endDate"`
	URL            string          `json:"url"`
	Location       json.RawMessage `json:"location"`
	Performer      json.RawMessage `json:"performer"`
}

type ldPlace struct {
	Name    string `json:"name"`
	Address struct {
		Locality string `json:"addressLocality"`
		Region   string `json:"addressRegion"` // o dev.events põe aqui o país
	} `json:"address"`
}

// item é o Body: só os factos do cartão (sem a imagem gerada, que muda).
type item struct {
	Slug           string `json:"slug"`
	Name           string `json:"name"`
	Description    string `json:"description,omitempty"`
	AttendanceMode string `json:"attendance_mode,omitempty"`
	StartDate      string `json:"start_date"`
	EndDate        string `json:"end_date,omitempty"`
	URL            string `json:"url"`
	Place          string `json:"place,omitempty"`   // "Mountain View, United States"
	Country        string `json:"country,omitempty"` // "United States"
	Organizer      string `json:"organizer,omitempty"`
}

// List percorre /hackathons, /hackathons?page=2… até uma página sem hackathons
// novos (a última página só traz o anúncio que se repete em todas).
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	now := s.Now()
	var out []sources.Raw
	seen := map[string]bool{}
	cards, past, dropped := 0, 0, 0
	for n := 1; n <= s.MaxPages; n++ {
		u := s.BaseURL + "/hackathons"
		if n > 1 {
			u += fmt.Sprintf("?page=%d", n)
		}
		resp, err := c.Get(ctx, u, nil)
		if err != nil {
			return nil, fmt.Errorf("%s: página %d: %w", sourceName, n, err)
		}
		nodes, err := extract.JSONLD(resp.Body)
		if err != nil && len(nodes) == 0 {
			return nil, fmt.Errorf("%s: página %d: JSON-LD inválido: %w", sourceName, n, err)
		}
		fresh := 0
		for _, raw := range nodes {
			var ev ldEvent
			if json.Unmarshal(raw, &ev) != nil || !strings.HasSuffix(ev.Type, "Event") || ev.URL == "" {
				continue
			}
			cards++
			it := buildItem(ev)
			if it.Slug == "" || seen[it.Slug] {
				continue
			}
			seen[it.Slug] = true
			if !isHackathon(it) {
				dropped++
				continue
			}
			if ended(it, now) {
				past++
				continue
			}
			body, err := json.Marshal(it)
			if err != nil {
				return nil, fmt.Errorf("%s %s: %w", sourceName, it.Slug, err)
			}
			out = append(out, sources.Raw{SourceID: it.Slug, URL: it.URL, Body: body})
			fresh++
		}
		if fresh == 0 {
			break
		}
	}
	if cards == 0 {
		return nil, fmt.Errorf("%s: nenhuma página trouxe eventos em JSON-LD", sourceName)
	}
	slog.Info("filtro de hackathons", "source", sourceName, "cartoes", cards,
		"passados", past, "fora_do_filtro", dropped, "ficaram", len(out))
	return out, nil
}

// isHackathon: a descrição do dev.events diz o tipo ("… hackathon in …"); o
// anúncio fixo de cada página ("Masterclass for Tech Leads") fica de fora.
func isHackathon(it item) bool {
	return strings.Contains(strings.ToLower(it.Description), "hackathon") ||
		extract.LooksLikeHackathon(it.Name)
}

func ended(it item, now time.Time) bool {
	end := it.EndDate
	if end == "" {
		end = it.StartDate
	}
	t, err := time.Parse(time.RFC3339, end)
	if err != nil {
		return false
	}
	// As datas vêm à meia-noite UTC do dia: o evento acaba no fim desse dia.
	return t.Add(24 * time.Hour).Before(now)
}

func buildItem(ev ldEvent) item {
	it := item{
		Name: strings.TrimSpace(ev.Name), Description: strings.TrimSpace(ev.Description),
		AttendanceMode: ev.AttendanceMode, StartDate: ev.StartDate, EndDate: ev.EndDate, URL: ev.URL,
	}
	if u, err := url.Parse(ev.URL); err == nil {
		it.Slug = path.Base(strings.TrimSuffix(u.Path, "/"))
		if it.Slug == "." || it.Slug == "/" {
			it.Slug = ""
		}
	}
	var place ldPlace
	if len(ev.Location) > 0 && json.Unmarshal(ev.Location, &place) == nil {
		it.Place = strings.TrimSpace(place.Name)
		it.Country = strings.TrimSpace(place.Address.Region)
	}
	if org := performer(ev.Performer); org != "" && !strings.EqualFold(org, it.Name) {
		it.Organizer = org
	}
	return it
}

// performer devolve o nome da organização (aceita um objeto ou uma lista).
func performer(raw json.RawMessage) string {
	raw = bytes.TrimSpace(raw)
	if len(raw) == 0 {
		return ""
	}
	type org struct {
		Type string `json:"@type"`
		Name string `json:"name"`
	}
	var one org
	if raw[0] == '[' {
		var list []org
		if json.Unmarshal(raw, &list) != nil || len(list) == 0 {
			return ""
		}
		one = list[0]
	} else if json.Unmarshal(raw, &one) != nil {
		return ""
	}
	if one.Type != "Organization" {
		return ""
	}
	return strings.TrimSpace(one.Name)
}

// Normalize transforma um item num hackathon. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var it item
	if err := json.Unmarshal(r.Body, &it); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: JSON inválido: %w", sourceName, r.SourceID, err)
	}
	h := model.Hackathon{
		Source:      sourceName,
		SourceID:    it.Slug,
		Kind:        model.KindHackathon,
		Name:        it.Name,
		URL:         it.URL,
		Format:      format(it.AttendanceMode),
		Location:    it.Place,
		CountryCode: countryCode(it.Country),
	}
	if it.Organizer != "" {
		h.Organizers = []string{it.Organizer}
	}
	var err error
	if h.StartsAt, err = day(it.StartDate); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: startDate: %w", sourceName, it.Slug, err)
	}
	if h.EndsAt, err = day(it.EndDate); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: endDate: %w", sourceName, it.Slug, err)
	}
	return h, nil
}

// day: o dev.events só dá o dia (à meia-noite UTC), por isso guarda-se "AAAA-MM-DD".
func day(s string) (string, error) {
	if s == "" {
		return "", nil
	}
	t, err := time.Parse(time.RFC3339, s)
	if err != nil {
		return "", err
	}
	return t.UTC().Format("2006-01-02"), nil
}

func format(attendance string) model.Format {
	switch {
	case strings.HasSuffix(attendance, "OfflineEventAttendanceMode"):
		return model.FormatInPerson
	case strings.HasSuffix(attendance, "OnlineEventAttendanceMode"):
		return model.FormatRemote
	case strings.HasSuffix(attendance, "MixedEventAttendanceMode"):
		return model.FormatHybrid
	}
	return model.FormatUnknown
}

// countryCode traduz os países que mais aparecem; os outros ficam sem código
// (o local em texto continua em Location).
func countryCode(name string) string {
	return map[string]string{
		"portugal": "PT", "spain": "ES", "united states": "US", "united kingdom": "GB",
		"india": "IN", "germany": "DE", "france": "FR", "netherlands": "NL", "canada": "CA",
		"italy": "IT", "ireland": "IE", "switzerland": "CH", "belgium": "BE", "poland": "PL",
		"singapore": "SG", "japan": "JP", "australia": "AU", "brazil": "BR", "estonia": "EE",
	}[strings.ToLower(strings.TrimSpace(name))]
}
