package kaggle

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

// Ainda sem fixtures reais da API: precisam da chave do Miguel (T14). Estes testes
// cobrem o que não depende da resposta: a chave, o salto sem chave e o Normalize
// sobre o nosso próprio Body.

func clearEnv(t *testing.T) {
	t.Helper()
	for _, k := range []string{"KAGGLE_API_TOKEN", "KAGGLE_USERNAME", "KAGGLE_KEY"} {
		t.Setenv(k, "")
	}
	t.Setenv("KAGGLE_CONFIG_DIR", t.TempDir()) // vazio: sem kaggle.json
}

func TestEnvCredentials(t *testing.T) {
	tests := []struct {
		name    string
		env     map[string]string
		json    string // conteúdo do kaggle.json ("" = não existe)
		token   string // conteúdo do access_token ("" = não existe)
		want    Credentials
		wantErr error
	}{
		{name: "sem nada", wantErr: ErrNoCredentials},
		{name: "token novo", env: map[string]string{"KAGGLE_API_TOKEN": " KGAT_x "},
			want: Credentials{Token: "KGAT_x"}},
		{name: "par no ambiente", env: map[string]string{"KAGGLE_USERNAME": "u", "KAGGLE_KEY": "k"},
			want: Credentials{Username: "u", Key: "k"}},
		{name: "só o utilizador não chega", env: map[string]string{"KAGGLE_USERNAME": "u"},
			wantErr: ErrNoCredentials},
		{name: "kaggle.json", json: `{"username":"u","key":"k"}`,
			want: Credentials{Username: "u", Key: "k"}},
		{name: "o token ganha ao ficheiro", env: map[string]string{"KAGGLE_API_TOKEN": "t"},
			json: `{"username":"u","key":"k"}`, want: Credentials{Token: "t"}},
		{name: "access_token", token: "KGAT_f\n", want: Credentials{Token: "KGAT_f"}},
		{name: "access_token com BOM e CRLF", token: "\ufeffKGAT_f\r\n", want: Credentials{Token: "KGAT_f"}},
		{name: "access_token ganha ao kaggle.json", token: "KGAT_f",
			json: `{"username":"u","key":"k"}`, want: Credentials{Token: "KGAT_f"}},
		{name: "access_token vazio cai no kaggle.json", token: "  \n",
			json: `{"username":"u","key":"k"}`, want: Credentials{Username: "u", Key: "k"}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			clearEnv(t)
			for k, v := range tt.env {
				t.Setenv(k, v)
			}
			dir := t.TempDir()
			t.Setenv("KAGGLE_CONFIG_DIR", dir)
			for file, body := range map[string]string{"kaggle.json": tt.json, "access_token": tt.token} {
				if body == "" {
					continue
				}
				if err := os.WriteFile(filepath.Join(dir, file), []byte(body), 0o600); err != nil {
					t.Fatal(err)
				}
			}
			got, err := EnvCredentials()
			if !errors.Is(err, tt.wantErr) {
				t.Fatalf("erro = %v, want %v", err, tt.wantErr)
			}
			if got != tt.want {
				t.Errorf("got %+v, want %+v", got, tt.want)
			}
		})
	}
}

func TestHeaderNeverLeaksIntoBody(t *testing.T) {
	h := Credentials{Username: "u", Key: "segredo"}.header()
	if got := h.Get("Authorization"); got != "Basic dTpzZWdyZWRv" {
		t.Errorf("Authorization = %q", got)
	}
	if got := (Credentials{Token: "t"}).header().Get("Authorization"); got != "Bearer t" {
		t.Errorf("Authorization = %q", got)
	}
	s := New()
	r, err := s.raw("titanic", apiItem{Ref: "titanic", Title: "Titanic"})
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(r.Body), "segredo") {
		t.Error("a chave foi parar ao Body")
	}
}

func TestConfiguredWithoutKey(t *testing.T) {
	clearEnv(t)
	var s sources.Source = New()
	c, ok := s.(sources.Configured)
	if !ok {
		t.Fatal("o Kaggle tem de implementar sources.Configured")
	}
	if ready, why := c.Configured(); ready || why == "" {
		t.Errorf("Configured() = %v, %q; want false com motivo", ready, why)
	}
}

