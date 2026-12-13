package unstop

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"math"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "unstop"

// Source lê a pesquisa pública do Unstop (/api/public/*, o único caminho da
// API que o robots.txt permite), sem login.
type Source struct {
	BaseURL  string // por omissão https://unstop.com
	PerPage  int    // parâmetro per_page
	MaxPages int    // teto de páginas por run

	rejected []sources.Rejection // os que o último List deitou fora (D63)
}

// New devolve a fonte com os URLs reais.
func New() *Source {
	return &Source{BaseURL: "https://unstop.com", PerPage: 30, MaxPages: 20}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// Rejected devolve as oportunidades que o filtro "é um hackathon?" do último
// List deitou fora, para o ingest as gravar na tabela rejected (T7, D63). As
// de inscrições fechadas não entram: não chegam ao filtro.
func (s *Source) Rejected() []sources.Rejection { return s.rejected }

// searchPage é uma página da pesquisa, com paginação ao estilo Laravel.
type searchPage struct {
	Data struct {
		CurrentPage int               `json:"current_page"`
		LastPage    int               `json:"last_page"`
		Total       int               `json:"total"`
		Data        []json.RawMessage `json:"data"`
	} `json:"data"`
}

// head são os campos de um item de que o List precisa.
type head struct {
	ID       int64  `json:"id"`
	Title    string `json:"title"`
	Type     string `json:"type"`
	RegnOpen int    `json:"regn_open"`
	Details  string `json:"details"`
	SeoURL   string `json:"seo_url"`
	Public   string `json:"public_url"`
	Register *int   `json:"registerCount"`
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

// List percorre as oportunidades do tipo hackathons com inscrições abertas.
// A pesquisa traz ruído (cursos, exames, concursos de robótica): fica só o
// que tem type "hackathons", inscrições abertas e passa no
// extract.LooksLikeHackathon (título ou texto da descrição).
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	var out []sources.Raw
	s.rejected = nil
	seen, notHackathon, closed := 0, 0, 0
	for page := 1; page <= s.MaxPages; page++ {
		u := fmt.Sprintf("%s/api/public/opportunity/search-result?opportunity=hackathons&oppstatus=open&per_page=%d&page=%d",
			s.BaseURL, s.PerPage, page)
		var sp searchPage
		if err := c.GetJSON(ctx, u, &sp); err != nil {
			return nil, fmt.Errorf("unstop: página %d: %w", page, err)
		}
		if len(sp.Data.Data) == 0 {
			break
		}
		for i, item := range sp.Data.Data {
			seen++
			var h head
			if err := json.Unmarshal(item, &h); err != nil {
				return nil, fmt.Errorf("unstop: página %d, item %d: %w", page, i, err)
			}
			if h.ID == 0 {
				return nil, fmt.Errorf("unstop: página %d, item %d sem id", page, i)
			}
			if h.RegnOpen != 1 {
				closed++
				continue
			}
			text := extract.Text(h.Details)
			if rule := filterRule(h, text); rule != "" {
				notHackathon++
				s.reject(item, h, rule, text)
				continue
			}
			body, err := cleanBody(item)
			if err != nil {
				return nil, fmt.Errorf("unstop: %d: %w", h.ID, err)
			}
			vol, err := volatileJSON(h.Register)
			if err != nil {
				return nil, fmt.Errorf("unstop: %d: %w", h.ID, err)
			}
			out = append(out, sources.Raw{
				SourceID: fmt.Sprint(h.ID),
				URL:      eventURL(h.SeoURL, h.Public),
				Body:     body,
				Volatile: vol,
			})
		}
		if page >= sp.Data.LastPage {
			break
		}
		if page == s.MaxPages {
			slog.Warn("unstop: limite de páginas atingido", "max_pages", s.MaxPages, "last_page", sp.Data.LastPage)
		}
	}
	slog.Info("unstop: filtro de hackathons", "vistos", seen, "dentro", len(out),
		"fora_nao_hackathon", notHackathon, "fora_inscricoes_fechadas", closed)
	return out, nil
}

// filterRule devolve a regra do filtro "é um hackathon?" que deita o item
// fora, ou "" se ele passa. O tipo vê-se primeiro.
func filterRule(h head, text string) string {
	switch {
	case h.Type != "hackathons":
		return sources.RuleNotHackathonType
	case !extract.LooksLikeHackathon(h.Title, text):
		return sources.RuleNoHackTerm
	}
	return ""
}

// reject guarda um item rejeitado pelo filtro. Um item que não se consiga
// limpar fica só no log: um rejeitado nunca faz falhar o List.
func (s *Source) reject(item json.RawMessage, h head, rule, text string) {
	body, err := cleanBody(item)
	if err != nil {
		slog.Warn("unstop: rejeitado sem corpo", "id", h.ID, "err", err)
		return
	}
	s.rejected = append(s.rejected, sources.Rejection{
		Raw:     sources.Raw{SourceID: fmt.Sprint(h.ID), URL: eventURL(h.SeoURL, h.Public), Body: body},
		Rule:    rule,
		Excerpt: sources.Excerpt(text),
	})
}

// volatile são os campos que mudam sem o evento mudar, a qualquer nível do
// item (o festival, por exemplo, traz o seu próprio regnRequirements):
//   - contagens: registerCount (o de topo vai para o Raw.Volatile), viewsCount;
//   - o tempo que falta: remainingDaysArray, remain_days, remaining_time;
//   - metadados de edição: updated_at;
//   - imagens, que não se usam (regra 7): logoUrl, logoUrl2, logos, thumb.
var volatile = map[string]bool{
	"registerCount": true, "viewsCount": true,
	"remainingDaysArray": true, "remain_days": true, "remaining_time": true,
	"updated_at": true,
	"logoUrl":    true, "logoUrl2": true, "logos": true, "thumb": true,
}

func cleanBody(item json.RawMessage) (json.RawMessage, error) {
	dec := json.NewDecoder(bytes.NewReader(item))
	dec.UseNumber()
	var m map[string]any
	if err := dec.Decode(&m); err != nil {
		return nil, err
	}
	if m == nil {
		return nil, fmt.Errorf("esperava um objeto JSON")
	}
	dropVolatile(m)
	// festival.regnRequirements é a configuração de inscrição do festival, não
	// do hackathon, e não é estável: medido a 8/12, o reg_status ("FINISHED",
	// "STARTED") desapareceu da resposta entre dois runs com 10 min de intervalo.
	if f, ok := m["festival"].(map[string]any); ok {
		delete(f, "regnRequirements")
	}
	return json.Marshal(m) // as chaves de um map saem ordenadas
}

func dropVolatile(v any) {
	switch x := v.(type) {
	case map[string]any:
		for k, child := range x {
			if volatile[k] {
				delete(x, k)
				continue
			}
			dropVolatile(child)
		}
	case []any:
		for _, child := range x {
			dropVolatile(child)
		}
	}
}

func eventURL(seo, public string) string {
	if seo != "" {
		return seo
	}
	return "https://unstop.com/" + strings.TrimPrefix(public, "/")
}

// item são os campos que o Normalize lê do Body.
type item struct {
	ID           int64  `json:"id"`
	Title        string `json:"title"`
	SeoURL       string `json:"seo_url"`
	PublicURL    string `json:"public_url"`
	Region       string `json:"region"`
	Status       string `json:"status"`
	EndDate      string `json:"end_date"`
	Organisation *struct {
		Name string `json:"name"`
	} `json:"organisation"`
	Address *struct {
		City    string `json:"city"`
		State   string `json:"state"`
		Country *struct {
			Name string `json:"name"`
			ISO  string `json:"iso"`
		} `json:"country"`
	} `json:"address_with_country_logo"`
	Prizes  []prize `json:"prizes"`
	Filters []struct {
		Name string `json:"name"`
		Type string `json:"type"`
	} `json:"filters"`
	Workfunction []struct {
		Name string `json:"name"`
	} `json:"workfunction"`
	Regn *struct {
		EndRegnDt string `json:"end_regn_dt"`
		MinTeam   *int   `json:"min_team_size"`
		MaxTeam   *int   `json:"max_team_size"`
	} `json:"regnRequirements"`
}

type prize struct {
	Cash         *float64 `json:"cash"`
	CurrencyCode string   `json:"currencyCode"`
	PrizeType    *string  `json:"prize_type"`
}

// Normalize implementa sources.Source. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var it item
	if err := json.Unmarshal(r.Body, &it); err != nil {
		return model.Hackathon{}, fmt.Errorf("unstop: %s: %w", r.SourceID, err)
	}
	h := model.Hackathon{
		Source:       name,
		SourceID:     fmt.Sprint(it.ID),
		Kind:         model.KindHackathon,
		Name:         strings.TrimSpace(it.Title),
		URL:          eventURL(it.SeoURL, it.PublicURL),
		SourceStatus: it.Status,
	}
	switch it.Region {
	case "online":
		h.Format = model.FormatRemote
	case "offline":
		h.Format = model.FormatInPerson
	case "hybrid":
		h.Format = model.FormatHybrid
	}
	// A morada só conta para eventos presenciais ou híbridos: nos online é a
	// do organizador.
	if (h.Format == model.FormatInPerson || h.Format == model.FormatHybrid) && it.Address != nil {
		country, iso := "", ""
		if it.Address.Country != nil {
			country, iso = it.Address.Country.Name, strings.ToUpper(strings.TrimSpace(it.Address.Country.ISO))
		}
		h.Location = joinNonEmpty(", ", it.Address.City, it.Address.State, country)
		if len(iso) == 2 {
			h.CountryCode = iso
		}
	}
	if it.Organisation != nil && strings.TrimSpace(it.Organisation.Name) != "" {
		h.Organizers = []string{strings.TrimSpace(it.Organisation.Name)}
	}

	var err error
	if h.EndsAt, err = timestamp(it.EndDate); err != nil {
		return model.Hackathon{}, fmt.Errorf("unstop: %d: end_date: %w", it.ID, err)
	}
	if it.Regn != nil {
		if h.RegistrationDeadline, err = timestamp(it.Regn.EndRegnDt); err != nil {
			return model.Hackathon{}, fmt.Errorf("unstop: %d: end_regn_dt: %w", it.ID, err)
		}
		h.TeamMin, h.TeamMax = it.Regn.MinTeam, it.Regn.MaxTeam
	}

	var elig []string
	for _, f := range it.Filters {
		if f.Type == "eligible" && strings.TrimSpace(f.Name) != "" {
			elig = append(elig, strings.TrimSpace(f.Name))
		}
	}
	// "; " porque alguns nomes já têm vírgulas ("Arts, Commerce, Sciences & Others").
	h.Eligibility = strings.Join(elig, "; ")
	for _, w := range it.Workfunction {
		if n := strings.TrimSpace(w.Name); n != "" {
			h.Themes = append(h.Themes, n)
		}
	}
	h.PrizeTotal, h.PrizeCurrency, h.PrizeCashCount = prizeTotal(it.Prizes)
	if len(r.Volatile) > 0 {
		var v volatileData
		if err := json.Unmarshal(r.Volatile, &v); err != nil {
			return model.Hackathon{}, fmt.Errorf("unstop: %d: Volatile: %w", it.ID, err)
		}
		h.Participants = v.Participants
	}
	return h, nil
}

// prizeTotal soma os prémios em dinheiro. Os de prize_type "kind" (em
// espécie, mesmo com valor) ficam de fora. Se houver mais de uma moeda, não
// se soma (não há câmbio no ingest): fica só a contagem.
func prizeTotal(ps []prize) (*int64, string, *int) {
	sum := map[string]float64{}
	count := 0
	for _, p := range ps {
		if p.Cash == nil || *p.Cash <= 0 || (p.PrizeType != nil && *p.PrizeType == "kind") {
			continue
		}
		count++
		sum[strings.ToUpper(strings.TrimSpace(p.CurrencyCode))] += *p.Cash
	}
	if count == 0 {
		return nil, "", nil
	}
	if len(sum) != 1 {
		return nil, "", model.Ptr(count)
	}
	for code, v := range sum {
		if len(code) != 3 {
			return nil, "", model.Ptr(count)
		}
		return model.Ptr(int64(math.Round(v))), code, model.Ptr(count)
	}
	return nil, "", nil // inalcançável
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

func joinNonEmpty(sep string, parts ...string) string {
	var keep []string
	for _, p := range parts {
		if p = strings.TrimSpace(p); p != "" {
			keep = append(keep, p)
		}
	}
	return strings.Join(keep, sep)
}
