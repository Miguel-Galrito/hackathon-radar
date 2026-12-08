// Package model define o hackathon normalizado: o que cada adaptador produz e
// o que o store grava na tabela hackathons (ver docs/BLUEPRINT.md).
package model

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"
)

// Kind é o tipo de item.
type Kind string

const (
	KindHackathon     Kind = "hackathon"
	KindMLCompetition Kind = "ml_competition"
	KindWatch         Kind = "watch" // página anual vigiada pelo hash de um bloco de texto
)

// Format é a forma de participação. Vazio quer dizer "a fonte não diz".
type Format string

const (
	FormatUnknown  Format = ""
	FormatRemote   Format = "remote"
	FormatInPerson Format = "in_person"
	FormatHybrid   Format = "hybrid"
)

// Hackathon é um evento normalizado. Os campos opcionais vazios ("" ou nil)
// querem dizer "a fonte não diz"; nunca se inventa um valor por omissão.
type Hackathon struct {
	Source   string // nome do adaptador (devfolio, luma…)
	SourceID string // id estável na fonte; (Source, SourceID) é a chave do upsert
	Kind     Kind
	Name     string
	URL      string // página original do evento (o link da página pública)

	Organizers  []string
	Format      Format
	Location    string // texto livre, por exemplo "Lisboa, Portugal"
	CountryCode string // ISO 3166-1 alfa-2, em maiúsculas

	// Datas em ISO 8601: "2026-12-14" quando a fonte só dá o dia, ou
	// "2026-12-14T09:00:00Z" (UTC, ver Timestamp) quando dá a hora.
	StartsAt             string
	EndsAt               string
	RegistrationDeadline string
	SubmissionDeadline   string

	PrizeTotal     *int64 // soma dos prémios em dinheiro, em unidades da moeda
	PrizeCurrency  string // ISO 4217: USD, EUR, INR…
	PrizeCashCount *int   // número de prémios em dinheiro
	Participants   *int   // inscritos, tal como a fonte os conta
	TeamMin        *int
	TeamMax        *int
	Eligibility    string // restrições, em texto curto (idade, país, estudantes…)
	Themes         []string
	SourceStatus   string // estado tal como a fonte o dá (open, upcoming…)
}

var (
	reCountry  = regexp.MustCompile(`^[A-Z]{2}$`)
	reCurrency = regexp.MustCompile(`^[A-Z]{3}$`)
)

// Validate verifica os campos obrigatórios e os formatos, e devolve todos os
// problemas de uma vez.
func (h Hackathon) Validate() error {
	var errs []error
	for _, f := range []struct{ name, v string }{
		{"source", h.Source}, {"source_id", h.SourceID}, {"name", h.Name}, {"url", h.URL},
	} {
		if strings.TrimSpace(f.v) == "" {
			errs = append(errs, fmt.Errorf("%s vazio", f.name))
		}
	}
	switch h.Kind {
	case KindHackathon, KindMLCompetition, KindWatch:
	default:
		errs = append(errs, fmt.Errorf("kind inválido %q", h.Kind))
	}
	switch h.Format {
	case FormatUnknown, FormatRemote, FormatInPerson, FormatHybrid:
	default:
		errs = append(errs, fmt.Errorf("format inválido %q", h.Format))
	}
	if h.URL != "" && !strings.HasPrefix(h.URL, "https://") && !strings.HasPrefix(h.URL, "http://") {
		errs = append(errs, fmt.Errorf("url sem http(s): %q", h.URL))
	}
	if h.CountryCode != "" && !reCountry.MatchString(h.CountryCode) {
		errs = append(errs, fmt.Errorf("country_code inválido %q (ISO 3166-1 alfa-2, em maiúsculas)", h.CountryCode))
	}
	if h.PrizeCurrency != "" && !reCurrency.MatchString(h.PrizeCurrency) {
		errs = append(errs, fmt.Errorf("prize_currency inválida %q (ISO 4217)", h.PrizeCurrency))
	}
	if h.PrizeTotal != nil {
		if *h.PrizeTotal < 0 {
			errs = append(errs, errors.New("prize_total negativo"))
		}
		if h.PrizeCurrency == "" {
			errs = append(errs, errors.New("prize_total sem prize_currency"))
		}
	}
	for _, f := range []struct{ name, v string }{
		{"starts_at", h.StartsAt},
		{"ends_at", h.EndsAt},
		{"registration_deadline", h.RegistrationDeadline},
		{"submission_deadline", h.SubmissionDeadline},
	} {
		if f.v == "" {
			continue
		}
		if _, err := ParseDate(f.v); err != nil {
			errs = append(errs, fmt.Errorf("%s: %w", f.name, err))
		}
	}
	for _, f := range []struct {
		name string
		v    *int
	}{
		{"prize_cash_count", h.PrizeCashCount},
		{"participants", h.Participants},
		{"team_min", h.TeamMin},
		{"team_max", h.TeamMax},
	} {
		if f.v != nil && *f.v < 0 {
			errs = append(errs, fmt.Errorf("%s negativo", f.name))
		}
	}
	if h.TeamMin != nil && h.TeamMax != nil && *h.TeamMin > *h.TeamMax {
		errs = append(errs, fmt.Errorf("team_min %d > team_max %d", *h.TeamMin, *h.TeamMax))
	}
	return errors.Join(errs...)
}

const dateLayout = "2006-01-02"

// Date formata só o dia, para fontes que não dão a hora.
func Date(t time.Time) string { return t.Format(dateLayout) }

// Timestamp formata um instante em UTC, RFC 3339.
func Timestamp(t time.Time) string { return t.UTC().Format(time.RFC3339) }

// ParseDate aceita "2006-01-02" ou RFC 3339 em UTC (a acabar em "Z").
func ParseDate(s string) (time.Time, error) {
	if t, err := time.Parse(dateLayout, s); err == nil {
		return t, nil
	}
	t, err := time.Parse(time.RFC3339, s)
	if err != nil {
		return time.Time{}, fmt.Errorf("data inválida %q (esperado AAAA-MM-DD ou RFC 3339 em UTC)", s)
	}
	if !strings.HasSuffix(s, "Z") {
		return time.Time{}, fmt.Errorf("data %q não está em UTC (usa model.Timestamp)", s)
	}
	return t, nil
}

// Ptr devolve um ponteiro para v, para preencher os campos opcionais.
func Ptr[T any](v T) *T { return &v }
