// Package ingest corre uma fonte de ponta a ponta: List → guardas →
// Normalize → upsert idempotente, tudo numa transação, e regista o run. Os
// itens que o filtro da fonte deitou fora vão para a tabela rejected (D63).
package ingest

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"log/slog"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/runs"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/store"
)

// Config tem as guardas e as dependências substituíveis nos testes.
type Config struct {
	// O run falha (guard_failed) se vierem mais de GuardFactor × os itens do
	// último run ok E mais de GuardMinDelta itens a mais. O mínimo absoluto
	// evita falsos alarmes em fontes pequenas (de 2 para 7, por exemplo).
	GuardFactor   int // por omissão 3
	GuardMinDelta int // por omissão 20
	Now           func() time.Time
	Logger        *slog.Logger
}

func (c Config) withDefaults() Config {
	if c.GuardFactor == 0 {
		c.GuardFactor = 3
	}
	if c.GuardMinDelta == 0 {
		c.GuardMinDelta = 20
	}
	if c.Now == nil {
		c.Now = time.Now
	}
	if c.Logger == nil {
		c.Logger = slog.Default()
	}
	return c
}

// Run corre uma fonte e devolve o resultado gravado na tabela runs. Os
// problemas da fonte (rede, guardas, normalização) ficam no Result; só
// devolve erro se a própria base de dados falhar.
func Run(ctx context.Context, db *sql.DB, src sources.Source, client *httpx.Client, runID string, cfg Config) (runs.Result, error) {
	cfg = cfg.withDefaults()
	name := src.Name()
	log := cfg.Logger.With("source", name, "run_id", runID)
	start := cfg.Now()

	// Lido antes da transação: com SetMaxOpenConns(1), uma query fora da
	// transação ficaria à espera da ligação que a transação tem.
	prev, hasPrev, err := runs.LastItemsSeen(ctx, db, name)
	if err != nil {
		return runs.Result{}, err
	}
	id, err := runs.Start(ctx, db, runID, name, start)
	if err != nil {
		return runs.Result{}, err
	}
	res := runs.Result{Status: runs.StatusOK}
	finish := func() (runs.Result, error) {
		st := client.Stats()
		res.HTTPRequests, res.HTTPRetries = st.Requests, st.Retries
		res.LatencyP50, res.LatencyP95 = st.Percentile(50), st.Percentile(95)
		res.Duration = cfg.Now().Sub(start)
		// Grava o run mesmo que ctx tenha sido cancelado.
		return res, runs.Finish(context.WithoutCancel(ctx), db, id, res, cfg.Now())
	}

	raws, err := src.List(ctx, client)
	var partial *sources.PartialError
	switch {
	case errors.As(err, &partial) && len(raws) > 0:
		// Grava-se o que veio; as falhas contam nos erros do run.
		res.Errors, res.ErrorMessage = partial.Failed, partial.Error()
		log.Warn("listagem parcial", "falhas", partial.Failed, "err", partial.Err)
	case err != nil:
		res.Status, res.ErrorMessage = runs.StatusError, err.Error()
		return finish()
	}
	raws, dups := dedupe(raws)
	if dups > 0 {
		log.Warn("ids repetidos na listagem; fica o primeiro", "repetidos", dups)
	}
	res.ItemsSeen = len(raws)
	if msg := guard(src, len(raws), prev, hasPrev, cfg); msg != "" {
		res.Status, res.ErrorMessage = runs.StatusGuardFailed, msg
		return finish()
	}

	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return res, err
	}
	now := cfg.Now()
	normErrs := 0
	for _, raw := range raws {
		h, err := src.Normalize(raw)
		if err == nil {
			if h.Source == "" {
				h.Source = name
			}
			if h.SourceID == "" {
				h.SourceID = raw.SourceID
			}
			if h.Source != name {
				err = fmt.Errorf("source %q diferente da fonte %q", h.Source, name)
			} else {
				err = h.Validate()
			}
		}
		var canon []byte
		if err == nil {
			canon, err = store.Canonical(raw.Body)
		}
		if err != nil {
			res.Errors++
			normErrs++
			log.Warn("item ignorado", "source_id", raw.SourceID, "err", err)
			continue
		}
		out, err := store.Upsert(ctx, tx, h, store.Snapshot{
			URL: raw.URL, Body: canon, Hash: store.Hash(canon), RunID: runID,
		}, now)
		if err != nil {
			_ = tx.Rollback()
			res.Status, res.ErrorMessage = runs.StatusError, err.Error()
			if _, ferr := finish(); ferr != nil {
				log.Error("não consegui fechar o run", "err", ferr)
			}
			return res, err
		}
		switch out {
		case store.New:
			res.ItemsNew++
		case store.Changed:
			res.ItemsChanged++
		case store.Unchanged:
			res.ItemsUnchanged++
		}
	}
	if err := saveRejected(ctx, tx, src, rejectedOf(src, raws), runID, now, log); err != nil {
		_ = tx.Rollback()
		res.Status, res.ErrorMessage = runs.StatusError, err.Error()
		if _, ferr := finish(); ferr != nil {
			log.Error("não consegui fechar o run", "err", ferr)
		}
		return res, err
	}
	if err := tx.Commit(); err != nil {
		return res, err
	}
	if res.ItemsSeen > 0 && normErrs == res.ItemsSeen {
		res.Status, res.ErrorMessage = runs.StatusError, "todos os itens falharam a normalização"
	}
	return finish()
}

