package ingest

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"path/filepath"
	"testing"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/runs"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/store"
)

// fake devolve n itens; os ids em bad falham a normalização. Com partial > 0,
// o List devolve também um *sources.PartialError com essas falhas.
type fake struct {
	n       int
	bad     map[string]bool
	listErr error
	version string // muda o corpo bruto
	empty   bool
	partial int
}

func (f *fake) Name() string     { return "fake" }
func (f *fake) AllowEmpty() bool { return f.empty }
func (f *fake) List(context.Context, *httpx.Client) ([]sources.Raw, error) {
	if f.listErr != nil {
		return nil, f.listErr
	}
	var out []sources.Raw
	for i := range f.n {
		id := fmt.Sprint(i)
		body, _ := json.Marshal(map[string]string{"id": id, "v": f.version})
		out = append(out, sources.Raw{SourceID: id, URL: "https://x.test/" + id, Body: body})
	}
	if f.partial > 0 {
		return out, &sources.PartialError{Failed: f.partial, Err: errors.New("detalhe falhou")}
	}
	return out, nil
}
func (f *fake) Normalize(r sources.Raw) (model.Hackathon, error) {
	if f.bad[r.SourceID] {
		return model.Hackathon{}, errors.New("campo em falta")
	}
	return model.Hackathon{SourceID: r.SourceID, Kind: model.KindHackathon, Name: "Hack " + r.SourceID, URL: r.URL}, nil
}

func TestRun(t *testing.T) {
	ctx := context.Background()
	db, err := store.Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()
	if _, err := store.Migrate(ctx, db); err != nil {
		t.Fatal(err)
	}
	cfg := Config{Logger: slog.New(slog.NewTextHandler(io.Discard, nil))}

	steps := []struct {
		name string
		src  *fake
		want runs.Result // só se comparam o estado e as contagens
	}{
		{"1.º run", &fake{n: 5}, runs.Result{Status: runs.StatusOK, ItemsSeen: 5, ItemsNew: 5}},
		{"2.º run igual: idempotente", &fake{n: 5}, runs.Result{Status: runs.StatusOK, ItemsSeen: 5, ItemsUnchanged: 5}},
		{"conteúdo mudou e 1 item novo", &fake{n: 6, version: "2"}, runs.Result{Status: runs.StatusOK, ItemsSeen: 6, ItemsNew: 1, ItemsChanged: 5}},
		{"1 item falha a normalização", &fake{n: 6, version: "2", bad: map[string]bool{"3": true}},
			runs.Result{Status: runs.StatusOK, ItemsSeen: 6, ItemsUnchanged: 5, Errors: 1}},
		{"0 itens: guarda", &fake{n: 0}, runs.Result{Status: runs.StatusGuardFailed}},
		{"mais do triplo: guarda", &fake{n: 100}, runs.Result{Status: runs.StatusGuardFailed, ItemsSeen: 100}},
		{"0 itens numa fonte que o permite", &fake{n: 0, empty: true}, runs.Result{Status: runs.StatusOK}},
		{"erro de rede", &fake{listErr: errors.New("timeout")}, runs.Result{Status: runs.StatusError}},
		{"tudo falha a normalização", &fake{n: 2, bad: map[string]bool{"0": true, "1": true}},
			runs.Result{Status: runs.StatusError, ItemsSeen: 2, Errors: 2}},
		// As falhas da listagem contam nos erros, mas não são falhas de
		// normalização: 1 item visto e 1 falha não é "tudo falhou".
		{"listagem parcial: grava o que veio", &fake{n: 1, version: "2", partial: 1},
			runs.Result{Status: runs.StatusOK, ItemsSeen: 1, ItemsUnchanged: 1, Errors: 1}},
		{"listagem parcial sem itens", &fake{n: 0, partial: 2}, runs.Result{Status: runs.StatusError}},
	}
	for i, st := range steps {
		client := httpx.New(httpx.Options{})
		got, err := Run(ctx, db, st.src, client, fmt.Sprintf("r%d", i), cfg)
		if err != nil {
			t.Fatalf("%s: %v", st.name, err)
		}
		if got.Status != st.want.Status || got.ItemsSeen != st.want.ItemsSeen || got.ItemsNew != st.want.ItemsNew ||
			got.ItemsChanged != st.want.ItemsChanged || got.ItemsUnchanged != st.want.ItemsUnchanged || got.Errors != st.want.Errors {
			t.Errorf("%s:\n got  %+v\n want %+v", st.name, got, st.want)
		}
	}

	var n int
	if err := db.QueryRowContext(ctx, `SELECT count(*) FROM runs WHERE finished_at IS NOT NULL`).Scan(&n); err != nil {
		t.Fatal(err)
	}
	if n != len(steps) {
		t.Errorf("runs fechados = %d, want %d", n, len(steps))
	}
}

func TestDedupe(t *testing.T) {
	in := []sources.Raw{{SourceID: "a"}, {SourceID: "b"}, {SourceID: "a"}}
	out, dups := dedupe(in)
	if len(out) != 2 || dups != 1 || out[0].SourceID != "a" || out[1].SourceID != "b" {
		t.Errorf("dedupe = %v, %d", out, dups)
	}
}
