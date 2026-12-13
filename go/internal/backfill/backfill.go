// Package backfill enche a tabela past_events com eventos já terminados que
// têm as duas contagens: inscritos e submissões (Fase 4, D67). É o histórico
// para treinar a previsão da concorrência real (py/radar/ml/concurrency.py).
//
// Não é um adaptador do ingest: não escreve em hackathons nem em runs (um run
// "ok" de uma fonte faria o ranking dar como fechados os itens que esse run
// não viu). Usa o mesmo cliente HTTP (robots, User-Agent, 1 pedido/s por host,
// retry só para 429/5xx). Fontes com termos "permitido" ou "cinzento, a favor"
// para ler (docs/TERMOS.md): o Topcoder e o Hackster; e o Zindi ("cinzento,
// contra"), só para o modelo, por decisão do Miguel a 13/12/2026 (D71).
package backfill

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"log/slog"
	"sort"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/store"
)

// Source é uma fonte de eventos terminados.
type Source interface {
	Name() string
	// Fetch devolve os eventos que passam nos filtros e, por motivo, quantos
	// ficaram de fora. Um *sources.PartialError quer dizer que parte falhou
	// mas os eventos devolvidos servem.
	Fetch(ctx context.Context, c *httpx.Client) ([]model.PastEvent, map[string]int, error)
}

// Result são os números de um backfill de uma fonte.
type Result struct {
	Source                   string
	Seen, New, Changed, Same int
	Skipped                  map[string]int
	Errors                   int
	Requests                 int
	P50, P95, Duration       time.Duration
}

// ErrNoItems: a fonte não devolveu nenhum evento (regra 5: não se escreve).
var ErrNoItems = errors.New("0 eventos: nada escrito (guarda da regra 5)")

// Run vai buscar os eventos de src e grava-os numa só transação.
func Run(ctx context.Context, db *sql.DB, src Source, c *httpx.Client, now func() time.Time) (Result, error) {
	start := now()
	res := Result{Source: src.Name()}
	events, skipped, err := src.Fetch(ctx, c)
	res.Skipped = skipped
	var partial *sources.PartialError
	switch {
	case errors.As(err, &partial):
		res.Errors = partial.Failed
		slog.Warn("backfill: partes falharam", "source", src.Name(), "falhas", partial.Failed, "err", partial.Err)
	case err != nil:
		return res, err
	}
	st := c.Stats()
	res.Requests, res.P50, res.P95 = st.Requests, st.Percentile(50), st.Percentile(95)
	if len(events) == 0 {
		return res, fmt.Errorf("%s: %w", src.Name(), ErrNoItems)
	}

	// Ordem estável, para o log e para os testes.
	sort.Slice(events, func(i, j int) bool { return events[i].SourceID < events[j].SourceID })
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return res, err
	}
	defer func() { _ = tx.Rollback() }()
	ts := now()
	for _, e := range events {
		out, err := store.UpsertPastEvent(ctx, tx, e, ts)
		if err != nil {
			return res, err
		}
		res.Seen++
		switch out {
		case store.New:
			res.New++
		case store.Changed:
			res.Changed++
		default:
			res.Same++
		}
	}
	if err := tx.Commit(); err != nil {
		return res, err
	}
	res.Duration = now().Sub(start)
	return res, nil
}

// partial embrulha as falhas parciais num *sources.PartialError (nil sem falhas).
func partial(errs []error) error {
	if len(errs) == 0 {
		return nil
	}
	return &sources.PartialError{Failed: len(errs), Err: errors.Join(errs...)}
}
