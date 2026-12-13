package store

import (
	"context"
	"fmt"
	"path/filepath"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

func TestUpsertRejected(t *testing.T) {
	ctx := context.Background()
	db, err := Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()
	if _, err := Migrate(ctx, db); err != nil {
		t.Fatal(err)
	}

	r := Rejected{Source: "luma", SourceID: "evt-1", Name: "Torneio", URL: "https://luma.com/x",
		Format: model.FormatInPerson, StartsAt: "2026-12-12T15:00:00Z", Rule: "no_hack_term", Excerpt: "Um torneio."}
	t0 := time.Date(2026, 12, 13, 10, 0, 0, 0, time.UTC)
	steps := []struct {
		name string
		mut  func(*Rejected)
		want Outcome
	}{
		{"novo", func(*Rejected) {}, New},
		{"igual: só last_seen_at e run_id", func(*Rejected) {}, Unchanged},
		{"o excerto mudou", func(r *Rejected) { r.Excerpt = "Um torneio de sudoku." }, Changed},
		{"o fim passou a existir", func(r *Rejected) { r.EndsAt = "2026-12-12T17:00:00Z" }, Changed},
		{"a regra mudou", func(r *Rejected) { r.Rule = "not_hackathon_type" }, Changed},
		{"o formato deixou de se saber", func(r *Rejected) { r.Format = model.FormatUnknown }, Changed},
		{"igual outra vez", func(*Rejected) {}, Unchanged},
	}
	for i, st := range steps {
		st.mut(&r)
		got, err := UpsertRejected(ctx, db, r, fmt.Sprintf("r%d", i), t0.Add(time.Duration(i)*time.Hour))
		if err != nil {
			t.Fatalf("%s: %v", st.name, err)
		}
		if got != st.want {
			t.Errorf("%s: outcome = %d, want %d", st.name, got, st.want)
		}
	}

	var n int
	var first, last, changed, runID, rule string
	var format, ends *string
	if err := db.QueryRowContext(ctx, `SELECT count(*), first_seen_at, last_seen_at, changed_at, run_id, rule,
		format, ends_at FROM rejected`).Scan(&n, &first, &last, &changed, &runID, &rule, &format, &ends); err != nil {
		t.Fatal(err)
	}
	if n != 1 || first != "2026-12-13T10:00:00Z" || last != "2026-12-13T16:00:00Z" ||
		changed != "2026-12-13T15:00:00Z" || runID != "r6" || rule != "not_hackathon_type" {
		t.Errorf("n=%d first=%s last=%s changed=%s run=%s rule=%s", n, first, last, changed, runID, rule)
	}
	if format != nil || ends == nil || *ends != "2026-12-12T17:00:00Z" {
		t.Errorf("format = %v (want NULL), ends_at = %v", format, ends)
	}
	var hackathons int
	if err := db.QueryRowContext(ctx, `SELECT count(*) FROM hackathons`).Scan(&hackathons); err != nil {
		t.Fatal(err)
	}
	if hackathons != 0 {
		t.Errorf("um rejeitado foi parar a hackathons (%d linhas)", hackathons)
	}
}
