package runs

import (
	"context"
	"database/sql"
	"errors"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Status é o estado final de um run (igual ao CHECK da tabela).
type Status string

const (
	StatusRunning     Status = "running"
	StatusOK          Status = "ok"
	StatusError       Status = "error"
	StatusGuardFailed Status = "guard_failed"
)

// Result é o que se grava no fim de um run.
type Result struct {
	Status         Status
	ItemsSeen      int
	ItemsNew       int
	ItemsChanged   int
	ItemsUnchanged int
	Errors         int
	HTTPRequests   int
	HTTPRetries    int
	LatencyP50     time.Duration // 0 = sem pedidos
	LatencyP95     time.Duration
	Duration       time.Duration
	ErrorMessage   string
}

// NewRunID dá um id legível e ordenável, partilhado pelas fontes da mesma execução.
func NewRunID(now time.Time) string { return now.UTC().Format("20060102T150405Z") }

// Start cria a linha do run com estado "running" e devolve o id.
func Start(ctx context.Context, db *sql.DB, runID, source string, now time.Time) (int64, error) {
	res, err := db.ExecContext(ctx,
		`INSERT INTO runs (run_id, source, started_at, status) VALUES (?, ?, ?, 'running')`,
		runID, source, model.Timestamp(now))
	if err != nil {
		return 0, err
	}
	return res.LastInsertId()
}

// Finish fecha o run com o resultado.
func Finish(ctx context.Context, db *sql.DB, id int64, r Result, now time.Time) error {
	var p50, p95 any
	if r.HTTPRequests > 0 {
		p50, p95 = r.LatencyP50.Milliseconds(), r.LatencyP95.Milliseconds()
	}
	var msg any
	if r.ErrorMessage != "" {
		msg = r.ErrorMessage
	}
	_, err := db.ExecContext(ctx, `UPDATE runs SET
		finished_at = ?, status = ?, items_seen = ?, items_new = ?, items_changed = ?,
		items_unchanged = ?, errors = ?, http_requests = ?, http_retries = ?,
		latency_p50_ms = ?, latency_p95_ms = ?, duration_ms = ?, error_message = ?
		WHERE id = ?`,
		model.Timestamp(now), string(r.Status), r.ItemsSeen, r.ItemsNew, r.ItemsChanged,
		r.ItemsUnchanged, r.Errors, r.HTTPRequests, r.HTTPRetries,
		p50, p95, r.Duration.Milliseconds(), msg, id)
	return err
}

// LastItemsSeen devolve os itens vistos no último run "ok" da fonte (para a
// guarda do triplo). ok é falso se a fonte nunca correu bem.
func LastItemsSeen(ctx context.Context, db *sql.DB, source string) (n int, ok bool, err error) {
	err = db.QueryRowContext(ctx,
		`SELECT items_seen FROM runs WHERE source = ? AND status = 'ok'
		 ORDER BY started_at DESC, id DESC LIMIT 1`, source).Scan(&n)
	if errors.Is(err, sql.ErrNoRows) {
		return 0, false, nil
	}
	if err != nil {
		return 0, false, err
	}
	return n, true, nil
}
