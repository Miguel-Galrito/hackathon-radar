package zindi

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/url"
	"regexp"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "zindi"

// Source lê /v1/competitions (lista) e /v1/competitions/{id} (detalhe, para o
// tamanho da equipa, o fim das submissões e os temas).
type Source struct {
	APIURL   string // por omissão https://api.zindi.world
	SiteURL  string // base das páginas públicas, por omissão https://zindi.world
	PerPage  int    // itens por página (per_page)
	MaxPages int    // teto de páginas por run
	Now      func() time.Time
}

// New devolve a fonte com os URLs reais.
func New() *Source {
	return &Source{
		APIURL:   "https://api.zindi.world",
		SiteURL:  "https://zindi.world",
		PerPage:  50,
		MaxPages: 20,
		Now:      time.Now,
	}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// listPage é uma página de /v1/competitions. A API põe as competições abertas
// primeiro e diz quantas há em meta.open_count.
type listPage struct {
	Data []listItem `json:"data"`
	Meta struct {
		TotalCount int `json:"total_count"`
		OpenCount  int `json:"open_count"`
	} `json:"meta"`
}

// listItem é um item da lista: os factos (item) e o contador de inscritos,
// que vai para o Raw.Volatile e não para o Body.
type listItem struct {
	item
	ParticipationsCount *int `json:"participations_count"`
}

// item são os factos da lista que vão para o Body. Ficam de fora a imagem, o
// is_participant (depende do utilizador), o show_ranks/sealed (estado do
// leaderboard) e o participations_count (cresce ao longo do dia).
type item struct {
	ID                 string  `json:"id"`
	Title              string  `json:"title"`
	Kind               string  `json:"kind"`
	Open               bool    `json:"open"`
	StartTime          *string `json:"start_time"`
	EndTime            *string `json:"end_time"`
	EntriesCloseAt     *string `json:"entries_close_at"`
	Reward             string  `json:"reward"`
	RewardType         string  `json:"reward_type"`
	Organization       *string `json:"organization"`
	IsAccessRestricted bool    `json:"is_access_restricted"`
	SecretCodeRequired bool    `json:"secret_code_required"`
}

// detail são os campos extra do detalhe. O resto (regras, descrição,
// ficheiros, leaderboard) fica de fora: os termos não deixam guardar o
// material do site e não é preciso para o ranking.
type detail struct {
	AllowTeams                *bool    `json:"allow_teams"`
	MaxTeam                   *int     `json:"max_number_of_participants_per_team"`
	SubmissionsClosedAt       *string  `json:"submissions_closed_at"`
	City                      *string  `json:"city"`
	Country                   *string  `json:"country"`
	CountryCode               *string  `json:"countrycode"`
	RequiresPhoneVerification bool     `json:"requires_phone_verification"`
	Industry                  []string `json:"industry"`
	Skills                    []string `json:"skills"`
}

// body é o Raw.Body: lista + detalhe, só com factos.
type body struct {
	item
	detail
}

// volatile é o Raw.Volatile: os números que mudam sem a competição mudar.
type volatile struct {
	Participants *int `json:"participants,omitempty"`
}

// keep: abertas, ou ainda por abrir (início no futuro).
func (it item) keep(now time.Time) bool {
	if it.Open {
		return true
	}
	if it.StartTime == nil {
		return false
	}
	t, err := time.Parse(time.RFC3339, *it.StartTime)
	return err == nil && t.After(now)
}

// List lê as páginas até ter as open_count abertas (ou até uma página sem
// nenhuma que sirva, já que as abertas vêm primeiro) e junta o detalhe de cada
// uma. Um detalhe que falhe tira só esse item; se falharem todos, é erro.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	now := s.Now()
	var picked []listItem
	open := 0
	for page := 0; ; page++ {
		if page >= s.MaxPages {
			slog.Warn("zindi: limite de páginas atingido", "max_pages", s.MaxPages)
			break
		}
		u := fmt.Sprintf("%s/v1/competitions?page=%d&per_page=%d", s.APIURL, page, s.PerPage)
		var lp listPage
		if err := c.GetJSON(ctx, u, &lp); err != nil {
			return nil, fmt.Errorf("zindi: página %d: %w", page, err)
		}
		kept := 0
		for _, it := range lp.Data {
			if it.ID == "" {
				return nil, fmt.Errorf("zindi: página %d: competição sem id", page)
			}
			if !it.keep(now) {
				continue
			}
			picked = append(picked, it)
			kept++
			if it.Open {
				open++
			}
		}
		if len(lp.Data) < s.PerPage || kept == 0 || (lp.Meta.OpenCount > 0 && open >= lp.Meta.OpenCount) {
			break
		}
	}

	out := make([]sources.Raw, 0, len(picked))
	var errs []error
	for _, it := range picked {
		d, err := s.detail(ctx, c, it.ID)
		if err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			slog.Warn("zindi: detalhe falhou; competição ignorada neste run", "id", it.ID, "err", err)
			errs = append(errs, err)
			continue
		}
		raw, err := s.raw(it, d)
		if err != nil {
			return nil, err
		}
		out = append(out, raw)
	}
	if len(picked) > 0 && len(out) == 0 {
		return nil, fmt.Errorf("zindi: todos os detalhes falharam: %w", errors.Join(errs...))
	}
	return sources.Partial(out, errs)
}

