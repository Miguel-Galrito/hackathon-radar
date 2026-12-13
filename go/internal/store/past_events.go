package store

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// UpsertPastEvent grava um evento terminado em past_events (D67). É idempotente:
// com o mesmo conteúdo, só toca no last_seen_at e devolve Unchanged.
func UpsertPastEvent(ctx context.Context, db Execer, e model.PastEvent, now time.Time) (Outcome, error) {
	if err := e.Validate(); err != nil {
		return 0, fmt.Errorf("%s/%s: %w", e.Source, e.SourceID, err)
	}
	b, err := json.Marshal(e)
	if err != nil {
		return 0, err
	}
	canon, err := Canonical(b)
	if err != nil {
		return 0, err
	}
	hash := Hash(canon)
	ts := model.Timestamp(now)

	var old string
	err = db.QueryRowContext(ctx,
		`SELECT content_hash FROM past_events WHERE source = ? AND source_id = ?`,
		e.Source, e.SourceID).Scan(&old)
	switch {
	case errors.Is(err, sql.ErrNoRows):
		_, err = db.ExecContext(ctx, `INSERT INTO past_events (source, source_id,
			kind, category, name, url, starts_at, ends_at, registrants, submitters, submissions,
			prize_total, prize_currency, prize_count, source_status,
			content_hash, first_seen_at, last_seen_at, changed_at)
			VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
			append([]any{e.Source, e.SourceID}, append(pastValues(e), hash, ts, ts, ts)...)...)
		if err != nil {
			return 0, fmt.Errorf("inserir %s/%s: %w", e.Source, e.SourceID, err)
		}
		return New, nil
	case err != nil:
		return 0, err
	case old == hash:
		_, err = db.ExecContext(ctx,
			`UPDATE past_events SET last_seen_at = ? WHERE source = ? AND source_id = ?`,
			ts, e.Source, e.SourceID)
		return Unchanged, err
	default:
		_, err = db.ExecContext(ctx, `UPDATE past_events SET
			kind = ?, category = ?, name = ?, url = ?, starts_at = ?, ends_at = ?,
			registrants = ?, submitters = ?, submissions = ?,
			prize_total = ?, prize_currency = ?, prize_count = ?, source_status = ?,
			content_hash = ?, last_seen_at = ?, changed_at = ?
			WHERE source = ? AND source_id = ?`,
			append(pastValues(e), hash, ts, ts, e.Source, e.SourceID)...)
		if err != nil {
			return 0, fmt.Errorf("atualizar %s/%s: %w", e.Source, e.SourceID, err)
		}
		return Changed, nil
	}
}

// pastValues são as 13 colunas de dados, de kind a source_status.
func pastValues(e model.PastEvent) []any {
	return []any{
		string(e.Kind), nullStr(e.Category), e.Name, e.URL, nullStr(e.StartsAt), nullStr(e.EndsAt),
		e.Registrants, nullInt(e.Submitters), nullInt(e.Submissions),
		nullInt64(e.PrizeTotal), nullStr(e.PrizeCurrency), nullInt(e.PrizeCount), nullStr(e.SourceStatus),
	}
}
