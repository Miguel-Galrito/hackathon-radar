package backfill

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Zindi lê as competições terminadas da API pública que o site usa
// (api.zindi.world): a lista /v1/competitions, página a página, e o detalhe
// /v1/competitions/{id} de cada terminada que passa os filtros. A lista dá os
// inscritos (participations_count) mas não quem submeteu; o detalhe dá os dois
// (leaderboard_participations_count). A 13/12/2026 havia 519 fechadas de 529,
// 286 delas privadas [M]; a lista põe as abertas primeiro e as fechadas pelo
// fim, da mais recente para trás. Cada detalhe tem ~90 KB (regras, páginas, ficheiros), mas só se
// leem os factos de zdComp.
//
// Termos (docs/TERMOS.md): ler = cinzento, contra. Entra no histórico só para
// o modelo de concorrência, por decisão do Miguel a 13/12/2026 (D71); nunca vai
// para a página pública. robots.txt de api.zindi.world: sem regras.
type Zindi struct {
	APIURL   string // por omissão https://api.zindi.world
	SiteURL  string // por omissão https://zindi.world
	PerPage  int
	MaxPages int // teto de páginas: chega com folga às 529 de 13/12/2026
	Now      func() time.Time
}

// NewZindi devolve a fonte com os URLs reais.
func NewZindi() *Zindi {
	return &Zindi{APIURL: "https://api.zindi.world", SiteURL: "https://zindi.world", PerPage: 50, MaxPages: 40, Now: time.Now}
}

// Name implementa Source.
func (z *Zindi) Name() string { return "zindi" }

// zdComp são os campos lidos, na lista e no detalhe (o detalhe tem todos os da
// lista). Ficam de fora as regras, as páginas, os ficheiros, a descrição, as
// imagens e o leaderboard em si.
type zdComp struct {
	ID                string  `json:"id"`
	Title             string  `json:"title"`
	Kind              string  `json:"kind"`
	Open              bool    `json:"open"`
	StartTime         *string `json:"start_time"`
	EndTime           *string `json:"end_time"`
	Reward            string  `json:"reward"`
	RewardType        string  `json:"reward_type"`
	Participations    *int    `json:"participations_count"`
	LeaderboardPeople *int    `json:"leaderboard_participations_count"`
	AccessRestricted  bool    `json:"is_access_restricted"`
	SecretCode        bool    `json:"secret_code_required"`
}

type zdList struct {
	Data []zdComp `json:"data"`
	Meta struct {
		TotalCount int `json:"total_count"`
	} `json:"meta"`
}

// skip diz porque é que uma competição fica de fora ("" se entra), com o que a
// lista já tem. Sem leaderboard_participations_count (só no detalhe) não se
// decide aqui.
func (c zdComp) skip(now time.Time) string {
	switch {
	case c.Open:
		return "aberta"
	case c.AccessRestricted || c.SecretCode:
		return "privada"
	case c.Participations == nil || *c.Participations <= 0:
		return "sem inscritos"
	}
	end, ok := utc(deref(c.EndTime))
	if !ok {
		return "sem data de fim"
	}
	if t, _ := time.Parse(time.RFC3339, end); !t.Before(now) {
		return "ainda não acabou"
	}
	return ""
}

// event converte o detalhe. O category fica vazio: o ranking não sabe o tipo
// das competições abertas e o modelo tem de ver o mesmo grupo no treino e no
// ranking (D71). O prize_count também fica vazio, como no ingest.
func (z *Zindi) event(c zdComp) model.PastEvent {
	e := model.PastEvent{
		Source: z.Name(), SourceID: c.ID, Kind: model.KindMLCompetition,
		Name: strings.TrimSpace(c.Title), URL: z.SiteURL + "/competitions/" + url.PathEscape(c.ID),
		Registrants: *c.Participations, Submitters: c.LeaderboardPeople, SourceStatus: "closed",
	}
	e.StartsAt, _ = utc(deref(c.StartTime))
	e.EndsAt, _ = utc(deref(c.EndTime))
	// Só os prémios em dinheiro, com o mesmo parser do ingest ("$10 000 USD", "€2 000 EUR").
	if c.RewardType == "prize" {
		if amount, cur, ok := extract.Money(c.Reward); ok && cur != "" {
			e.PrizeTotal, e.PrizeCurrency = model.Ptr(amount), cur
		}
	}
	return e
}

// Fetch implementa Source: lê a lista até uma página incompleta (ou até ao
// total_count) e pede o detalhe das terminadas que passam os filtros. Um
// detalhe que falhe é uma falha parcial; um 404 é uma competição apagada.
func (z *Zindi) Fetch(ctx context.Context, c *httpx.Client) ([]model.PastEvent, map[string]int, error) {
	skipped := map[string]int{}
	now := z.Now()
	var picked []zdComp
	for page := 0; ; page++ {
		if page >= z.MaxPages {
			slog.Warn("zindi: limite de páginas atingido", "max_pages", z.MaxPages)
			break
		}
		var lp zdList
		u := fmt.Sprintf("%s/v1/competitions?page=%d&per_page=%d", z.APIURL, page, z.PerPage)
		if err := c.GetJSON(ctx, u, &lp); err != nil {
			return nil, skipped, fmt.Errorf("zindi: página %d: %w", page, err)
		}
		for _, it := range lp.Data {
			if it.ID == "" {
				return nil, skipped, fmt.Errorf("zindi: página %d: competição sem id", page)
			}
			if why := it.skip(now); why != "" {
				skipped[why]++
				continue
			}
			picked = append(picked, it)
		}
		if len(lp.Data) < z.PerPage || (lp.Meta.TotalCount > 0 && (page+1)*z.PerPage >= lp.Meta.TotalCount) {
			break
		}
	}

	var out []model.PastEvent
	var errs []error
	for _, it := range picked {
		var resp struct {
			Data zdComp `json:"data"`
		}
		err := c.GetJSON(ctx, fmt.Sprintf("%s/v1/competitions/%s", z.APIURL, url.PathEscape(it.ID)), &resp)
		var se *httpx.StatusError
		switch {
		case ctx.Err() != nil:
			return nil, skipped, ctx.Err()
		case errors.As(err, &se) && se.Status == http.StatusNotFound:
			skipped["404"]++
			continue
		case err != nil:
			errs = append(errs, fmt.Errorf("zindi: detalhe de %s: %w", it.ID, err))
			continue
		}
		d := resp.Data
		if d.ID != it.ID {
			errs = append(errs, fmt.Errorf("zindi: detalhe de %s com id %q", it.ID, d.ID))
			continue
		}
		// Os filtros outra vez, com o detalhe (é dele que saem as contagens).
		why := d.skip(now)
		if why == "" && d.LeaderboardPeople == nil {
			why = "sem contagem de submissões"
		}
		if why != "" {
			skipped[why]++
			continue
		}
		out = append(out, z.event(d))
	}
	return out, skipped, partial(errs)
}

func deref(p *string) string {
	if p == nil {
		return ""
	}
	return *p
}
