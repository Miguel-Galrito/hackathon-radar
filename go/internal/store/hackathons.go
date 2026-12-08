package store

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Outcome diz o que o Upsert fez a um item.
type Outcome int

const (
	Unchanged Outcome = iota // nada mudou: só se atualiza o last_seen_at
	New                      // item novo
	Changed                  // o bruto ou a normalização mudaram
)

// Execer é o que o Upsert precisa: um *sql.DB ou um *sql.Tx.
type Execer interface {
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
	QueryRowContext(ctx context.Context, query string, args ...any) *sql.Row
}

// Canonical devolve o JSON com as chaves ordenadas e sem espaços, para o
// mesmo conteúdo dar sempre o mesmo hash, venha pela ordem que vier.
func Canonical(body []byte) ([]byte, error) {
	dec := json.NewDecoder(bytes.NewReader(body))
	dec.UseNumber()
	var v any
	if err := dec.Decode(&v); err != nil {
		return nil, fmt.Errorf("JSON bruto inválido: %w", err)
	}
	if dec.More() {
		return nil, errors.New("JSON bruto com mais de um valor")
	}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(v); err != nil {
		return nil, err
	}
	return bytes.TrimRight(buf.Bytes(), "\n"), nil
}

// Hash é o sha256, em hexadecimal.
func Hash(b []byte) string {
	s := sha256.Sum256(b)
	return hex.EncodeToString(s[:])
}

// Snapshot é o registo bruto que acompanha um hackathon no Upsert.
type Snapshot struct {
	URL   string
	Body  []byte // JSON canónico (ver Canonical)
	Hash  string // Hash(Body)
	RunID string
}

const insertSQL = `INSERT INTO hackathons (source, source_id,
	kind, name, url, organizers, format, location, country_code,
	starts_at, ends_at, registration_deadline, submission_deadline,
	prize_total, prize_currency, prize_cash_count, participants, team_min, team_max,
	eligibility, themes, source_status,
	content_hash, norm_hash, first_seen_at, last_seen_at, changed_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`

const updateSQL = `UPDATE hackathons SET
	kind = ?, name = ?, url = ?, organizers = ?, format = ?, location = ?, country_code = ?,
	starts_at = ?, ends_at = ?, registration_deadline = ?, submission_deadline = ?,
	prize_total = ?, prize_currency = ?, prize_cash_count = ?, participants = ?, team_min = ?, team_max = ?,
	eligibility = ?, themes = ?, source_status = ?,
	content_hash = ?, norm_hash = ?, last_seen_at = ?, changed_at = ?
WHERE source = ? AND source_id = ?`

// Upsert grava h e o seu snapshot. É idempotente: com o mesmo bruto e a
// mesma normalização, só toca no last_seen_at. Se só a normalização mudar
// (código novo), atualiza a linha sem criar snapshot novo.
func Upsert(ctx context.Context, db Execer, h model.Hackathon, snap Snapshot, now time.Time) (Outcome, error) {
	ts := model.Timestamp(now)
	normHash, err := normalizedHash(h)
	if err != nil {
		return 0, err
	}
	var oldContent, oldNorm string
	err = db.QueryRowContext(ctx,
		`SELECT content_hash, norm_hash FROM hackathons WHERE source = ? AND source_id = ?`,
		h.Source, h.SourceID).Scan(&oldContent, &oldNorm)
	switch {
	case errors.Is(err, sql.ErrNoRows):
		if err := insertSnapshot(ctx, db, h, snap, ts); err != nil {
			return 0, err
		}
		args := append([]any{h.Source, h.SourceID}, values(h)...)
		args = append(args, snap.Hash, normHash, ts, ts, ts)
		if _, err := db.ExecContext(ctx, insertSQL, args...); err != nil {
			return 0, fmt.Errorf("inserir %s/%s: %w", h.Source, h.SourceID, err)
		}
		return New, nil
	case err != nil:
		return 0, err
	case oldContent == snap.Hash && oldNorm == normHash:
		// Os inscritos estão fora dos dois hashes: atualizam-se sempre, sem
		// contar como mudança (ver DECISOES D19).
		_, err := db.ExecContext(ctx,
			`UPDATE hackathons SET last_seen_at = ?, participants = ? WHERE source = ? AND source_id = ?`,
			ts, nullInt(h.Participants), h.Source, h.SourceID)
		return Unchanged, err
	default:
		if err := insertSnapshot(ctx, db, h, snap, ts); err != nil {
			return 0, err
		}
		args := append(values(h), snap.Hash, normHash, ts, ts, h.Source, h.SourceID)
		if _, err := db.ExecContext(ctx, updateSQL, args...); err != nil {
			return 0, fmt.Errorf("atualizar %s/%s: %w", h.Source, h.SourceID, err)
		}
		return Changed, nil
	}
}

func insertSnapshot(ctx context.Context, db Execer, h model.Hackathon, snap Snapshot, ts string) error {
	_, err := db.ExecContext(ctx, `INSERT INTO raw_snapshots
		(source, source_id, content_hash, url, body, fetched_at, run_id)
		VALUES (?, ?, ?, ?, ?, ?, ?)
		ON CONFLICT (source, source_id, content_hash) DO NOTHING`,
		h.Source, h.SourceID, snap.Hash, snap.URL, string(snap.Body), ts, snap.RunID)
	if err != nil {
		return fmt.Errorf("snapshot %s/%s: %w", h.Source, h.SourceID, err)
	}
	return nil
}

// values são as 20 colunas normalizadas, pela ordem do insertSQL/updateSQL.
func values(h model.Hackathon) []any {
	return []any{
		string(h.Kind), h.Name, h.URL, jsonArray(h.Organizers), nullStr(string(h.Format)),
		nullStr(h.Location), nullStr(h.CountryCode),
		nullStr(h.StartsAt), nullStr(h.EndsAt), nullStr(h.RegistrationDeadline), nullStr(h.SubmissionDeadline),
		nullInt64(h.PrizeTotal), nullStr(h.PrizeCurrency), nullInt(h.PrizeCashCount), nullInt(h.Participants),
		nullInt(h.TeamMin), nullInt(h.TeamMax),
		nullStr(h.Eligibility), jsonArray(h.Themes), nullStr(h.SourceStatus),
	}
}

// normalizedHash é o hash dos campos normalizados, sem os inscritos (que
// sobem ao longo do dia e não são uma mudança do evento).
func normalizedHash(h model.Hackathon) (string, error) {
	h.Participants = nil
	b, err := json.Marshal(h)
	if err != nil {
		return "", err
	}
	return Hash(b), nil
}

func jsonArray(ss []string) string {
	if len(ss) == 0 {
		return "[]"
	}
	b, _ := json.Marshal(ss) // []string nunca falha
	return string(b)
}

func nullStr(s string) any {
	if s == "" {
		return nil
	}
	return s
}

func nullInt(p *int) any {
	if p == nil {
		return nil
	}
	return *p
}

func nullInt64(p *int64) any {
	if p == nil {
		return nil
	}
	return *p
}
