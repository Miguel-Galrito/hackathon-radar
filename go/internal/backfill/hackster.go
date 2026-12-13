package backfill

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Hackster lê a página de cada concurso pelo id: /contests/{id} redireciona
// (302) para /contests/{slug}. A lista /contests só mostra os ativos e 3
// julgados, e não há sitemap (404, 13/12/2026), por isso percorrem-se os ids
// (IDs). Cada id custa 2 pedidos (o redirect conta como pedido e espera pela vez
// do host, D67). A 1 pedido/s, o Hackster respondeu 429 em rajadas de 8 a 30 ids
// a cada 70–100 (13/12/2026): os ids que falham repetem-se depois, mais devagar
// (radar backfill --interval).
//
// Da página só se lê: o título (h1), os separadores "Submissions N" e
// "Participants N" e o JSON ContestBriefPage (estado, tipo e datas). O resto
// tem nomes de vencedores e não se lê. O prémio fica vazio: nos concursos
// julgados a página só diz o valor de alguns prémios, quase todos hardware.
//
// Termos (docs/TERMOS.md): ler = cinzento, a favor; o robots permite /contests.
type Hackster struct {
	BaseURL string // por omissão https://www.hackster.io
	IDs     []int  // ids de concurso a pedir, por ordem
	Now     func() time.Time
}

// NewHackster devolve a fonte com o URL real.
func NewHackster(ids []int) *Hackster {
	return &Hackster{BaseURL: "https://www.hackster.io", IDs: ids, Now: time.Now}
}

// Name implementa Source.
func (h *Hackster) Name() string { return "hackster" }

type hsBrief struct {
	Challenge struct {
		ID          int    `json:"id"`
		ContestType string `json:"contest_type"`
		Status      string `json:"status"`
		StartDate   string `json:"start_date"`
		EndDate     string `json:"end_date"`
	} `json:"challenge"`
}

var (
	reHSTitle = regexp.MustCompile(`(?s)<h1 class="hckui__typography__h1Responsive">(.*?)</h1>`)
	reHSHead  = regexp.MustCompile(`(?s)<title>(.*?)</title>`)
	reHSTab   = regexp.MustCompile(`(?s)href="/contests/[^"]+/(submissions|participants)#challengeNav"[^>]*>(.*?)</a>`)
	reHSCount = regexp.MustCompile(`(?i)^(submissions|participants)\s+([\d,]+)$`)
)

// parseHackster lê uma página de concurso. Devolve o motivo se fica de fora.
func (h *Hackster) parseHackster(doc []byte, finalURL string, now time.Time) (model.PastEvent, string, error) {
	text, ok := extract.ScriptText(doc, "data-hypernova-key", "ContestBriefPage")
	if !ok {
		return model.PastEvent{}, "", errors.New("sem o JSON ContestBriefPage")
	}
	text = strings.TrimSuffix(strings.TrimPrefix(strings.TrimSpace(text), "<!--"), "-->")
	var b hsBrief
	if err := json.Unmarshal([]byte(text), &b); err != nil {
		return model.PastEvent{}, "", fmt.Errorf("ContestBriefPage: %w", err)
	}
	ch := b.Challenge
	if ch.ID == 0 {
		return model.PastEvent{}, "", errors.New("ContestBriefPage sem id")
	}
	if strings.EqualFold(ch.Status, "DRAFT") {
		return model.PastEvent{}, "rascunho", nil
	}
	end, okEnd := utc(ch.EndDate)
	if !okEnd {
		return model.PastEvent{}, "sem data de fim", nil
	}
	if t, _ := time.Parse(time.RFC3339, end); !t.Before(now) {
		return model.PastEvent{}, "ainda não acabou", nil
	}

	counts := map[string]int{}
	for _, m := range reHSTab.FindAllSubmatch(doc, -1) {
		if c := reHSCount.FindStringSubmatch(extract.Text(string(m[2]))); c != nil {
			n, err := strconv.Atoi(strings.ReplaceAll(c[2], ",", ""))
			if err == nil {
				counts[strings.ToLower(c[1])] = n
			}
		}
	}
	reg, okReg := counts["participants"]
	sub, okSub := counts["submissions"]
	switch {
	case !okReg || reg <= 0:
		return model.PastEvent{}, "sem inscritos", nil
	case !okSub:
		return model.PastEvent{}, "sem contagem de submissões", nil
	}

	name := ""
	if m := reHSTitle.FindSubmatch(doc); m != nil {
		name = extract.Text(string(m[1]))
	} else if m := reHSHead.FindSubmatch(doc); m != nil {
		name = strings.TrimSuffix(extract.Text(string(m[1])), " - Hackster.io")
	}
	e := model.PastEvent{
		Source: h.Name(), SourceID: strconv.Itoa(ch.ID), Kind: model.KindHackathon,
		Category: ch.ContestType, Name: name, URL: finalURL,
		EndsAt: end, Registrants: reg, Submissions: model.Ptr(sub), SourceStatus: ch.Status,
	}
	e.StartsAt, _ = utc(ch.StartDate)
	return e, "", nil
}

// Fetch implementa Source. Um 404 é um id que não existe (ou foi apagado). Os
// outros erros contam como falhas parciais e não param o resto.
func (h *Hackster) Fetch(ctx context.Context, c *httpx.Client) ([]model.PastEvent, map[string]int, error) {
	skipped := map[string]int{}
	var out []model.PastEvent
	var errs []error
	now := h.Now()
	for _, id := range h.IDs {
		resp, err := c.Get(ctx, fmt.Sprintf("%s/contests/%d", h.BaseURL, id), http.Header{"Accept": {"text/html"}})
		var se *httpx.StatusError
		switch {
		case ctx.Err() != nil:
			return nil, skipped, ctx.Err()
		case errors.As(err, &se) && se.Status == http.StatusNotFound:
			skipped["404"]++
			continue
		case err != nil:
			errs = append(errs, fmt.Errorf("hackster: id %d: %w", id, err))
			continue
		}
		e, why, err := h.parseHackster(resp.Body, resp.URL, now)
		switch {
		case err != nil:
			errs = append(errs, fmt.Errorf("hackster: id %d: %w", id, err))
		case why != "":
			skipped[why]++
		default:
			out = append(out, e)
		}
	}
	return out, skipped, partial(errs)
}

// ParseIDs lê intervalos de ids, "1-560" ou "67-74,144-170", sem repetidos.
func ParseIDs(spec string) ([]int, error) {
	var out []int
	seen := map[int]bool{}
	for _, part := range strings.Split(spec, ",") {
		var from, to int
		if _, err := fmt.Sscanf(strings.TrimSpace(part), "%d-%d", &from, &to); err != nil || from < 1 || to < from {
			return nil, fmt.Errorf("intervalo de ids inválido %q (esperado de-até, ex.: 1-560 ou 67-74,144-170)", part)
		}
		for id := from; id <= to; id++ {
			if !seen[id] {
				seen[id] = true
				out = append(out, id)
			}
		}
	}
	return out, nil
}
