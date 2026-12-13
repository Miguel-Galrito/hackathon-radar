package store

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Rejected é uma linha da tabela rejected (migração 0006, T7, D63): um item
// que o filtro "é um hackathon?" de uma fonte deitou fora. Só factos, a regra
// e um excerto curto do texto que o filtro leu; nunca a descrição inteira.
type Rejected struct {
	Source   string
	SourceID string
	Name     string
	URL      string
	Format   model.Format
	StartsAt string
	EndsAt   string
	Rule     string // sources.RuleNoHackTerm…
	Excerpt  string // até sources.ExcerptMax caracteres
}

// UpsertRejected grava r por (source, source_id). É idempotente como o
// Upsert: com os mesmos factos, a mesma regra e o mesmo excerto, só atualiza
// o last_seen_at e o run_id.
func UpsertRejected(ctx context.Context, db Execer, r Rejected, runID string, now time.Time) (Outcome, error) {
	ts := model.Timestamp(now)
	var old Rejected
	var format, starts, ends sql.NullString
	err := db.QueryRowContext(ctx,
		`SELECT name, url, format, starts_at, ends_at, rule, excerpt FROM rejected WHERE source = ? AND source_id = ?`,
		r.Source, r.SourceID).Scan(&old.Name, &old.URL, &format, &starts, &ends, &old.Rule, &old.Excerpt)
	switch {
	case errors.Is(err, sql.ErrNoRows):
		_, err := db.ExecContext(ctx, `INSERT INTO rejected (source, source_id, name, url, format,
			starts_at, ends_at, rule, excerpt, run_id, first_seen_at, last_seen_at, changed_at)
			VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
			r.Source, r.SourceID, r.Name, r.URL, nullStr(string(r.Format)), nullStr(r.StartsAt), nullStr(r.EndsAt),
			r.Rule, r.Excerpt, runID, ts, ts, ts)
		if err != nil {
			return 0, fmt.Errorf("rejeitado %s/%s: %w", r.Source, r.SourceID, err)
		}
		return New, nil
	case err != nil:
		return 0, err
	}
	old.Source, old.SourceID = r.Source, r.SourceID
	old.Format, old.StartsAt, old.EndsAt = model.Format(format.String), starts.String, ends.String
	if old == r {
		_, err := db.ExecContext(ctx, `UPDATE rejected SET last_seen_at = ?, run_id = ? WHERE source = ? AND source_id = ?`,
			ts, runID, r.Source, r.SourceID)
		return Unchanged, err
	}
	_, err = db.ExecContext(ctx, `UPDATE rejected SET name = ?, url = ?, format = ?, starts_at = ?, ends_at = ?,
		rule = ?, excerpt = ?, run_id = ?, last_seen_at = ?, changed_at = ? WHERE source = ? AND source_id = ?`,
		r.Name, r.URL, nullStr(string(r.Format)), nullStr(r.StartsAt), nullStr(r.EndsAt),
		r.Rule, r.Excerpt, runID, ts, ts, r.Source, r.SourceID)
	if err != nil {
		return 0, fmt.Errorf("rejeitado %s/%s: %w", r.Source, r.SourceID, err)
	}
	return Changed, nil
}
