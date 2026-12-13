package kaggle

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const (
	name           = "kaggle"
	gettingStarted = "Getting Started"
)

// Credentials é a chave pessoal: um token novo (Bearer) ou o par antigo
// utilizador + chave (Basic). Nunca vai para logs nem para o Body.
type Credentials struct {
	Token    string
	Username string
	Key      string
}

func (c Credentials) ok() bool { return c.Token != "" || (c.Username != "" && c.Key != "") }

func (c Credentials) header() http.Header {
	h := http.Header{"Accept": {"application/json"}}
	if c.Token != "" {
		h.Set("Authorization", "Bearer "+c.Token)
	} else {
		raw := c.Username + ":" + c.Key
		h.Set("Authorization", "Basic "+base64.StdEncoding.EncodeToString([]byte(raw)))
	}
	return h
}

// ErrNoCredentials: não há chave em nenhum dos sítios onde o cliente oficial a procura.
var ErrNoCredentials = errors.New("kaggle: sem chave (KAGGLE_API_TOKEN, KAGGLE_USERNAME/KAGGLE_KEY, access_token ou kaggle.json)")

// Source lê /api/v1/competitions/list, ordenado pelo prazo mais longe primeiro,
// e pára na primeira página que já só tem competições fechadas. As "Getting
// Started" (Titanic e companhia) ficam de fora: são permanentes, sem prémio e
// com prazo em 2030 (11 das 22 abertas a 13/12/2026, D60).
type Source struct {
	APIURL   string // por omissão https://www.kaggle.com/api/v1
	SiteURL  string // por omissão https://www.kaggle.com
	MaxPages int
	Creds    func() (Credentials, error)
	Now      func() time.Time
}

