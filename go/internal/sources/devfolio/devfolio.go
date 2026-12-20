package devfolio

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"math"
	"net/url"
	"os"
	"sort"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "devfolio"

// Source lê a API pública do Devfolio (api.devfolio.co), sem login.
type Source struct {
	BaseURL  string // por omissão https://api.devfolio.co
	PageSize int    // itens por página (parâmetro limit)
	MaxPages int    // teto de páginas por run
}

// New devolve a fonte com os URLs reais.
func New() *Source {
	return &Source{BaseURL: "https://api.devfolio.co", PageSize: 50, MaxPages: 20}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// Configured implementa sources.Configured. Desde 13/12/2026 a API do Devfolio
// responde 403 da Cloudflare a todos os pedidos, também aos do ingest diário (D78).
// Pela regra 3 do projeto, uma fonte que bloqueia por anti-bot fica de fora: o
// ingest de todas as fontes salta-a. Com RADAR_DEVFOLIO=1 (ou -source devfolio)
// tenta-se outra vez, para ver se o bloqueio acabou.
func (s *Source) Configured() (bool, string) {
	if os.Getenv("RADAR_DEVFOLIO") == "1" {
		return true, ""
	}
	return false, "desligada: 403 da Cloudflare desde 13/12/2026 (regra 3, D78); RADAR_DEVFOLIO=1 volta a tentar"
}

// listPage é uma página de /api/hackathons.
type listPage struct {
	Result []json.RawMessage `json:"result"`
	Count  int               `json:"count"`
	Pages  int               `json:"pages"`
}

// head são os campos de um item de que o List precisa.
type head struct {
	UUID         string `json:"uuid"`
	Slug         string `json:"slug"`
	Type         string `json:"type"`
	Participants *int   `json:"participants_count"`
	Setting      *struct {
		Subdomain string `json:"subdomain"`
	} `json:"hackathon_setting"`
}

// List percorre os hackathons com inscrições abertas (filter=application_open)
// e junta a cada um o agregado dos prémios (um pedido extra por hackathon).
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	var out []sources.Raw
	skipped := 0
	for page := 1; page <= s.MaxPages; page++ {
		u := fmt.Sprintf("%s/api/hackathons?filter=application_open&page=%d&limit=%d", s.BaseURL, page, s.PageSize)
		var lp listPage
		if err := c.GetJSON(ctx, u, &lp); err != nil {
			return nil, fmt.Errorf("devfolio: página %d: %w", page, err)
		}
		if len(lp.Result) == 0 {
			break
		}
		for i, item := range lp.Result {
			var h head
			if err := json.Unmarshal(item, &h); err != nil {
				return nil, fmt.Errorf("devfolio: página %d, item %d: %w", page, i, err)
			}
			// O campo type da API distingue os hackathons de outros programas.
			if h.Type != "HACKATHON" {
				skipped++
				continue
			}
			if h.UUID == "" || h.Slug == "" {
				return nil, fmt.Errorf("devfolio: página %d, item %d sem uuid ou slug", page, i)
			}
			prizes, err := s.prizes(ctx, c, h.Slug)
			if err != nil {
				return nil, err
			}
			body, err := cleanBody(item, prizes)
			if err != nil {
				return nil, fmt.Errorf("devfolio: %s: %w", h.Slug, err)
			}
			vol, err := volatileJSON(h.Participants)
			if err != nil {
				return nil, fmt.Errorf("devfolio: %s: %w", h.Slug, err)
			}
			out = append(out, sources.Raw{
				SourceID: h.UUID, URL: eventURL(h.subdomain(), h.Slug), Body: body, Volatile: vol,
			})
		}
		if page >= lp.Pages {
			break
		}
		if page == s.MaxPages {
			slog.Warn("devfolio: limite de páginas atingido", "max_pages", s.MaxPages, "pages", lp.Pages)
		}
	}
	if skipped > 0 {
		slog.Info("devfolio: itens que não são hackathons", "fora", skipped, "dentro", len(out))
	}
	return out, nil
}

func (h head) subdomain() string {
	if h.Setting != nil {
		return h.Setting.Subdomain
	}
	return ""
}

