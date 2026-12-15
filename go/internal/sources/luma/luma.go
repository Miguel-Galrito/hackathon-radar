package luma

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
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

const sourceName = "luma"

// Source lê a pesquisa do Luma (numa cidade e no mundo todo) e as páginas dos eventos.
type Source struct {
	APIURL   string // https://api.lu.ma
	EventURL string // https://luma.com
	PlaceID  string // discover_place_api_id da cidade (Lisboa)
	Query    string // texto da pesquisa na cidade; "" lista a cidade toda
	// Global são pesquisas sem cidade (o mundo todo). Cada uma traz no máximo
	// 50 eventos, numa página (medido a 12/12/2026). Um evento que aparece em
	// várias pesquisas só se lê uma vez.
	Global   []string
	PageSize int
	MaxPages int // por pesquisa
	Now      func() time.Time

	rejected []sources.Rejection // os que o último List deitou fora (D63)
}

// globalQueries são as pesquisas sem cidade. Medido a 12/12/2026: estas 6
// deram 238 eventos únicos, 154 com hack, buildathon ou jam no nome; mais 8
// ("AI hackathon", "hack night", "codefest"…) só juntavam 38 (docs/FONTES.md).
var globalQueries = []string{"hackathon", "hack", "buildathon", "game jam", "datathon", "ideathon"}

// New devolve a fonte com os URLs reais, para Lisboa.
func New() *Source {
	return &Source{
		APIURL:   "https://api.lu.ma",
		EventURL: "https://luma.com",
		PlaceID:  "discplace-mgGFFo5EDdyekyE",
		Query:    "hackathon",
		Global:   globalQueries,
		PageSize: 100,
		MaxPages: 3,
		Now:      time.Now,
	}
}

func init() { sources.Register(New()) }

// Name devolve o nome curto da fonte.
func (s *Source) Name() string { return sourceName }

// AllowEmpty: a pesquisa "hackathon" em Lisboa traz sobretudo meetups (a
// 8/12/2026, 1 hackathon em 35 eventos), por isso é normal o filtro deixar 0.
// Uma pesquisa sem resultados nenhuns é tratada como erro no List.
func (s *Source) AllowEmpty() bool { return true }

// Rejected devolve os eventos que o filtro do último List deitou fora, para o
// ingest os gravar na tabela rejected (T7, D63): só os que chegaram ao filtro,
// não os repetidos nem os que já acabaram.
func (s *Source) Rejected() []sources.Rejection { return s.rejected }

type discoverPage struct {
	Entries    []entry `json:"entries"`
	HasMore    bool    `json:"has_more"`
	NextCursor string  `json:"next_cursor"`
}

type entry struct {
	GuestCount int `json:"guest_count"`
	Event      struct {
		APIID          string `json:"api_id"`
		Name           string `json:"name"`
		Slug           string `json:"url"`
		StartAt        string `json:"start_at"`
		EndAt          string `json:"end_at"`
		Timezone       string `json:"timezone"`
		LocationType   string `json:"location_type"`
		ShowGuestList  bool   `json:"show_guest_list"`
		GeoAddressInfo *struct {
			CityState   string `json:"city_state"`
			CountryCode string `json:"country_code"`
		} `json:"geo_address_info"`
	} `json:"event"`
}

// ldEvent é o JSON-LD Event da página do evento.
type ldEvent struct {
	Type           string          `json:"@type"`
	Name           string          `json:"name"`
	Description    string          `json:"description"`
	AttendanceMode string          `json:"eventAttendanceMode"`
	Location       json.RawMessage `json:"location"`
	Organizer      json.RawMessage `json:"organizer"`
}

type ldPlace struct {
	Name    string `json:"name"`
	Address struct {
		Locality string `json:"addressLocality"`
		Country  string `json:"addressCountry"`
	} `json:"address"`
}

type ldOrg struct {
	Type string `json:"@type"`
	Name string `json:"name"`
}

