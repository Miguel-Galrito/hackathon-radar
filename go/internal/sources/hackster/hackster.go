package hackster

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"html"
	"log/slog"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "hackster"

// Source lê www.hackster.io/contests e a página de cada concurso.
type Source struct {
	BaseURL string // por omissão https://www.hackster.io
	Now     func() time.Time
}

// New devolve a fonte com o URL real.
func New() *Source {
	return &Source{BaseURL: "https://www.hackster.io", Now: time.Now}
}

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// contestsPage é o JSON ContestsPage. "competition" e "challenge" são os
// concursos ativos; "recent" são os já julgados e "giveaways" são sorteios,
// que não são concursos (ficam de fora).
type contestsPage struct {
	Competition []contest `json:"competition"`
	Challenge   []contest `json:"challenge"`
}

type contest struct {
	ID                 int     `json:"id"`
	Name               string  `json:"name"`
	URL                string  `json:"url"` // caminho, por exemplo /contests/junkdrawer26
	ContestType        string  `json:"contest_type"`
	Status             string  `json:"status"`
	IsRegistrationOpen bool    `json:"is_registration_open"`
	StartDate          string  `json:"start_date_in_pdt"`
	EndDate            string  `json:"end_date_in_pdt"`
	PreRegStart        *string `json:"pre_registration_start_date"`
	Sponsors           []struct {
		Name string `json:"name"`
	} `json:"sponsors"`
	Prize *struct {
		Name      string `json:"name"`
		CashValue *int64 `json:"cash_value"`
	} `json:"prize"`
}

// brief é o JSON ContestBriefPage da página do concurso.
type brief struct {
	Challenge struct {
		WinnersAnnouncedDate *string `json:"winners_announced_date"`
	} `json:"challenge"`
}

// body é o Raw.Body. Fica de fora o que muda sem o concurso mudar: imagens
// (URLs do imgix), contagens de inscritos e de submissões e links de
// partilha. O prize_pool é o texto da página ("$14,000+"); o top_prize é só o
// prémio em destaque.
type body struct {
	ID               int      `json:"id"`
	Name             string   `json:"name"`
	Path             string   `json:"path"`
	ContestType      string   `json:"contest_type"`
	Status           string   `json:"status"`
	RegistrationOpen bool     `json:"is_registration_open"`
	StartDate        string   `json:"start_date"`
	EndDate          string   `json:"end_date"`
	PreRegStart      string   `json:"pre_registration_start_date,omitempty"`
	WinnersAnnounced string   `json:"winners_announced_date,omitempty"`
	Sponsors         []string `json:"sponsors"`
	TopPrizeName     string   `json:"top_prize_name,omitempty"`
	TopPrizeValue    *int64   `json:"top_prize_cash_value,omitempty"`
	PrizePool        string   `json:"prize_pool,omitempty"`
}

// volatile é o Raw.Volatile: os inscritos, que crescem ao longo do dia.
type volatile struct {
	Participants *int `json:"participants,omitempty"`
}

// keep: só concursos que ainda não acabaram.
func (c contest) keep(now time.Time) bool {
	end, err := time.Parse(time.RFC3339, c.EndDate)
	return err == nil && end.After(now)
}

// List lê a lista e, para cada concurso ativo, a página dele (1 pedido extra
// por concurso: eram 5 a 8/12/2026). Uma página que falhe tira só esse
// concurso; se falharem todas, é erro.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	resp, err := c.Get(ctx, s.BaseURL+"/contests", nil)
	if err != nil {
		return nil, fmt.Errorf("hackster: lista: %w", err)
	}
	var page contestsPage
	if err := hypernova(resp.Body, "ContestsPage", &page); err != nil {
		return nil, fmt.Errorf("hackster: lista: %w", err)
	}
	now := s.Now()
	var picked []contest
	for _, ct := range append(page.Competition, page.Challenge...) {
		if ct.ID == 0 || !strings.HasPrefix(ct.URL, "/contests/") {
			return nil, fmt.Errorf("hackster: concurso sem id ou url: %+v", ct)
		}
		if ct.keep(now) {
			picked = append(picked, ct)
		}
	}

	out := make([]sources.Raw, 0, len(picked))
	var errs []error
	for _, ct := range picked {
		b, v, err := s.detail(ctx, c, ct)
		if err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			slog.Warn("hackster: página do concurso falhou; concurso ignorado neste run", "id", ct.ID, "err", err)
			errs = append(errs, err)
			continue
		}
		raw := sources.Raw{SourceID: strconv.Itoa(ct.ID), URL: s.BaseURL + ct.URL}
		if raw.Body, err = json.Marshal(b); err != nil {
			return nil, fmt.Errorf("hackster: %d: %w", ct.ID, err)
		}
		if v.Participants != nil {
			if raw.Volatile, err = json.Marshal(v); err != nil {
				return nil, fmt.Errorf("hackster: %d: %w", ct.ID, err)
			}
		}
		out = append(out, raw)
	}
	if len(picked) > 0 && len(out) == 0 {
		return nil, fmt.Errorf("hackster: todas as páginas de concurso falharam: %w", errors.Join(errs...))
	}
	return sources.Partial(out, errs)
}