// prizes devolve o corpo de /hackathons/<slug>/prizesAggregate, por exemplo
// {"USD":1620}: a soma dos prémios por moeda.
func (s *Source) prizes(ctx context.Context, c *httpx.Client, slug string) (json.RawMessage, error) {
	u := fmt.Sprintf("%s/api/hackathons/%s/prizesAggregate", s.BaseURL, url.PathEscape(slug))
	var raw json.RawMessage
	if err := c.GetJSON(ctx, u, &raw); err != nil {
		return nil, fmt.Errorf("devfolio: prémios de %s: %w", slug, err)
	}
	return raw, nil
}

// volatileData é o Raw.Volatile desta fonte: os números que mudam sem o
// evento mudar e que, por isso, ficam fora do content_hash.
type volatileData struct {
	Participants *int `json:"participants,omitempty"`
}

// volatileJSON devolve {"participants": N}, ou nil se a fonte não der o número.
func volatileJSON(participants *int) (json.RawMessage, error) {
	if participants == nil {
		return nil, nil
	}
	return json.Marshal(volatileData{Participants: participants})
}

// volatile são os campos que mudam sem o evento mudar, ou que não se guardam:
//   - participants_count sobe a cada inscrição (mudaria o content_hash em
//     quase todos os runs): vai para o Raw.Volatile;
//   - participants_details são nomes e fotos de participantes (dados pessoais);
//   - rating é uma média que muda com as avaliações;
//   - imagens: não se usam (regra 7) e os URLs mudam quando são trocadas.
var volatile = []string{"participants_count", "participants_details", "rating", "cover_img", "favicon"}

// volatileSetting é o mesmo para hackathon_setting; contact_email é um contacto.
var volatileSetting = []string{
	"contact_email", "logo", "ticket_img", "featured_cover_img", "featured_cover_img_v2",
}

// cleanBody tira os campos voláteis do item e junta-lhe os prémios em
// prizes_aggregate.
func cleanBody(item, prizes json.RawMessage) (json.RawMessage, error) {
	m, err := decodeObject(item)
	if err != nil {
		return nil, err
	}
	for _, k := range volatile {
		delete(m, k)
	}
	if hs, ok := m["hackathon_setting"].(map[string]any); ok {
		for _, k := range volatileSetting {
			delete(hs, k)
		}
	}
	p, err := decodeObject(prizes)
	if err != nil {
		return nil, fmt.Errorf("prizesAggregate: %w", err)
	}
	m["prizes_aggregate"] = p
	return json.Marshal(m) // as chaves de um map saem ordenadas
}

// decodeObject lê um objeto JSON sem passar os números por float64.
func decodeObject(b []byte) (map[string]any, error) {
	dec := json.NewDecoder(bytes.NewReader(b))
	dec.UseNumber()
	var m map[string]any
	if err := dec.Decode(&m); err != nil {
		return nil, err
	}
	if m == nil {
		return nil, fmt.Errorf("esperava um objeto JSON")
	}
	return m, nil
}

func eventURL(subdomain, slug string) string {
	if subdomain == "" {
		subdomain = slug
	}
	return "https://" + subdomain + ".devfolio.co/"
}

// item são os campos que o Normalize lê do Body.
type item struct {
	UUID     string  `json:"uuid"`
	Name     string  `json:"name"`
	Slug     string  `json:"slug"`
	TeamMin  *int    `json:"team_min"`
	TeamSize *int    `json:"team_size"`
	StartsAt string  `json:"starts_at"`
	EndsAt   string  `json:"ends_at"`
	IsOnline bool    `json:"is_online"`
	City     *string `json:"city"`
	State    *string `json:"state"`
	Country  *string `json:"country"`
	Location *string `json:"location"`
	Themes   []struct {
		Name string `json:"name"`
	} `json:"themes"`
	Setting *struct {
		Subdomain string `json:"subdomain"`
		RegEndsAt string `json:"reg_ends_at"`
		IsHybrid  bool   `json:"is_hybrid"`
	} `json:"hackathon_setting"`
	Prizes map[string]json.Number `json:"prizes_aggregate"`
}