// New devolve a fonte com os URLs reais e a chave do ambiente.
func New() *Source {
	return &Source{
		APIURL:   "https://www.kaggle.com/api/v1",
		SiteURL:  "https://www.kaggle.com",
		MaxPages: 10,
		Creds:    EnvCredentials,
		Now:      time.Now,
	}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// Configured implementa sources.Configured: sem chave, o ingest de todas as fontes
// salta o Kaggle em vez de falhar.
func (s *Source) Configured() (bool, string) {
	if _, err := s.Creds(); err != nil {
		return false, err.Error()
	}
	return true, ""
}

// EnvCredentials procura a chave por esta ordem: KAGGLE_API_TOKEN, KAGGLE_USERNAME
// + KAGGLE_KEY, e depois, em $KAGGLE_CONFIG_DIR ou ~/.kaggle, o ficheiro
// access_token (só o token novo) e o kaggle.json (par antigo).
func EnvCredentials() (Credentials, error) {
	if t := strings.TrimSpace(os.Getenv("KAGGLE_API_TOKEN")); t != "" {
		return Credentials{Token: t}, nil
	}
	c := Credentials{
		Username: strings.TrimSpace(os.Getenv("KAGGLE_USERNAME")),
		Key:      strings.TrimSpace(os.Getenv("KAGGLE_KEY")),
	}
	if c.ok() {
		return c, nil
	}
	dir := os.Getenv("KAGGLE_CONFIG_DIR")
	if dir == "" {
		home, err := os.UserHomeDir()
		if err != nil {
			return Credentials{}, ErrNoCredentials
		}
		dir = filepath.Join(home, ".kaggle")
	}
	if b, err := os.ReadFile(filepath.Join(dir, "access_token")); err == nil {
		// O Bloco de Notas pode gravar com BOM; o token nunca o tem.
		if t := strings.TrimSpace(strings.TrimPrefix(string(b), "\ufeff")); t != "" {
			return Credentials{Token: t}, nil
		}
	}
	b, err := os.ReadFile(filepath.Join(dir, "kaggle.json"))
	if err != nil {
		return Credentials{}, ErrNoCredentials
	}
	var f struct {
		Username string `json:"username"`
		Key      string `json:"key"`
	}
	if err := json.Unmarshal(b, &f); err != nil {
		return Credentials{}, fmt.Errorf("kaggle: kaggle.json inválido: %w", err)
	}
	c = Credentials{Username: strings.TrimSpace(f.Username), Key: strings.TrimSpace(f.Key)}
	if !c.ok() {
		return Credentials{}, ErrNoCredentials
	}
	return c, nil
}

// apiItem é uma competição tal como a API a dá. Só se lê o que é facto; a
// descrição, o userHasEntered e o userRank (dependem da conta) ficam de fora.
type apiItem struct {
	ID               json.Number `json:"id"`
	Ref              string      `json:"ref"`
	Title            string      `json:"title"`
	URL              string      `json:"url"`
	OrganizationName string      `json:"organizationName"`
	Category         string      `json:"category"`
	Reward           string      `json:"reward"`
	Tags             []tag       `json:"tags"`
	Deadline         string      `json:"deadline"`
	EnabledDate      string      `json:"enabledDate"`
	MergerDeadline   string      `json:"mergerDeadline"`
	MaxTeamSize      *int        `json:"maxTeamSize"`
	EvaluationMetric string      `json:"evaluationMetric"`
	KernelsOnly      bool        `json:"isKernelsSubmissionsOnly"`
	SubmissionsOff   bool        `json:"submissionsDisabled"`
	TeamCount        *int        `json:"teamCount"`
}

type tag struct {
	Name string `json:"name"`
}

// body é o Raw.Body: os factos, sem o teamCount (cresce todos os dias).
type body struct {
	ID               string   `json:"id"`
	Ref              string   `json:"ref"`
	Title            string   `json:"title"`
	OrganizationName string   `json:"organization_name,omitempty"`
	Category         string   `json:"category,omitempty"`
	Reward           string   `json:"reward,omitempty"`
	Tags             []string `json:"tags,omitempty"`
	Deadline         string   `json:"deadline,omitempty"`
	EnabledDate      string   `json:"enabled_date,omitempty"`
	MergerDeadline   string   `json:"merger_deadline,omitempty"`
	MaxTeamSize      *int     `json:"max_team_size,omitempty"`
	EvaluationMetric string   `json:"evaluation_metric,omitempty"`
	KernelsOnly      bool     `json:"kernels_only,omitempty"`
}

type volatile struct {
	Teams *int `json:"teams,omitempty"`
}

// List lê as páginas e guarda as competições com prazo no futuro.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	creds, err := s.Creds()
	if err != nil {
		return nil, err
	}
	now := s.Now()
	var out []sources.Raw
	seen := map[string]bool{}
	for page := 1; ; page++ {
		if page > s.MaxPages {
			slog.Warn("kaggle: limite de páginas atingido", "max_pages", s.MaxPages)
			break
		}
		items, err := s.page(ctx, c, creds, page)
		if err != nil {
			return nil, err
		}
		open := 0
		for _, it := range items {
			slug := slugOf(it)
			if slug == "" {
				return nil, fmt.Errorf("kaggle: página %d: competição sem ref", page)
			}
			if seen[slug] || !isOpen(it, now) {
				continue
			}
			seen[slug] = true
			open++ // conta para a paragem mesmo que fique de fora a seguir
			if it.Category == gettingStarted {
				continue
			}
			r, err := s.raw(slug, it)
			if err != nil {
				return nil, err
			}
			out = append(out, r)
		}
		// Ordenadas pelo prazo mais longe primeiro: uma página sem nenhuma aberta
		// quer dizer que as seguintes também já fecharam.
		if len(items) == 0 || open == 0 {
			break
		}
	}
	return out, nil
}

func (s *Source) page(ctx context.Context, c *httpx.Client, creds Credentials, page int) ([]apiItem, error) {
	// Sem "category": a API recusa "all" (HTTP 400, "Unrecognized HostSegment
	// enum value", 13/12/2026) e, sem ela, já dá todas as categorias.
	q := url.Values{
		"group":  {"general"},
		"sortBy": {"latestDeadline"},
		"page":   {fmt.Sprint(page)},
	}
	u := s.APIURL + "/competitions/list?" + q.Encode()
	resp, err := c.Get(ctx, u, creds.header())
	if err != nil {
		return nil, fmt.Errorf("kaggle: página %d: %w", page, err)
	}
	// A API antiga dá uma lista; a nova embrulha-a em {"competitions": [...]}.
	var items []apiItem
	if err := json.Unmarshal(resp.Body, &items); err == nil {
		return items, nil
	}
	var wrapped struct {
		Competitions []apiItem `json:"competitions"`
	}
	if err := json.Unmarshal(resp.Body, &wrapped); err != nil {
		return nil, fmt.Errorf("kaggle: página %d: JSON inesperado: %w", page, err)
	}
	return wrapped.Competitions, nil
}

// slugOf é o id estável: o fim do URL da competição ("titanic"), que é o que a
// CLI chama ref. A API às vezes dá o URL inteiro em ref.
func slugOf(it apiItem) string {
	for _, v := range []string{it.Ref, it.URL} {
		v = strings.TrimRight(strings.TrimSpace(v), "/")
		if v == "" {
			continue
		}
		if i := strings.LastIndex(v, "/"); i >= 0 {
			v = v[i+1:]
		}
		if v != "" {
			return v
		}
	}
	return ""
}

