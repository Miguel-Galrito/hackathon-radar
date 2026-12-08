package store

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

func TestCanonical(t *testing.T) {
	a, err := Canonical([]byte(`{"b": 1, "a": {"y": 2.50, "x": "<&>"}}`))
	if err != nil {
		t.Fatal(err)
	}
	b, err := Canonical([]byte("{\"a\":{\"x\":\"<&>\",\"y\":2.50},\"b\":1}\n"))
	if err != nil {
		t.Fatal(err)
	}
	if string(a) != string(b) || string(a) != `{"a":{"x":"<&>","y":2.50},"b":1}` {
		t.Errorf("canónicos diferentes: %s vs %s", a, b)
	}
	if _, err := Canonical([]byte(`{} {}`)); err == nil {
		t.Error("esperava erro com dois valores")
	}
}

func TestUpsertOutcomes(t *testing.T) {
	ctx := context.Background()
	db, err := Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()
	if _, err := Migrate(ctx, db); err != nil {
		t.Fatal(err)
	}

	h := model.Hackathon{Source: "s", SourceID: "1", Kind: model.KindHackathon, Name: "Hack", URL: "https://x.test/1"}
	snap := func(body string) Snapshot {
		c, err := Canonical([]byte(body))
		if err != nil {
			t.Fatal(err)
		}
		return Snapshot{URL: h.URL, Body: c, Hash: Hash(c), RunID: "r1"}
	}
	t0 := time.Date(2026, 12, 8, 10, 0, 0, 0, time.UTC)

	steps := []struct {
		name string
		mut  func(*model.Hackathon)
		body string
		want Outcome
	}{
		{"novo", func(*model.Hackathon) {}, `{"id":1,"n":"Hack"}`, New},
		{"igual", func(*model.Hackathon) {}, `{"n":"Hack","id":1}`, Unchanged},
		{"bruto mudou", func(*model.Hackathon) {}, `{"id":1,"n":"Hack v2"}`, Changed},
		{"só a normalização mudou", func(h *model.Hackathon) { h.Location = "Lisboa" }, `{"id":1,"n":"Hack v2"}`, Changed},
		{"só os inscritos mudaram", func(h *model.Hackathon) { h.Participants = model.Ptr(10) }, `{"id":1,"n":"Hack v2"}`, Unchanged},
	}
	for i, st := range steps {
		st.mut(&h)
		got, err := Upsert(ctx, db, h, snap(st.body), t0.Add(time.Duration(i)*time.Hour))
		if err != nil {
			t.Fatalf("%s: %v", st.name, err)
		}
		if got != st.want {
			t.Errorf("%s: outcome = %d, want %d", st.name, got, st.want)
		}
	}

	var snaps, rows int
	var first, last, changed string
	var participants int
	if err := db.QueryRowContext(ctx, `SELECT count(*) FROM raw_snapshots`).Scan(&snaps); err != nil {
		t.Fatal(err)
	}
	if err := db.QueryRowContext(ctx,
		`SELECT count(*), first_seen_at, last_seen_at, changed_at, participants FROM hackathons`).
		Scan(&rows, &first, &last, &changed, &participants); err != nil {
		t.Fatal(err)
	}
	if snaps != 2 || rows != 1 {
		t.Errorf("snapshots = %d (want 2), linhas = %d (want 1)", snaps, rows)
	}
	if first != "2026-12-08T10:00:00Z" || last != "2026-12-08T14:00:00Z" || changed != "2026-12-08T13:00:00Z" {
		t.Errorf("first=%s last=%s changed=%s", first, last, changed)
	}
	if participants != 10 {
		t.Errorf("participants = %d", participants)
	}
}
