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
	"time"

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

// rejecter é um fake com filtro: além dos n itens aceites, diz que deitou fora
// os ids em rejects (D63).
type rejecter struct {
	fake
	rejects []string
	excerpt string
}

func (f *rejecter) Rejected() []sources.Rejection {
	var out []sources.Rejection
	for _, id := range f.rejects {
		out = append(out, sources.Rejection{
			Raw:  sources.Raw{SourceID: id, URL: "https://x.test/" + id, Body: []byte(`{"id":"` + id + `"}`)},
			Rule: sources.RuleNoHackTerm, Excerpt: f.excerpt,
		})
	}
	return out
}

func TestRunRejected(t *testing.T) {
	ctx := context.Background()
	db, err := store.Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()
	if _, err := store.Migrate(ctx, db); err != nil {
		t.Fatal(err)
	}
	// Um relógio que avança um minuto por leitura: o changed_at de um run é
	// sempre posterior ao início do run anterior.
	clock := time.Date(2026, 12, 13, 10, 0, 0, 0, time.UTC)
	cfg := Config{Logger: slog.New(slog.NewTextHandler(io.Discard, nil)),
		Now: func() time.Time { clock = clock.Add(time.Minute); return clock }}

	type count struct{ hackathons, rejected, changed int }
	steps := []struct {
		name string
		src  *rejecter
		want runs.Result
		rows count // linhas em hackathons e em rejected, e rejeitados com changed_at deste run
	}{
		{"1.º run: 3 aceites e 2 rejeitados", &rejecter{fake: fake{n: 3}, rejects: []string{"x1", "x2"}, excerpt: "a"},
			runs.Result{Status: runs.StatusOK, ItemsSeen: 3, ItemsNew: 3}, count{3, 2, 2}},
		{"2.º run igual: 0 mudanças nas duas tabelas", &rejecter{fake: fake{n: 3}, rejects: []string{"x1", "x2"}, excerpt: "a"},
			runs.Result{Status: runs.StatusOK, ItemsSeen: 3, ItemsUnchanged: 3}, count{3, 2, 0}},
		// Um id repetido conta uma vez; um id que também veio nos aceites não entra; um
		// rejeitado que não normaliza fica de fora sem contar nos erros do run; o excerto
		// mudou em x1.
		{"repetidos, aceites e falhas", &rejecter{fake: fake{n: 3, bad: map[string]bool{"xbad": true}},
			rejects: []string{"x1", "x1", "0", "xbad"}, excerpt: "b"},
			runs.Result{Status: runs.StatusOK, ItemsSeen: 3, ItemsUnchanged: 3}, count{3, 2, 1}},
		// Com a guarda a falhar, não se escreve nada, nem os rejeitados.
		{"guarda: nada escrito", &rejecter{fake: fake{n: 0}, rejects: []string{"x9"}},
			runs.Result{Status: runs.StatusGuardFailed}, count{3, 2, 0}},
	}
	for i, st := range steps {
		runID := fmt.Sprintf("r%d", i)
		got, err := Run(ctx, db, st.src, httpx.New(httpx.Options{}), runID, cfg)
		if err != nil {
			t.Fatalf("%s: %v", st.name, err)
		}
		if got.Status != st.want.Status || got.ItemsSeen != st.want.ItemsSeen || got.ItemsNew != st.want.ItemsNew ||
			got.ItemsChanged != st.want.ItemsChanged || got.ItemsUnchanged != st.want.ItemsUnchanged || got.Errors != st.want.Errors {
			t.Errorf("%s:\n got  %+v\n want %+v", st.name, got, st.want)
		}
		var c count
		if err := db.QueryRowContext(ctx, `SELECT (SELECT count(*) FROM hackathons), (SELECT count(*) FROM rejected),
			(SELECT count(*) FROM rejected r JOIN runs u ON u.run_id = ? AND u.source = r.source
			 WHERE r.changed_at >= u.started_at)`, runID).Scan(&c.hackathons, &c.rejected, &c.changed); err != nil {
			t.Fatal(err)
		}
		if c != st.rows {
			t.Errorf("%s: linhas %+v, want %+v", st.name, c, st.rows)
		}
	}
	var excerpt, rule, name string
	if err := db.QueryRowContext(ctx, `SELECT excerpt, rule, name FROM rejected WHERE source_id = 'x1'`).
		Scan(&excerpt, &rule, &name); err != nil {
		t.Fatal(err)
	}
	if excerpt != "b" || rule != sources.RuleNoHackTerm || name != "Hack x1" {
		t.Errorf("x1: excerpt=%q rule=%q name=%q", excerpt, rule, name)
	}
}
