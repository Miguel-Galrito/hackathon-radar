// Package sourcetest ajuda a testar adaptadores sem rede: um servidor que
// serve as fixtures gravadas em testdata/ e um cliente sem esperas.
package sourcetest

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Server serve fixtures. routes mapeia o URI pedido (caminho + query, tal
// como r.URL.RequestURI()) para um ficheiro. O /robots.txt sem rota dá 404
// (sem restrições); qualquer outro pedido sem rota falha o teste.
func Server(t testing.TB, routes map[string]string) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		file, ok := routes[r.URL.RequestURI()]
		if !ok {
			if r.URL.Path != "/robots.txt" {
				t.Errorf("sourcetest: pedido sem fixture: %s", r.URL.RequestURI())
			}
			http.NotFound(w, r)
			return
		}
		b, err := os.ReadFile(file)
		if err != nil {
			t.Errorf("sourcetest: %v", err)
			http.Error(w, err.Error(), http.StatusInternalServerError)
			return
		}
		switch filepath.Ext(file) {
		case ".json":
			w.Header().Set("Content-Type", "application/json")
		case ".html":
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
		case ".xml", ".rss", ".atom":
			w.Header().Set("Content-Type", "application/xml")
		}
		_, _ = w.Write(b)
	}))
	t.Cleanup(srv.Close)
	return srv
}

// Client é um httpx.Client para testes: sem esperas entre pedidos nem retries.
func Client() *httpx.Client {
	return httpx.New(httpx.Options{MinInterval: time.Nanosecond, MaxRetries: -1})
}

// ReadFile lê uma fixture ou falha o teste.
func ReadFile(t testing.TB, path string) []byte {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

// MustValidate falha o teste se h não passar no model.Hackathon.Validate.
func MustValidate(t testing.TB, h model.Hackathon) {
	t.Helper()
	if err := h.Validate(); err != nil {
		t.Fatalf("%s/%s inválido: %v", h.Source, h.SourceID, err)
	}
}