// raw junta a lista e o detalhe: os factos no Body, os inscritos no Volatile.
func (s *Source) raw(it listItem, d detail) (sources.Raw, error) {
	b, err := json.Marshal(body{item: it.item, detail: d})
	if err != nil {
		return sources.Raw{}, fmt.Errorf("zindi: %s: %w", it.ID, err)
	}
	r := sources.Raw{SourceID: it.ID, URL: s.pageURL(it.ID), Body: b}
	if it.ParticipationsCount != nil {
		if r.Volatile, err = json.Marshal(volatile{Participants: it.ParticipationsCount}); err != nil {
			return sources.Raw{}, fmt.Errorf("zindi: %s: %w", it.ID, err)
		}
	}
	return r, nil
}

func (s *Source) detail(ctx context.Context, c *httpx.Client, id string) (detail, error) {
	var resp struct {
		Data detail `json:"data"`
	}
	u := fmt.Sprintf("%s/v1/competitions/%s", s.APIURL, url.PathEscape(id))
	if err := c.GetJSON(ctx, u, &resp); err != nil {
		return detail{}, fmt.Errorf("zindi: detalhe de %s: %w", id, err)
	}
	return resp.Data, nil
}

func (s *Source) pageURL(id string) string {
	return s.SiteURL + "/competitions/" + url.PathEscape(id)
}

var reISO2 = regexp.MustCompile(`^[A-Za-z]{2}$`)

// Normalize implementa sources.Source. É pura: só lê r.Body.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var b body
	if err := json.Unmarshal(r.Body, &b); err != nil {
		return model.Hackathon{}, fmt.Errorf("zindi: body inválido: %w", err)
	}
	var v volatile
	if len(r.Volatile) > 0 {
		if err := json.Unmarshal(r.Volatile, &v); err != nil {
			return model.Hackathon{}, fmt.Errorf("zindi: volatile inválido: %w", err)
		}
	}
	h := model.Hackathon{
		Source:       name,
		SourceID:     b.ID,
		Kind:         model.KindMLCompetition,
		Name:         strings.TrimSpace(b.Title),
		URL:          r.URL,
		Participants: v.Participants,
		Themes:       themes(b.Industry, b.Skills),
		SourceStatus: "closed",
	}
	if b.Open {
		h.SourceStatus = "open"
	}
	if b.Organization != nil && strings.TrimSpace(*b.Organization) != "" {
		h.Organizers = []string{strings.TrimSpace(*b.Organization)}
	}

	var err error
	for _, f := range []struct {
		dst *string
		src *string
		col string
	}{
		{&h.StartsAt, b.StartTime, "start_time"},
		{&h.EndsAt, b.EndTime, "end_time"},
		{&h.RegistrationDeadline, b.EntriesCloseAt, "entries_close_at"},
		{&h.SubmissionDeadline, b.SubmissionsClosedAt, "submissions_closed_at"},
	} {
		if *f.dst, err = timestamp(f.src); err != nil {
			return model.Hackathon{}, fmt.Errorf("zindi: %s: %s: %w", b.ID, f.col, err)
		}
	}

	// Só os prémios em dinheiro: reward_type "prize" e um valor com moeda
	// ("$10 000 USD", "€25 000 EUR"). "To be awarded" ou pontos ficam vazios.
	if b.RewardType == "prize" {
		if amount, cur, ok := extract.Money(b.Reward); ok && cur != "" {
			h.PrizeTotal, h.PrizeCurrency = model.Ptr(amount), cur
		}
	}

	if b.AllowTeams != nil {
		switch {
		case !*b.AllowTeams:
			h.TeamMax = model.Ptr(1)
		case b.MaxTeam != nil && *b.MaxTeam > 0:
			h.TeamMax = model.Ptr(*b.MaxTeam)
		}
	}

	if b.CountryCode != nil && reISO2.MatchString(*b.CountryCode) {
		h.CountryCode = strings.ToUpper(*b.CountryCode)
	}
	h.Location = joinNonEmpty(", ", deref(b.City), deref(b.Country))

	var elig []string
	if b.IsAccessRestricted {
		elig = append(elig, "acesso restrito")
	}
	if b.SecretCodeRequired {
		elig = append(elig, "requer código secreto")
	}
	if b.RequiresPhoneVerification {
		elig = append(elig, "requer verificação por telefone")
	}
	h.Eligibility = strings.Join(elig, "; ")
	return h, nil
}

// timestamp converte "2027-02-14T23:59:00.000Z" para RFC 3339 em UTC.
func timestamp(s *string) (string, error) {
	if s == nil || strings.TrimSpace(*s) == "" {
		return "", nil
	}
	t, err := time.Parse(time.RFC3339, strings.TrimSpace(*s))
	if err != nil {
		return "", err
	}
	return model.Timestamp(t), nil
}

// themes junta as indústrias e as competências, sem repetidos.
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

func deref(p *string) string {
	if p == nil {
		return ""
	}
	return strings.TrimSpace(*p)
}

func joinNonEmpty(sep string, parts ...string) string {
	var out []string
	for _, p := range parts {
		if p != "" {
			out = append(out, p)
		}
	}
	return strings.Join(out, sep)
}
