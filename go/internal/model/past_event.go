package model

import (
	"errors"
	"fmt"
	"strings"
)

// PastEvent é um evento já terminado com as duas contagens que a previsão da
// concorrência precisa: quantos se inscreveram e quantos submeteram (Fase 4,
// D67). Vai para a tabela past_events (ver docs/BLUEPRINT.md). Só factos.
type PastEvent struct {
	Source   string
	SourceID string
	Kind     Kind   // hackathon ou ml_competition
	Category string // o tipo na fonte, tal como vem (ex.: "Development/Challenge")
	Name     string
	URL      string

	StartsAt string // RFC 3339 em UTC (ver Timestamp)
	EndsAt   string

	Registrants int  // inscritos no fim do evento
	Submitters  *int // pessoas (ou equipas) que submeteram, se a fonte as conta
	Submissions *int // entregas: pode haver várias por pessoa

	PrizeTotal    *int64 // soma dos prémios, em unidades da moeda
	PrizeCurrency string // ISO 4217
	PrizeCount    *int   // número de prémios
	SourceStatus  string // estado tal como a fonte o dá (COMPLETED, JUDGED…)
}

// Validate verifica os campos obrigatórios, as contagens e os formatos.
func (e PastEvent) Validate() error {
	var errs []error
	for _, f := range []struct{ name, v string }{
		{"source", e.Source}, {"source_id", e.SourceID}, {"name", e.Name}, {"url", e.URL},
	} {
		if strings.TrimSpace(f.v) == "" {
			errs = append(errs, fmt.Errorf("%s vazio", f.name))
		}
	}
	if e.Kind != KindHackathon && e.Kind != KindMLCompetition {
		errs = append(errs, fmt.Errorf("kind inválido %q", e.Kind))
	}
	if e.Registrants <= 0 {
		errs = append(errs, fmt.Errorf("registrants = %d (tem de ser > 0)", e.Registrants))
	}
	if e.Submitters == nil && e.Submissions == nil {
		errs = append(errs, errors.New("sem submitters nem submissions"))
	}
	for _, f := range []struct {
		name string
		v    *int
	}{{"submitters", e.Submitters}, {"submissions", e.Submissions}, {"prize_count", e.PrizeCount}} {
		if f.v != nil && *f.v < 0 {
			errs = append(errs, fmt.Errorf("%s negativo", f.name))
		}
	}
	if e.PrizeTotal != nil && (*e.PrizeTotal < 0 || !reCurrency.MatchString(e.PrizeCurrency)) {
		errs = append(errs, fmt.Errorf("prize_total %d com moeda %q", *e.PrizeTotal, e.PrizeCurrency))
	}
	for _, f := range []struct{ name, v string }{{"starts_at", e.StartsAt}, {"ends_at", e.EndsAt}} {
		if f.v == "" {
			continue
		}
		if _, err := ParseDate(f.v); err != nil {
			errs = append(errs, fmt.Errorf("%s: %w", f.name, err))
		}
	}
	return errors.Join(errs...)
}