// item é o Body: os campos lidos na pesquisa e no JSON-LD. Ficam de fora as
// contagens (inscritos, bilhetes, vagas), os anfitriões e convidados (pessoas),
// as imagens e as ofertas (que mudam para "esgotado").
type item struct {
	ID             string   `json:"id"`
	Slug           string   `json:"slug"`
	Name           string   `json:"name"`
	StartAt        string   `json:"start_at"`
	EndAt          string   `json:"end_at,omitempty"`
	Timezone       string   `json:"timezone,omitempty"`
	LocationType   string   `json:"location_type,omitempty"`   // da pesquisa: offline, online…
	AttendanceMode string   `json:"attendance_mode,omitempty"` // do JSON-LD
	Venue          string   `json:"venue,omitempty"`
	City           string   `json:"city,omitempty"` // "Carcavelos, Portugal"
	CountryCode    string   `json:"country_code,omitempty"`
	Organizers     []string `json:"organizers,omitempty"` // só organizações, não pessoas
	Description    string   `json:"description,omitempty"`
}

type search struct{ place, query string }

// List faz as pesquisas (a da cidade e as globais), vai à página de cada evento
// futuro ainda não visto e devolve os que parecem hackathons.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	now := s.Now()
	s.rejected = nil
	searches := []search{{s.PlaceID, s.Query}}
	for _, q := range s.Global {
		searches = append(searches, search{"", q})
	}
	var out []sources.Raw
	var pageErrs []error
	seen, past, dropped, dups := 0, 0, 0, 0
	done := map[string]bool{}
	for _, sr := range searches {
		got, err := s.listSearch(ctx, c, sr, now, done, &pageErrs, &seen, &past, &dropped, &dups)
		if err != nil {
			return nil, err
		}
		out = append(out, got...)
	}
	if seen == 0 {
		return nil, fmt.Errorf("%s: as pesquisas não devolveram eventos", sourceName)
	}
	slog.Info("filtro de hackathons", "source", sourceName, "pesquisas", len(searches),
		"vistos", seen, "repetidos", dups, "passados", past, "fora_do_filtro", dropped,
		"paginas_falhadas", len(pageErrs), "ficaram", len(out))
	// Uma página de evento que falha (ex.: um 429 depois dos retries, a 15/12/2026)
	// tira só esse evento: o run fica ok com erros. Se falharem todas, é erro.
	if len(out) == 0 && len(pageErrs) > 0 {
		return nil, errors.Join(pageErrs...)
	}
	return sources.Partial(out, pageErrs)
}

// listSearch percorre as páginas de uma pesquisa. done guarda os api_id já
// tratados (noutra pesquisa ou nesta), para não pedir a mesma página duas vezes.
func (s *Source) listSearch(ctx context.Context, c *httpx.Client, sr search, now time.Time,
	done map[string]bool, pageErrs *[]error, seen, past, dropped, dups *int) ([]sources.Raw, error) {
	var out []sources.Raw
	cursor := ""
	for n := 1; ; n++ {
		if n > s.MaxPages {
			slog.Warn("limite de páginas atingido", "source", sourceName, "query", sr.query, "max_pages", s.MaxPages)
			break
		}
		var pg discoverPage
		if err := c.GetJSON(ctx, s.discoverURL(sr, cursor), &pg); err != nil {
			return nil, fmt.Errorf("%s: pesquisa %q, página %d: %w", sourceName, sr.query, n, err)
		}
		for _, e := range pg.Entries {
			*seen++
			if done[e.Event.APIID] {
				*dups++
				continue
			}
			done[e.Event.APIID] = true
			if ended(e, now) {
				*past++
				continue
			}
			resp, err := c.Get(ctx, s.eventPageURL(e.Event.Slug), nil)
			if err != nil {
				*pageErrs = append(*pageErrs, fmt.Errorf("%s %s: página do evento: %w", sourceName, e.Event.APIID, err))
				continue
			}
			it, err := buildItem(e, resp.Body)
			if err != nil {
				return nil, err
			}
			body, err := json.Marshal(it)
			if err != nil {
				return nil, fmt.Errorf("%s %s: %w", sourceName, it.ID, err)
			}
			raw := sources.Raw{SourceID: it.ID, URL: s.eventPageURL(it.Slug), Body: body}
			if !extract.LooksLikeHackathon(it.Name, it.Description) {
				*dropped++
				s.rejected = append(s.rejected, sources.Rejection{
					Raw: raw, Rule: sources.RuleNoHackTerm, Excerpt: sources.Excerpt(it.Description)})
				continue
			}
			if raw.Volatile, err = volatileOf(e); err != nil {
				return nil, err
			}
			out = append(out, raw)
		}
		if !pg.HasMore || pg.NextCursor == "" {
			break
		}
		cursor = pg.NextCursor
	}
	return out, nil
}