func isOpen(it apiItem, now time.Time) bool {
	if it.SubmissionsOff {
		return false
	}
	t, ok := parseTime(it.Deadline)
	return ok && t.After(now)
}

func (s *Source) raw(slug string, it apiItem) (sources.Raw, error) {
	b := body{
		ID: it.ID.String(), Ref: slug, Title: strings.TrimSpace(it.Title),
		OrganizationName: strings.TrimSpace(it.OrganizationName), Category: it.Category,
		Reward: strings.TrimSpace(it.Reward), Deadline: it.Deadline, EnabledDate: it.EnabledDate,
		MergerDeadline: it.MergerDeadline,
		MaxTeamSize:    it.MaxTeamSize, EvaluationMetric: it.EvaluationMetric, KernelsOnly: it.KernelsOnly,
	}
	for _, t := range it.Tags {
		if n := strings.TrimSpace(t.Name); n != "" {
			b.Tags = append(b.Tags, n)
		}
	}
	raw, err := json.Marshal(b)
	if err != nil {
		return sources.Raw{}, fmt.Errorf("kaggle: %s: %w", slug, err)
	}
	r := sources.Raw{SourceID: slug, URL: s.SiteURL + "/competitions/" + url.PathEscape(slug), Body: raw}
	if it.TeamCount != nil {
		if r.Volatile, err = json.Marshal(volatile{Teams: it.TeamCount}); err != nil {
			return sources.Raw{}, fmt.Errorf("kaggle: %s: %w", slug, err)
		}
	}
	return r, nil
}

// Normalize implementa sources.Source. É pura: só lê r.Body e r.Volatile.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var b body
	if err := json.Unmarshal(r.Body, &b); err != nil {
		return model.Hackathon{}, fmt.Errorf("kaggle: body inválido: %w", err)
	}
	var v volatile
	if len(r.Volatile) > 0 {
		if err := json.Unmarshal(r.Volatile, &v); err != nil {
			return model.Hackathon{}, fmt.Errorf("kaggle: volatile inválido: %w", err)
		}
	}
	h := model.Hackathon{
		Source:       name,
		SourceID:     b.Ref,
		Kind:         model.KindMLCompetition,
		Name:         b.Title,
		URL:          r.URL,
		Format:       model.FormatRemote, // as competições do Kaggle são todas online
		Participants: v.Teams,            // equipas, não pessoas (BLUEPRINT)
		TeamMax:      b.MaxTeamSize,
		Themes:       themes(b.Category, b.Tags),
		SourceStatus: "open",
	}
	if b.OrganizationName != "" {
		h.Organizers = []string{b.OrganizationName}
	}
	for _, f := range []struct {
		dst *string
		src string
	}{
		{&h.StartsAt, b.EnabledDate},
		{&h.EndsAt, b.Deadline},
		{&h.SubmissionDeadline, b.Deadline},
		// registration_deadline fica vazio: a API não dá o "entry deadline" e o
		// mergerDeadline (fusão de equipas) não é a mesma coisa.
	} {
		if t, ok := parseTime(f.src); ok {
			*f.dst = model.Timestamp(t)
		} else if strings.TrimSpace(f.src) != "" {
			return model.Hackathon{}, fmt.Errorf("kaggle: %s: data inválida %q", b.Ref, f.src)
		}
	}
	// "50,000 Usd" é dinheiro; "Knowledge", "Kudos", "Swag" ou "3 Swag" não.
	if amount, cur, ok := extract.Money(b.Reward); ok && cur != "" && amount > 0 {
		h.PrizeTotal, h.PrizeCurrency = model.Ptr(amount), cur
	}
	return h, nil
}

// parseTime lê as datas da API ("2027-03-01T23:59:00Z", com ou sem fração).
func parseTime(s string) (time.Time, bool) {
	s = strings.TrimSpace(s)
	if s == "" {
		return time.Time{}, false
	}
	for _, layout := range []string{time.RFC3339Nano, "2006-01-02T15:04:05", "2006-01-02T15:04:05.999999999"} {
		if t, err := time.Parse(layout, s); err == nil {
			return t.UTC(), true
		}
	}
	return time.Time{}, false
}

func themes(category string, tags []string) []string {
	var out []string
	seen := map[string]bool{}
	for _, t := range append([]string{category}, tags...) {
		t = strings.TrimSpace(t)
		if t == "" || seen[strings.ToLower(t)] {
			continue
		}
		seen[strings.ToLower(t)] = true
		out = append(out, t)
	}
	return out
}