// Normalize implementa sources.Source. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var it item
	if err := json.Unmarshal(r.Body, &it); err != nil {
		return model.Hackathon{}, fmt.Errorf("devfolio: %s: %w", r.SourceID, err)
	}
	h := model.Hackathon{
		Source:   name,
		SourceID: it.UUID,
		Kind:     model.KindHackathon,
		Name:     strings.TrimSpace(it.Name),
		TeamMin:  it.TeamMin,
		TeamMax:  it.TeamSize,
	}
	sub, hybrid := "", false
	if it.Setting != nil {
		sub, hybrid = it.Setting.Subdomain, it.Setting.IsHybrid
	}
	h.URL = eventURL(sub, it.Slug)

	switch {
	case hybrid:
		h.Format = model.FormatHybrid
	case it.IsOnline:
		h.Format = model.FormatRemote
	default:
		h.Format = model.FormatInPerson
	}
	if h.Format != model.FormatRemote {
		h.Location = joinNonEmpty(str(it.City), str(it.State), str(it.Country))
		if h.Location == "" {
			h.Location = strings.TrimSpace(str(it.Location))
		}
		h.CountryCode = countryCodes[strings.ToLower(strings.TrimSpace(str(it.Country)))]
	}

	var err error
	if h.StartsAt, err = timestamp(it.StartsAt); err != nil {
		return model.Hackathon{}, fmt.Errorf("devfolio: %s: starts_at: %w", it.UUID, err)
	}
	if h.EndsAt, err = timestamp(it.EndsAt); err != nil {
		return model.Hackathon{}, fmt.Errorf("devfolio: %s: ends_at: %w", it.UUID, err)
	}
	if it.Setting != nil {
		if h.RegistrationDeadline, err = timestamp(it.Setting.RegEndsAt); err != nil {
			return model.Hackathon{}, fmt.Errorf("devfolio: %s: reg_ends_at: %w", it.UUID, err)
		}
	}

	for _, t := range it.Themes {
		if n := strings.TrimSpace(t.Name); n != "" {
			h.Themes = append(h.Themes, n)
		}
	}
	h.PrizeTotal, h.PrizeCurrency = prizeTotal(it.Prizes)
	if len(r.Volatile) > 0 {
		var v volatileData
		if err := json.Unmarshal(r.Volatile, &v); err != nil {
			return model.Hackathon{}, fmt.Errorf("devfolio: %s: Volatile: %w", it.UUID, err)
		}
		h.Participants = v.Participants
	}
	return h, nil
}

// prizeTotal lê o agregado {"MOEDA": soma}. As stablecoins de dólar (USDC,
// USDT…) contam como USD 1:1 e somam-se aos USD (D62). Com uma só moeda com valor
// (ou uma só moeda a zero), devolve essa. Com duas moedas com valor não se soma
// nada: não há câmbio no ingest, e a soma fica por preencher.
func prizeTotal(agg map[string]json.Number) (*int64, string) {
	sums := map[string]float64{}
	for code, n := range agg {
		v, err := n.Float64()
		code = extract.CurrencyCode(code)
		if err != nil || v < 0 || !fiat[code] {
			continue
		}
		sums[code] += v
	}
	var codes, nonZero []string
	for code, v := range sums {
		codes = append(codes, code)
		if v > 0 {
			nonZero = append(nonZero, code)
		}
	}
	sort.Strings(nonZero)
	switch {
	case len(nonZero) == 1:
		return model.Ptr(int64(math.Round(sums[nonZero[0]]))), nonZero[0]
	case len(nonZero) == 0 && len(codes) == 1:
		return model.Ptr(int64(0)), codes[0]
	default:
		return nil, ""
	}
}

// fiat são os códigos ISO 4217 aceites. O Devfolio também tem prémios em
// cripto (ETH…), que ficam de fora do total; as stablecoins de dólar entram como
// USD (extract.CurrencyCode).
var fiat = map[string]bool{
	"USD": true, "EUR": true, "INR": true, "GBP": true, "CAD": true, "AUD": true,
	"SGD": true, "JPY": true, "CHF": true, "BRL": true, "AED": true, "THB": true,
	"IDR": true, "MYR": true, "PHP": true, "VND": true, "KRW": true, "CNY": true,
	"HKD": true, "NGN": true, "KES": true, "ZAR": true, "PKR": true, "BDT": true,
	"LKR": true, "NPR": true, "TRY": true, "PLN": true, "SEK": true, "NOK": true,
	"DKK": true, "MXN": true, "ARS": true, "NZD": true,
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