// rejectedOf devolve o que o filtro da fonte deitou fora no List (D63), sem
// ids repetidos nem ids que também vieram entre os aceites.
func rejectedOf(src sources.Source, accepted []sources.Raw) []sources.Rejection {
	r, ok := src.(sources.Rejecter)
	if !ok {
		return nil
	}
	skip := make(map[string]bool, len(accepted))
	for _, a := range accepted {
		skip[a.SourceID] = true
	}
	var out []sources.Rejection
	for _, x := range r.Rejected() {
		if x.Raw.SourceID == "" || skip[x.Raw.SourceID] {
			continue
		}
		skip[x.Raw.SourceID] = true
		out = append(out, x)
	}
	return out
}

// saveRejected grava os rejeitados na tabela rejected, na transação do run.
// O Normalize da fonte dá os factos (nome, link, datas, formato); um
// rejeitado que não normalize fica só no log. Os rejeitados não contam nos
// itens nem nos erros do run: só uma falha da base faz falhar o run.
func saveRejected(ctx context.Context, tx *sql.Tx, src sources.Source, rej []sources.Rejection,
	runID string, now time.Time, log *slog.Logger) error {
	if len(rej) == 0 {
		return nil
	}
	n := map[store.Outcome]int{}
	skipped := 0
	for _, x := range rej {
		h, err := src.Normalize(x.Raw)
		if err != nil {
			skipped++
			log.Warn("rejeitado ignorado", "source_id", x.Raw.SourceID, "err", err)
			continue
		}
		url := h.URL
		if url == "" {
			url = x.Raw.URL
		}
		out, err := store.UpsertRejected(ctx, tx, store.Rejected{
			Source: src.Name(), SourceID: x.Raw.SourceID, Name: h.Name, URL: url, Format: h.Format,
			StartsAt: h.StartsAt, EndsAt: h.EndsAt, Rule: x.Rule, Excerpt: x.Excerpt,
		}, runID, now)
		if err != nil {
			return err
		}
		n[out]++
	}
	log.Info("rejeitados pelo filtro", "vistos", len(rej), "novos", n[store.New],
		"mudados", n[store.Changed], "iguais", n[store.Unchanged], "ignorados", skipped)
	return nil
}

func guard(src sources.Source, n, prev int, hasPrev bool, cfg Config) string {
	if n == 0 {
		if e, ok := src.(sources.EmptyOK); ok && e.AllowEmpty() {
			return ""
		}
		return "a fonte devolveu 0 itens"
	}
	if hasPrev && prev > 0 && n > cfg.GuardFactor*prev && n-prev > cfg.GuardMinDelta {
		return fmt.Sprintf("%d itens, mais de %d× os %d do último run", n, cfg.GuardFactor, prev)
	}
	return ""
}

func dedupe(raws []sources.Raw) ([]sources.Raw, int) {
	seen := make(map[string]bool, len(raws))
	out := raws[:0:0]
	for _, r := range raws {
		if seen[r.SourceID] {
			continue
		}
		seen[r.SourceID] = true
		out = append(out, r)
	}
	return out, len(raws) - len(out)
}
