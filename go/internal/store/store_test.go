package store

import (
	"context"
	"path/filepath"
	"testing"
	"testing/fstest"
)

func TestMigrateIsIdempotent(t *testing.T) {
	ctx := context.Background()
	db, err := Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()

	first, err := Migrate(ctx, db)
	if err != nil {
		t.Fatalf("1.º migrate: %v", err)
	}
	if first == 0 {
		t.Fatal("1.º migrate não aplicou nenhuma migração")
	}
	second, err := Migrate(ctx, db)
	if err != nil {
		t.Fatalf("2.º migrate: %v", err)
	}
	if second != 0 {
		t.Fatalf("2.º migrate aplicou %d migrações; esperado 0", second)
	}

	for _, table := range []string{"runs", "raw_snapshots", "hackathons", "predictions", "decisions", "extractions", "rejected"} {
		var n int
		if err := db.QueryRowContext(ctx,
			`SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?`, table).Scan(&n); err != nil {
			t.Fatal(err)
		}
		if n != 1 {
			t.Fatalf("a tabela %s não existe depois do migrate", table)
		}
	}
}

func TestLoad(t *testing.T) {
	tests := []struct {
		name    string
		files   fstest.MapFS
		want    []int
		wantErr bool
	}{
		{
			name: "ordena por versão e ignora não-sql",
			files: fstest.MapFS{
				"0002_b.sql": {Data: []byte("SELECT 2;")},
				"0001_a.sql": {Data: []byte("SELECT 1;")},
				"embed.go":   {Data: []byte("package x")},
			},
			want: []int{1, 2},
		},
		{
			name:    "nome inválido",
			files:   fstest.MapFS{"init.sql": {Data: []byte("SELECT 1;")}},
			wantErr: true,
		},
		{
			name: "versão repetida",
			files: fstest.MapFS{
				"0001_a.sql": {Data: []byte("SELECT 1;")},
				"0001_b.sql": {Data: []byte("SELECT 1;")},
			},
			wantErr: true,
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			ms, err := Load(tt.files)
			if (err != nil) != tt.wantErr {
				t.Fatalf("err = %v, wantErr %v", err, tt.wantErr)
			}
			if tt.wantErr {
				return
			}
			if len(ms) != len(tt.want) {
				t.Fatalf("got %d migrações, want %d", len(ms), len(tt.want))
			}
			for i, v := range tt.want {
				if ms[i].Version != v {
					t.Errorf("ms[%d].Version = %d, want %d", i, ms[i].Version, v)
				}
			}
		})
	}
}

func TestMigrateFSRollsBackBrokenMigration(t *testing.T) {
	ctx := context.Background()
	db, err := Open(ctx, filepath.Join(t.TempDir(), "radar.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = db.Close() }()

	fsys := fstest.MapFS{
		"0001_ok.sql":  {Data: []byte("CREATE TABLE a (x INTEGER);")},
		"0002_bad.sql": {Data: []byte("CREATE TABLE b (x INTEGER); THIS IS NOT SQL;")},
	}
	n, err := MigrateFS(ctx, db, fsys)
	if err == nil {
		t.Fatal("esperava erro na migração 0002")
	}
	if n != 1 {
		t.Fatalf("aplicou %d; esperado 1 (só a 0001)", n)
	}
	var v int
	if err := db.QueryRowContext(ctx, `SELECT max(version) FROM schema_migrations`).Scan(&v); err != nil {
		t.Fatal(err)
	}
	if v != 1 {
		t.Fatalf("versão registada = %d; esperado 1", v)
	}
}