var (
	rePrizePool    = regexp.MustCompile(`Total prize pool of\s+(\S+)`)
	reParticipants = regexp.MustCompile(`(?s)href="/contests/[^"]+/participants[^"]*"[^>]*>\s*<span[^>]*>\s*Participants\s*</span>\s*<span[^>]*>\s*([\d,]+)\s*</span>`)
)

// detail junta à entrada da lista o que só a página do concurso tem: os
// factos vão para o body, os inscritos para o volatile.
func (s *Source) detail(ctx context.Context, c *httpx.Client, ct contest) (body, volatile, error) {
	resp, err := c.Get(ctx, s.BaseURL+ct.URL, nil)
	if err != nil {
		return body{}, volatile{}, err
	}
	var br brief
	if err := hypernova(resp.Body, "ContestBriefPage", &br); err != nil {
		return body{}, volatile{}, fmt.Errorf("%s: %w", ct.URL, err)
	}
	b := body{
		ID:               ct.ID,
		Name:             html.UnescapeString(strings.TrimSpace(ct.Name)),
		Path:             ct.URL,
		ContestType:      ct.ContestType,
		Status:           ct.Status,
		RegistrationOpen: ct.IsRegistrationOpen,
		StartDate:        ct.StartDate,
		EndDate:          ct.EndDate,
		PreRegStart:      deref(ct.PreRegStart),
		WinnersAnnounced: deref(br.Challenge.WinnersAnnouncedDate),
	}
	for _, sp := range ct.Sponsors {
		if n := html.UnescapeString(strings.TrimSpace(sp.Name)); n != "" {
			b.Sponsors = append(b.Sponsors, n)
		}
	}
	if ct.Prize != nil {
		b.TopPrizeName = html.UnescapeString(strings.TrimSpace(ct.Prize.Name))
		b.TopPrizeValue = ct.Prize.CashValue
	}
	if m := rePrizePool.FindStringSubmatch(extract.Text(string(resp.Body))); m != nil {
		b.PrizePool = m[1]
	}
	var v volatile
	if m := reParticipants.FindSubmatch(resp.Body); m != nil {
		if n, err := strconv.Atoi(strings.ReplaceAll(string(m[1]), ",", "")); err == nil {
			v.Participants = &n
		}
	}
	return b, v, nil
}

// hypernova lê o JSON de um <script type="application/json"
// data-hypernova-key="key">, que vem dentro de um comentário <!-- ... -->.
func hypernova(doc []byte, key string, v any) error {
	text, ok := extract.ScriptText(doc, "data-hypernova-key", key)
	if !ok {
		return fmt.Errorf("sem o JSON %s na página", key)
	}
	text = strings.TrimSpace(text)
	text = strings.TrimSuffix(strings.TrimPrefix(text, "<!--"), "-->")
	if err := json.Unmarshal([]byte(text), v); err != nil {
		return fmt.Errorf("JSON %s inválido: %w", key, err)
	}
	return nil
}

// Normalize implementa sources.Source. É pura: só lê r.Body.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var b body
	if err := json.Unmarshal(r.Body, &b); err != nil {
		return model.Hackathon{}, fmt.Errorf("hackster: body inválido: %w", err)
	}
	var v volatile
	if len(r.Volatile) > 0 {
		if err := json.Unmarshal(r.Volatile, &v); err != nil {
			return model.Hackathon{}, fmt.Errorf("hackster: volatile inválido: %w", err)
		}
	}
	h := model.Hackathon{
		Source:       name,
		SourceID:     strconv.Itoa(b.ID),
		Kind:         model.KindHackathon,
		Name:         b.Name,
		URL:          r.URL,
		Organizers:   b.Sponsors,
		Participants: v.Participants,
		SourceStatus: b.Status,
	}
	var err error
	if h.StartsAt, err = timestamp(b.StartDate); err != nil {
		return model.Hackathon{}, fmt.Errorf("hackster: %d: start_date: %w", b.ID, err)
	}
	// "Participation open until": é o fim do concurso e o prazo das submissões.
	if h.EndsAt, err = timestamp(b.EndDate); err != nil {
		return model.Hackathon{}, fmt.Errorf("hackster: %d: end_date: %w", b.ID, err)
	}
	h.SubmissionDeadline = h.EndsAt
	// "$14,000+" lê-se como 14000 USD (o "+" quer dizer "pelo menos").
	if amount, cur, ok := extract.Money(b.PrizePool); ok && cur != "" {
		h.PrizeTotal, h.PrizeCurrency = model.Ptr(amount), cur
	}
	return h, nil
}

// timestamp converte "2027-01-10T23:59:00-08:00" para RFC 3339 em UTC.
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

func deref(p *string) string {
	if p == nil {
		return ""
	}
	return strings.TrimSpace(*p)
}
