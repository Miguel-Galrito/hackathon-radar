package store

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

func TestUpsertPastEvent(t *testing.T) {
	ctx := context.Background()
	db, err := Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()
	if _, err := Migrate(ctx, db); err != nil {
		t.Fatal(err)
	}

	base := model.PastEvent{
		Source: "s", SourceID: "1", Kind: model.KindHackathon, Name: "Hack", URL: "https://x.test/1",
		EndsAt: "2026-08-16T23:59:00Z", Registrants: 141, Submissions: model.Ptr(19),
	}
	t0 := time.Date(2026, 12, 13, 10, 0, 0, 0, time.UTC)
	steps := []struct {
		name    string
		mut     func(*model.PastEvent)
		want    Outcome
		wantErr bool
	}{
		{"novo", func(*model.PastEvent) {}, New, false},
		{"igual: 2.º run sem mudanças", func(*model.PastEvent) {}, Unchanged, false},
		{"contagem corrigida na fonte", func(e *model.PastEvent) { e.Submissions = model.Ptr(20) }, Changed, false},
		{"sem inscritos é recusado", func(e *model.PastEvent) { e.Registrants = 0 }, 0, true},
		{"sem nenhuma contagem de submissões", func(e *model.PastEvent) { e.Submissions = nil }, 0, true},
		{"prémio sem moeda", func(e *model.PastEvent) { e.PrizeTotal = model.Ptr[int64](100) }, 0, true},
		{"data fora de UTC", func(e *model.PastEvent) { e.EndsAt = "2026-08-16T23:59:00-07:00" }, 0, true},
	}
	for i, st := range steps {
		t.Run(st.name, func(t *testing.T) {
			e := base
			st.mut(&e)
			got, err := UpsertPastEvent(ctx, db, e, t0.Add(time.Duration(i)*time.Hour))
			if (err != nil) != st.wantErr {
				t.Fatalf("erro = %v, wantErr %v", err, st.wantErr)
			}
			if !st.wantErr && got != st.want {
				t.Errorf("outcome = %v, want %v", got, st.want)
			}
		})
	}

	var n, subs int
	var first, last, changed string
	if err := db.QueryRowContext(ctx, `SELECT count(*), max(submissions), max(first_seen_at),
		max(last_seen_at), max(changed_at) FROM past_events`).Scan(&n, &subs, &first, &last, &changed); err != nil {
		t.Fatal(err)
	}
	if n != 1 || subs != 20 {
		t.Errorf("linhas = %d, submissions = %d; want 1 e 20", n, subs)
	}
	if first != "2026-12-13T10:00:00Z" || changed != "2026-12-13T12:00:00Z" || last != changed {
		t.Errorf("first/changed/last = %s / %s / %s", first, changed, last)
	}
}