// discoverURL monta o pedido da pesquisa; sem place, a pesquisa é global.
func (s *Source) discoverURL(sr search, cursor string) string {
	u := s.APIURL + "/discover/get-paginated-events?"
	if sr.place != "" {
		u += "discover_place_api_id=" + url.QueryEscape(sr.place) + "&"
	}
	u += fmt.Sprintf("pagination_limit=%d", s.PageSize)
	if sr.query != "" {
		u += "&query=" + url.QueryEscape(sr.query)
	}
	if cursor != "" {
		u += "&pagination_cursor=" + url.QueryEscape(cursor)
	}
	return u
}

func (s *Source) eventPageURL(slug string) string {
	return s.EventURL + "/" + url.PathEscape(slug)
}

// ended diz se o evento já acabou (pelo fim, ou pelo início se não houver fim).
func ended(e entry, now time.Time) bool {
	end := e.Event.EndAt
	if end == "" {
		end = e.Event.StartAt
	}
	t, err := time.Parse(time.RFC3339, end)
	return err == nil && t.Before(now)
}

// counts é o Raw.Volatile: os números que mudam sem o evento mudar.
type counts struct {
	Participants *int `json:"participants,omitempty"`
}

// volatileOf põe os inscritos (guest_count) no Raw.Volatile. Só conta quando a
// lista de convidados é pública e o número é positivo: com a lista escondida a
// API devolve 0 (medido a 8/12/2026, até num evento esgotado), e 0 aí não
// quer dizer "ninguém inscrito".
func volatileOf(e entry) (json.RawMessage, error) {
	if !e.Event.ShowGuestList || e.GuestCount <= 0 {
		return nil, nil
	}
	b, err := json.Marshal(counts{Participants: model.Ptr(e.GuestCount)})
	if err != nil {
		return nil, fmt.Errorf("%s %s: %w", sourceName, e.Event.APIID, err)
	}
	return b, nil
}

// buildItem junta a entrada da pesquisa com o JSON-LD da página do evento.
// Sem JSON-LD Event, o item fica só com os campos da pesquisa.
func buildItem(e entry, page []byte) (item, error) {
	ev := e.Event
	if ev.APIID == "" || ev.Slug == "" {
		return item{}, fmt.Errorf("%s: entrada sem api_id ou url (%q)", sourceName, ev.Name)
	}
	it := item{
		ID: ev.APIID, Slug: ev.Slug, Name: strings.TrimSpace(ev.Name),
		StartAt: ev.StartAt, EndAt: ev.EndAt, Timezone: ev.Timezone, LocationType: ev.LocationType,
	}
	if g := ev.GeoAddressInfo; g != nil {
		it.City, it.CountryCode = g.CityState, g.CountryCode
	}
	ld, ok, err := eventNode(page)
	if err != nil {
		return item{}, fmt.Errorf("%s %s: %w", sourceName, ev.APIID, err)
	}
	if !ok {
		slog.Warn("página sem JSON-LD Event", "source", sourceName, "id", ev.APIID)
		return it, nil
	}
	it.Description = strings.TrimSpace(ld.Description)
	it.AttendanceMode = ld.AttendanceMode
	var place ldPlace
	if len(ld.Location) > 0 && json.Unmarshal(ld.Location, &place) == nil {
		it.Venue = strings.TrimSpace(place.Name)
		if it.CountryCode == "" {
			it.CountryCode = place.Address.Country
		}
		if it.City == "" {
			it.City = place.Address.Locality
		}
	}
	for _, o := range organizers(ld.Organizer) {
		if o.Type == "Organization" && strings.TrimSpace(o.Name) != "" {
			it.Organizers = append(it.Organizers, strings.TrimSpace(o.Name))
		}
	}
	return it, nil
}