func TestSlugOf(t *testing.T) {
	tests := []struct {
		it   apiItem
		want string
	}{
		{apiItem{Ref: "titanic"}, "titanic"},
		{apiItem{Ref: "https://www.kaggle.com/competitions/titanic/"}, "titanic"},
		{apiItem{URL: "https://www.kaggle.com/c/arc-prize-2027"}, "arc-prize-2027"},
		{apiItem{}, ""},
	}
	for _, tt := range tests {
		if got := slugOf(tt.it); got != tt.want {
			t.Errorf("slugOf(%+v) = %q, want %q", tt.it, got, tt.want)
		}
	}
}

func TestNormalize(t *testing.T) {
	s := New()
	now := time.Date(2026, 12, 12, 12, 0, 0, 0, time.UTC)
	tests := []struct {
		name string
		it   apiItem
		want model.Hackathon
	}{
		{
			name: "prémio em dinheiro, equipas e prazos",
			it: apiItem{Ref: "arc-prize-2027", Title: " ARC Prize 2027 ", OrganizationName: "ARC Prize",
				Category: "Featured", Reward: "$1,000,000", Tags: []tag{{"reasoning"}, {"Featured"}},
				EnabledDate: "2026-11-01T00:00:00Z", Deadline: "2027-11-03T23:59:00Z",
				NewEntrantDeadline: "2027-10-27T23:59:00.000Z", MaxTeamSize: model.Ptr(5),
				TeamCount: model.Ptr(812)},
			want: model.Hackathon{Source: name, SourceID: "arc-prize-2027", Kind: model.KindMLCompetition,
				Name: "ARC Prize 2027", URL: "https://www.kaggle.com/competitions/arc-prize-2027",
				Organizers: []string{"ARC Prize"}, Format: model.FormatRemote,
				StartsAt: "2026-11-01T00:00:00Z", EndsAt: "2027-11-03T23:59:00Z",
				SubmissionDeadline: "2027-11-03T23:59:00Z", RegistrationDeadline: "2027-10-27T23:59:00Z",
				PrizeTotal: model.Ptr(int64(1_000_000)), PrizeCurrency: "USD", Participants: model.Ptr(812),
				TeamMax: model.Ptr(5), Themes: []string{"Featured", "reasoning"}, SourceStatus: "open"},
		},
		{
			name: "Knowledge não é dinheiro",
			it: apiItem{Ref: "titanic", Title: "Titanic", Category: "Getting Started", Reward: "Knowledge",
				Deadline: "2030-01-07T23:59:00Z"},
			want: model.Hackathon{Source: name, SourceID: "titanic", Kind: model.KindMLCompetition,
				Name: "Titanic", URL: "https://www.kaggle.com/competitions/titanic",
				Format: model.FormatRemote, EndsAt: "2030-01-07T23:59:00Z",
				SubmissionDeadline: "2030-01-07T23:59:00Z", Themes: []string{"Getting Started"},
				SourceStatus: "open"},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if !isOpen(tt.it, now) {
				t.Fatal("devia estar aberta")
			}
			r, err := s.raw(slugOf(tt.it), tt.it)
			if err != nil {
				t.Fatal(err)
			}
			h, err := s.Normalize(r)
			if err != nil {
				t.Fatal(err)
			}
			if err := h.Validate(); err != nil {
				t.Fatal(err)
			}
			got, _ := json.Marshal(h)
			want, _ := json.Marshal(tt.want)
			if string(got) != string(want) {
				t.Errorf("\n got %s\nwant %s", got, want)
			}
		})
	}
}

func TestIsOpen(t *testing.T) {
	now := time.Date(2026, 12, 12, 12, 0, 0, 0, time.UTC)
	tests := []struct {
		it   apiItem
		want bool
	}{
		{apiItem{Deadline: "2026-12-13T00:00:00Z"}, true},
		{apiItem{Deadline: "2026-12-12T11:59:00Z"}, false},
		{apiItem{Deadline: ""}, false},
		{apiItem{Deadline: "2027-01-01T00:00:00Z", SubmissionsOff: true}, false},
	}
	for _, tt := range tests {
		if got := isOpen(tt.it, now); got != tt.want {
			t.Errorf("isOpen(%q, off=%v) = %v", tt.it.Deadline, tt.it.SubmissionsOff, got)
		}
	}
}
