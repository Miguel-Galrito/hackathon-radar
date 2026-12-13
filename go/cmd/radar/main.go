// Comando radar: ingestão de hackathons.
package main

import (
	"context"
	"database/sql"
	"flag"
	"fmt"
	"log/slog"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/backfill"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/ingest"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/runs"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/all" // regista os adaptadores
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/store"
)

// version é preenchida no build com -ldflags "-X main.version=...".
var version = "dev"

const usage = `radar — ingestão de hackathons

Uso:
  radar version
  radar sources                                   lista as fontes registadas
  radar migrate [--db out/radar.db]
  radar ingest  [--db out/radar.db] [--source a,b]
  radar fetch   [-o ficheiro] [--accept tipo] URL  GET com o cliente do projeto
                                                  (robots, User-Agent, retry),
                                                  para gravar fixtures
  radar backfill [--db out/radar.db] --source topcoder,hackster,zindi
                 [--pages 20] [--ids 1-560[,a-b]] [--interval 1s]
                                                  eventos terminados com inscritos
                                                  e submissões (past_events, D67;
                                                  o Zindi só para o modelo, D71)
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
	case "sources":
		for _, s := range sources.All() {
			fmt.Println(s.Name())
		}
	case "migrate":
		err = runMigrate(ctx, os.Args[2:])
	case "ingest":
		err = runIngest(ctx, os.Args[2:])
	case "fetch":
		err = runFetch(ctx, os.Args[2:])
	case "backfill":
		err = runBackfill(ctx, os.Args[2:])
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
	db, err := openDB(ctx, *dbPath)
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

func runIngest(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("ingest", flag.ContinueOnError)
	dbPath := fs.String("db", "out/radar.db", "caminho da base SQLite")
	only := fs.String("source", "", "fontes separadas por vírgulas (por omissão, todas)")
	grow := fs.String("accept-growth", "", "fontes em que se aceita, só nesta corrida, crescer "+
		"mais do que a guarda do triplo deixa (ex.: depois de alargar o adaptador)")
	if err := fs.Parse(args); err != nil {
		return err
	}
	accept := map[string]bool{}
	for _, n := range strings.Split(*grow, ",") {
		if n = strings.TrimSpace(n); n != "" {
			accept[n] = true
		}
	}
	srcs, err := pick(*only)
	if err != nil {
		return err
	}
	db, err := openDB(ctx, *dbPath)
	if err != nil {
		return err
	}
	defer func() { _ = db.Close() }()
	if _, err := store.Migrate(ctx, db); err != nil {
		return err
	}

	runID := runs.NewRunID(time.Now())
	var failed []string
	// As fontes correm uma de cada vez: cada uma tem o seu cliente (e as suas
	// estatísticas), e assim duas fontes no mesmo host nunca passam de 1 pedido/s.
	for _, s := range srcs {
		cfg := ingest.Config{}
		if accept[s.Name()] {
			// Uma decisão humana e explícita, que fica no log: a guarda não dispara.
			cfg.GuardFactor = 1 << 30
			slog.Warn("guarda do triplo desligada nesta corrida", "source", s.Name())
		}
		res, err := ingest.Run(ctx, db, s, httpx.New(httpx.Options{}), runID, cfg)
		if err != nil {
			return fmt.Errorf("%s: %w", s.Name(), err)
		}
		slog.Info("run", "source", s.Name(), "status", res.Status,
			"seen", res.ItemsSeen, "new", res.ItemsNew, "changed", res.ItemsChanged,
			"unchanged", res.ItemsUnchanged, "errors", res.Errors,
			"requests", res.HTTPRequests, "retries", res.HTTPRetries,
			"p50_ms", res.LatencyP50.Milliseconds(), "p95_ms", res.LatencyP95.Milliseconds(),
			"duration_ms", res.Duration.Milliseconds(), "error", res.ErrorMessage)
		if res.Status != runs.StatusOK {
			failed = append(failed, s.Name())
		}
	}
	if len(failed) > 0 {
		return fmt.Errorf("fontes com falha: %s", strings.Join(failed, ", "))
	}
	return nil
}

func runFetch(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("fetch", flag.ContinueOnError)
	out := fs.String("o", "", "ficheiro de saída (por omissão, stdout)")
	accept := fs.String("accept", "", "cabeçalho Accept")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if fs.NArg() != 1 {
		return fmt.Errorf("uso: radar fetch [-o ficheiro] [--accept tipo] URL")
	}
	var header map[string][]string
	if *accept != "" {
		header = map[string][]string{"Accept": {*accept}}
	}
	resp, err := httpx.New(httpx.Options{}).Get(ctx, fs.Arg(0), header)
	if err != nil {
		return err
	}
	if *out == "" {
		_, err = os.Stdout.Write(resp.Body)
	} else {
		if err := os.MkdirAll(filepath.Dir(*out), 0o755); err != nil {
			return err
		}
		err = os.WriteFile(*out, resp.Body, 0o644)
	}
	slog.Info("fetch", "url", resp.URL, "status", resp.Status, "bytes", len(resp.Body),
		"content_type", resp.Header.Get("Content-Type"))
	return err
}

func runBackfill(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("backfill", flag.ContinueOnError)
	dbPath := fs.String("db", "out/radar.db", "caminho da base SQLite")
	only := fs.String("source", "topcoder,hackster", "fontes separadas por vírgulas")
	pages := fs.Int("pages", 20, "topcoder: páginas de 100 desafios, do fim mais recente para trás")
	ids := fs.String("ids", "1-560", "hackster: intervalos de ids de concurso (de-até, separados por vírgulas)")
	interval := fs.Duration("interval", time.Second, "intervalo mínimo entre pedidos ao mesmo host (≥ 1s)")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *interval < time.Second {
		return fmt.Errorf("--interval %s abaixo de 1s (regra 2: no máximo 1 pedido por segundo por host)", *interval)
	}
	idList, err := backfill.ParseIDs(*ids)
	if err != nil {
		return err
	}
	var srcs []backfill.Source
	for _, name := range strings.Split(*only, ",") {
		switch strings.TrimSpace(name) {
		case "topcoder":
			srcs = append(srcs, backfill.NewTopcoder(*pages))
		case "hackster":
			srcs = append(srcs, backfill.NewHackster(idList))
		case "zindi":
			srcs = append(srcs, backfill.NewZindi())
		default:
			return fmt.Errorf("backfill: fonte sem histórico %q (há: topcoder, hackster, zindi)", name)
		}
	}
	db, err := openDB(ctx, *dbPath)
	if err != nil {
		return err
	}
	defer func() { _ = db.Close() }()
	if _, err := store.Migrate(ctx, db); err != nil {
		return err
	}
	for _, s := range srcs {
		res, err := backfill.Run(ctx, db, s, httpx.New(httpx.Options{MinInterval: *interval}), time.Now)
		slog.Info("backfill", "source", s.Name(), "seen", res.Seen, "new", res.New,
			"changed", res.Changed, "unchanged", res.Same, "skipped", res.Skipped, "errors", res.Errors,
			"requests", res.Requests, "p50_ms", res.P50.Milliseconds(), "p95_ms", res.P95.Milliseconds(),
			"duration_ms", res.Duration.Milliseconds())
		if err != nil {
			return fmt.Errorf("%s: %w", s.Name(), err)
		}
	}
	return nil
}

func pick(only string) ([]sources.Source, error) {
	if only == "" {
		all := sources.All()
		if len(all) == 0 {
			return nil, fmt.Errorf("não há fontes registadas")
		}
		// Uma fonte sem a configuração de que precisa (a chave do Kaggle) fica de fora
		// desta corrida, com um aviso, em vez de a fazer falhar.
		var out []sources.Source
		for _, s := range all {
			if c, ok := s.(sources.Configured); ok {
				if ready, why := c.Configured(); !ready {
					slog.Warn("fonte saltada: falta configuração", "source", s.Name(), "why", why)
					continue
				}
			}
			out = append(out, s)
		}
		return out, nil
	}
	var out []sources.Source
	for _, name := range strings.Split(only, ",") {
		s, ok := sources.Get(strings.TrimSpace(name))
		if !ok {
			return nil, fmt.Errorf("fonte desconhecida %q (ver: radar sources)", name)
		}
		out = append(out, s)
	}
	return out, nil
}

func openDB(ctx context.Context, path string) (*sql.DB, error) {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return nil, err
	}
	return store.Open(ctx, path)
}