// eventNode devolve o primeiro nó JSON-LD do tipo Event.
func eventNode(page []byte) (ldEvent, bool, error) {
	nodes, err := extract.JSONLD(page)
	if err != nil && len(nodes) == 0 {
		return ldEvent{}, false, fmt.Errorf("JSON-LD inválido: %w", err)
	}
	for _, n := range nodes {
		var ev ldEvent
		if json.Unmarshal(n, &ev) == nil && ev.Type == "Event" {
			return ev, true, nil
		}
	}
	return ldEvent{}, false, nil
}

// organizers aceita um organizador sozinho ou uma lista.
func organizers(raw json.RawMessage) []ldOrg {
	raw = bytes.TrimSpace(raw)
	if len(raw) == 0 {
		return nil
	}
	var list []ldOrg
	if raw[0] == '[' {
		if json.Unmarshal(raw, &list) != nil {
			return nil
		}
		return list
	}
	var one ldOrg
	if json.Unmarshal(raw, &one) != nil {
		return nil
	}
	return []ldOrg{one}
}

// Normalize transforma um item num hackathon. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var it item
	if err := json.Unmarshal(r.Body, &it); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: JSON inválido: %w", sourceName, r.SourceID, err)
	}
	h := model.Hackathon{
		Source:      sourceName,
		SourceID:    it.ID,
		Kind:        model.KindHackathon,
		Name:        it.Name,
		URL:         r.URL,
		Organizers:  it.Organizers,
		Format:      format(it.AttendanceMode, it.LocationType),
		Location:    it.City,
		CountryCode: strings.ToUpper(it.CountryCode),
	}
	if h.URL == "" {
		h.URL = "https://luma.com/" + url.PathEscape(it.Slug)
	}
	if len(r.Volatile) > 0 {
		var vc counts
		if err := json.Unmarshal(r.Volatile, &vc); err != nil {
			return model.Hackathon{}, fmt.Errorf("%s %s: Volatile inválido: %w", sourceName, r.SourceID, err)
		}
		h.Participants = vc.Participants
	}
	var err error
	if h.StartsAt, err = timestamp(it.StartAt); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: start_at: %w", sourceName, it.ID, err)
	}
	if h.EndsAt, err = timestamp(it.EndAt); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: end_at: %w", sourceName, it.ID, err)
	}
	return h, nil
}

// timestamp converte o instante da API (já em UTC, com milissegundos) para
// RFC 3339 em UTC; "" fica "".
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

// format usa o eventAttendanceMode do schema.org e, sem ele, o location_type
// da pesquisa.
func format(attendance, locationType string) model.Format {
	switch {
	case strings.HasSuffix(attendance, "OfflineEventAttendanceMode"):
		return model.FormatInPerson
	case strings.HasSuffix(attendance, "OnlineEventAttendanceMode"):
		return model.FormatRemote
	case strings.HasSuffix(attendance, "MixedEventAttendanceMode"):
		return model.FormatHybrid
	}
	switch locationType {
	case "offline":
		return model.FormatInPerson
	case "online", "zoom":
		return model.FormatRemote
	}
	return model.FormatUnknown
}
