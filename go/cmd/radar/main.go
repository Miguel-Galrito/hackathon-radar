// Comando radar: ingestão de hackathons (Fase 0: version e migrate).
package main

import (
	"context"
	"flag"
	"fmt"
	"log/slog"
	"os"
	"os/signal"
	"path/filepath"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/store"
)

// version é preenchida no build com -ldflags "-X main.version=...".
var version = "dev"

const usage = `radar — ingestão de hackathons

Uso:
  radar version
  radar migrate [--db out/radar.db]
`

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stderr, nil))
	slog.SetDefault(logger)

	if len(os.Args) < 2 {
		fmt.Fprint(os.Stderr, usage)
		os.Exit(2)
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()

	var err error
	switch os.Args[1] {
	case "version":
		fmt.Println(version)
	case "migrate":
		err = runMigrate(ctx, os.Args[2:])
	case "-h", "--help", "help":
		fmt.Print(usage)
	default:
		fmt.Fprintf(os.Stderr, "comando desconhecido %q\n\n%s", os.Args[1], usage)
		os.Exit(2)
	}
	if err != nil {
		slog.Error("falhou", "cmd", os.Args[1], "err", err)
		os.Exit(1)
	}
}

func runMigrate(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("migrate", flag.ContinueOnError)
	dbPath := fs.String("db", "out/radar.db", "caminho da base SQLite")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(*dbPath), 0o755); err != nil {
		return err
	}
	db, err := store.Open(ctx, *dbPath)
	if err != nil {
		return err
	}
	defer func() { _ = db.Close() }()
	n, err := store.Migrate(ctx, db)
	if err != nil {
		return err
	}
	slog.Info("migrate", "db", *dbPath, "aplicadas", n)
	return nil
}
