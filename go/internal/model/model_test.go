package model

import (
	"strings"
	"testing"
	"time"
)

func valid() Hackathon {
	return Hackathon{
		Source: "devfolio", SourceID: "abc", Kind: KindHackathon,
		Name: "Hack X", URL: "https://hackx.devfolio.co",
	}
}

func TestValidate(t *testing.T) {
	tests := []struct {
		name    string
		mut     func(*Hackathon)
		wantErr string // "" = sem erro
	}{
		{name: "mínimo válido", mut: func(*Hackathon) {}},
		{name: "completo válido", mut: func(h *Hackathon) {
			h.Format, h.CountryCode = FormatHybrid, "PT"
			h.StartsAt, h.EndsAt = "2026-12-14", "2026-12-15T18:00:00Z"
			h.PrizeTotal, h.PrizeCurrency = Ptr(int64(1620)), "USD"
			h.TeamMin, h.TeamMax = Ptr(1), Ptr(4)
		}},
		{name: "sem nome", mut: func(h *Hackathon) { h.Name = " " }, wantErr: "name vazio"},
		{name: "kind inválido", mut: func(h *Hackathon) { h.Kind = "meetup" }, wantErr: "kind inválido"},
		{name: "format inválido", mut: func(h *Hackathon) { h.Format = "online" }, wantErr: "format inválido"},
		{name: "url relativa", mut: func(h *Hackathon) { h.URL = "/e/1" }, wantErr: "url sem http"},
		{name: "país em minúsculas", mut: func(h *Hackathon) { h.CountryCode = "pt" }, wantErr: "country_code"},
		{name: "moeda por símbolo", mut: func(h *Hackathon) {
			h.PrizeTotal, h.PrizeCurrency = Ptr(int64(5)), "$"
		}, wantErr: "prize_currency"},
		{name: "prémio sem moeda", mut: func(h *Hackathon) { h.PrizeTotal = Ptr(int64(5)) }, wantErr: "sem prize_currency"},
		{name: "data com fuso", mut: func(h *Hackathon) { h.StartsAt = "2026-12-14T09:00:00+01:00" }, wantErr: "não está em UTC"},
		{name: "data em texto", mut: func(h *Hackathon) { h.EndsAt = "Dec 22, 2026" }, wantErr: "data inválida"},
		{name: "equipa invertida", mut: func(h *Hackathon) { h.TeamMin, h.TeamMax = Ptr(5), Ptr(2) }, wantErr: "team_min 5 > team_max 2"},
		{name: "inscritos negativos", mut: func(h *Hackathon) { h.Participants = Ptr(-1) }, wantErr: "participants negativo"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			h := valid()
			tt.mut(&h)
			err := h.Validate()
			switch {
			case tt.wantErr == "" && err != nil:
				t.Fatalf("erro inesperado: %v", err)
			case tt.wantErr != "" && (err == nil || !strings.Contains(err.Error(), tt.wantErr)):
				t.Fatalf("erro = %v; queria algo com %q", err, tt.wantErr)
			}
		})
	}
}

func TestDateHelpers(t *testing.T) {
	ts := time.Date(2026, 12, 14, 9, 30, 0, 0, time.FixedZone("WET+1", 3600))
	if got := Timestamp(ts); got != "2026-12-14T08:30:00Z" {
		t.Errorf("Timestamp = %s", got)
	}
	if got := Date(ts); got != "2026-12-14" {
		t.Errorf("Date = %s", got)
	}
	for _, s := range []string{"2026-12-14", "2026-12-14T08:30:00Z"} {
		if _, err := ParseDate(s); err != nil {
			t.Errorf("ParseDate(%q): %v", s, err)
		}
	}
}
