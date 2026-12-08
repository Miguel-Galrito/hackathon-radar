// Package store abre a base SQLite e aplica as migrações embutidas.
//
// Usa modernc.org/sqlite (SQLite em Go puro, sem cgo), porque no ambiente de
// desenvolvimento não há gcc.
package store

import (
	"context"
	"database/sql"
	"fmt"
	"io/fs"
	"sort"
	"strings"
	"time"

	_ "modernc.org/sqlite" // regista o driver "sqlite"

	"github.com/Miguel-Galrito/hackathon-radar/migrations"
)

// Open abre (ou cria) a base em path, com chaves estrangeiras e busy_timeout.
//
// Não se usa WAL: a pasta do projeto vive num disco do Windows montado no WSL,
// onde a memória partilhada do WAL não é fiável.
func Open(ctx context.Context, path string) (*sql.DB, error) {
	dsn := "file:" + path + "?_pragma=foreign_keys(1)&_pragma=busy_timeout(5000)"
	db, err := sql.Open("sqlite", dsn)
	if err != nil {
		return nil, fmt.Errorf("abrir %s: %w", path, err)
	}
	db.SetMaxOpenConns(1) // um só escritor; evita SQLITE_BUSY entre goroutines
	if err := db.PingContext(ctx); err != nil {
		_ = db.Close()
		return nil, fmt.Errorf("ligar a %s: %w", path, err)
	}
	return db, nil
}

// Migration é um ficheiro NNNN_nome.sql.
type Migration struct {
	Version int
	Name    string
	SQL     string
}

// Load lê as migrações de fsys, ordenadas pela versão.
func Load(fsys fs.FS) ([]Migration, error) {
	entries, err := fs.ReadDir(fsys, ".")
	if err != nil {
		return nil, err
	}
	var ms []Migration
	seen := map[int]string{}
	for _, e := range entries {
		name := e.Name()
		if e.IsDir() || !strings.HasSuffix(name, ".sql") {
			continue
		}
		var v int
		if _, err := fmt.Sscanf(name, "%04d_", &v); err != nil || v <= 0 {
			return nil, fmt.Errorf("nome de migração inválido %q (esperado NNNN_nome.sql)", name)
		}
		if prev, dup := seen[v]; dup {
			return nil, fmt.Errorf("versão %d repetida: %s e %s", v, prev, name)
		}
		seen[v] = name
		b, err := fs.ReadFile(fsys, name)
		if err != nil {
			return nil, err
		}
		ms = append(ms, Migration{Version: v, Name: name, SQL: string(b)})
	}
	sort.Slice(ms, func(i, j int) bool { return ms[i].Version < ms[j].Version })
	return ms, nil
}

// Migrate aplica as migrações embutidas que ainda não foram aplicadas.
// Devolve quantas aplicou. É idempotente: uma segunda chamada devolve 0.
func Migrate(ctx context.Context, db *sql.DB) (int, error) {
	return MigrateFS(ctx, db, migrations.FS)
}

// MigrateFS é o Migrate com um conjunto de migrações à escolha (útil nos testes).
func MigrateFS(ctx context.Context, db *sql.DB, fsys fs.FS) (int, error) {
	ms, err := Load(fsys)
	if err != nil {
		return 0, err
	}
	if _, err := db.ExecContext(ctx, `CREATE TABLE IF NOT EXISTS schema_migrations (
		version    INTEGER PRIMARY KEY,
		name       TEXT NOT NULL,
		applied_at TEXT NOT NULL
	)`); err != nil {
		return 0, fmt.Errorf("criar schema_migrations: %w", err)
	}

	applied := map[int]bool{}
	rows, err := db.QueryContext(ctx, `SELECT version FROM schema_migrations`)
	if err != nil {
		return 0, err
	}
	for rows.Next() {
		var v int
		if err := rows.Scan(&v); err != nil {
			_ = rows.Close()
			return 0, err
		}
		applied[v] = true
	}
	_ = rows.Close()
	if err := rows.Err(); err != nil {
		return 0, err
	}

	n := 0
	for _, m := range ms {
		if applied[m.Version] {
			continue
		}
		tx, err := db.BeginTx(ctx, nil)
		if err != nil {
			return n, err
		}
		if _, err := tx.ExecContext(ctx, m.SQL); err != nil {
			_ = tx.Rollback()
			return n, fmt.Errorf("migração %s: %w", m.Name, err)
		}
		if _, err := tx.ExecContext(ctx,
			`INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)`,
			m.Version, m.Name, time.Now().UTC().Format(time.RFC3339)); err != nil {
			_ = tx.Rollback()
			return n, err
		}
		if err := tx.Commit(); err != nil {
			return n, err
		}
		n++
	}
	return n, nil
}
