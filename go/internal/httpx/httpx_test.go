package httpx

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestRobotsMatch(t *testing.T) {
	tests := []struct {
		pattern, path string
		want          bool
	}{
		{"/", "/x", true},
		{"/api/", "/api/public/x", true},
		{"/api/", "/apix", false},
		{"/*.json", "/a/b.json", true},
		{"/*.json$", "/a/b.json", true},
		{"/*.json$", "/a/b.json?x=1", false},
		{"/fish$", "/fish", true},
		{"/fish$", "/fish/", false},
		{"/a*b*c", "/a-x-b-y-c-z", true},
		{"/a*b*c", "/a-x-c-y-b", false},
		{"/search?q=", "/search?q=hackathon", true},
	}
	for _, tt := range tests {
		if got := robotsMatch(tt.pattern, tt.path); got != tt.want {
			t.Errorf("robotsMatch(%q, %q) = %v, want %v", tt.pattern, tt.path, got, tt.want)
		}
	}
}

func TestParseRobots(t *testing.T) {
	body := []byte("FEFFUser-agent: *\nDisallow: /api/\nAllow: /api/public/\nCrawl-delay: 2\n\n" +
		"User-agent: GPTBot\nUser-agent: other\nDisallow: /\n\n" +
		"# comentário\nUser-agent: *\nDisallow: /private # resto\n")
	r := parseRobots(body, robotsToken)
	tests := []struct {
		path string
		want bool
	}{
		{"/", true},
		{"/hackathons/", true},
		{"/api/x", false},
		{"/api/public/opportunity?page=1", true}, // Allow mais comprido ganha
		{"/private/a", false},                    // 2.º grupo "*" junta-se ao 1.º
	}
	for _, tt := range tests {
		if got := r.allowed(tt.path); got != tt.want {
			t.Errorf("allowed(%q) = %v, want %v", tt.path, got, tt.want)
		}
	}
	if r.crawlDelay != 2*time.Second {
		t.Errorf("crawlDelay = %s", r.crawlDelay)
	}

	own := parseRobots([]byte("User-agent: *\nDisallow: /\n\nUser-agent: Hackathon-Radar\nAllow: /\n"), robotsToken)
	if !own.allowed("/x") {
		t.Error("o grupo próprio devia ganhar ao grupo *")
	}
	if !parseRobots([]byte("<html>not robots</html>"), robotsToken).allowed("/x") {
		t.Error("um robots sem regras devia deixar tudo")
	}
}

// server devolve um servidor de teste e o registo dos pedidos recebidos.
func server(t *testing.T, h http.HandlerFunc) (*httptest.Server, *[]string) {
	t.Helper()
	var mu sync.Mutex
	var seen []string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		seen = append(seen, r.URL.RequestURI())
		mu.Unlock()
		h(w, r)
	}))
	t.Cleanup(srv.Close)
	return srv, &seen
}

// testClient não espera de verdade: regista as esperas pedidas.
func testClient() (*Client, *[]time.Duration) {
	c := New(Options{MinInterval: time.Nanosecond, BaseBackoff: time.Second})
	var waits []time.Duration
	var mu sync.Mutex
	c.sleep = func(ctx context.Context, d time.Duration) error {
		if d > time.Millisecond {
			mu.Lock()
			waits = append(waits, d)
			mu.Unlock()
		}
		return ctx.Err()
	}
	return c, &waits
}

func TestGetRetriesAndStats(t *testing.T) {
	calls := 0
	srv, seen := server(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/robots.txt" {
			http.NotFound(w, r)
			return
		}
		if got := r.Header.Get("User-Agent"); got != DefaultUserAgent {
			t.Errorf("User-Agent = %q", got)
		}
		calls++
		switch calls {
		case 1:
			w.WriteHeader(http.StatusServiceUnavailable)
		case 2:
			w.Header().Set("Retry-After", "3")
			w.WriteHeader(http.StatusTooManyRequests)
		default:
			_, _ = w.Write([]byte(`{"ok":true}`))
		}
	})
	c, waits := testClient()
	var v struct{ OK bool }
	if err := c.GetJSON(context.Background(), srv.URL+"/api?x=1", &v); err != nil {
		t.Fatal(err)
	}
	if !v.OK {
		t.Fatal("corpo não descodificado")
	}
	if got := strings.Join(*seen, " "); got != "/robots.txt /api?x=1 /api?x=1 /api?x=1" {
		t.Errorf("pedidos = %s", got)
	}
	// 1.º retry: backoff de 1 s; 2.º retry: o Retry-After de 3 s.
	if len(*waits) != 2 || (*waits)[0] != time.Second || (*waits)[1] != 3*time.Second {
		t.Errorf("esperas = %v", *waits)
	}
	st := c.Stats()
	if st.Requests != 4 || st.Retries != 2 || len(st.Latencies) != 4 {
		t.Errorf("stats = %+v", st)
	}
}

func TestGetErrors(t *testing.T) {
	tests := []struct {
		name      string
		robots    string // "" = 404
		robotsSt  int
		status    int
		header    map[string]string
		wantErr   func(error) bool
		wantCalls int // pedidos ao caminho (sem contar o robots.txt)
	}{
		{
			name: "404 sem retry", status: http.StatusNotFound, wantCalls: 1,
			wantErr: func(err error) bool { var se *StatusError; return errors.As(err, &se) && se.Status == 404 },
		},
		{
			name: "500 esgota os 2 retries", status: http.StatusInternalServerError, wantCalls: 3,
			wantErr: func(err error) bool { var se *StatusError; return errors.As(err, &se) && se.Status == 500 },
		},
		{
			name: "Retry-After acima do limite", status: http.StatusTooManyRequests, wantCalls: 1,
			header:  map[string]string{"Retry-After": "3600"},
			wantErr: func(err error) bool { return err != nil && strings.Contains(err.Error(), "acima do limite") },
		},
		{
			name: "robots proíbe", robots: "User-agent: *\nDisallow: /api/\n", wantCalls: 0,
			wantErr: func(err error) bool { return errors.Is(err, ErrDisallowed) },
		},
		{
			name: "robots com 503 proíbe tudo", robotsSt: http.StatusServiceUnavailable, wantCalls: 0,
			wantErr: func(err error) bool { return errors.Is(err, ErrDisallowed) },
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			calls := 0
			srv, _ := server(t, func(w http.ResponseWriter, r *http.Request) {
				if r.URL.Path == "/robots.txt" {
					switch {
					case tt.robotsSt != 0:
						w.WriteHeader(tt.robotsSt)
					case tt.robots != "":
						_, _ = w.Write([]byte(tt.robots))
					default:
						http.NotFound(w, r)
					}
					return
				}
				calls++
				for k, v := range tt.header {
					w.Header().Set(k, v)
				}
				w.WriteHeader(tt.status)
			})
			c, _ := testClient()
			_, err := c.Get(context.Background(), srv.URL+"/api/x", nil)
			if !tt.wantErr(err) {
				t.Fatalf("erro inesperado: %v", err)
			}
			if calls != tt.wantCalls {
				t.Errorf("pedidos ao caminho = %d, want %d", calls, tt.wantCalls)
			}
		})
	}
}

func TestRateLimitPerHost(t *testing.T) {
	srv, _ := server(t, func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte("ok")) })
	c := New(Options{MinInterval: time.Second})
	var waits []time.Duration
	c.sleep = func(_ context.Context, d time.Duration) error { waits = append(waits, d); return nil }
	for range 3 {
		if _, err := c.Get(context.Background(), srv.URL+"/x", nil); err != nil {
			t.Fatal(err)
		}
	}
	// robots.txt + 3 pedidos = 4 reservas; o relógio quase não anda, por isso
	// as esperas são ~0 s, ~1 s, ~2 s e ~3 s.
	if len(waits) != 4 {
		t.Fatalf("esperas = %v", waits)
	}
	for i, d := range waits {
		want := time.Duration(i) * time.Second
		if d < want-100*time.Millisecond || d > want {
			t.Errorf("espera %d = %s, want ≈ %s", i, d, want)
		}
	}
}

// Um redirect é outro pedido ao host: espera pela vez dele e passa pelo
// robots.txt (D67). Antes, o salto seguia no mesmo instante.
func TestRedirectWaitsAndChecksRobots(t *testing.T) {
	srv, seen := server(t, func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/robots.txt":
			_, _ = w.Write([]byte("User-agent: *\nDisallow: /private\n"))
		case "/old":
			http.Redirect(w, r, "/new", http.StatusFound)
		case "/leak":
			http.Redirect(w, r, "/private/x", http.StatusFound)
		default:
			_, _ = w.Write([]byte("ok"))
		}
	})
	c := New(Options{MinInterval: time.Second})
	var waits []time.Duration
	c.sleep = func(_ context.Context, d time.Duration) error { waits = append(waits, d); return nil }

	resp, err := c.Get(context.Background(), srv.URL+"/old", nil)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.HasSuffix(resp.URL, "/new") {
		t.Errorf("URL final = %q", resp.URL)
	}
	// robots.txt, /old e o salto para /new: 3 reservas, a ~0 s, ~1 s e ~2 s.
	if len(waits) != 3 || waits[2] < 1900*time.Millisecond {
		t.Errorf("esperas = %v; o salto do redirect não esperou pela vez do host", waits)
	}
	if st := c.Stats(); st.Requests != 3 {
		t.Errorf("pedidos = %d, want 3 (robots, /old, /new)", st.Requests)
	}

	if _, err := c.Get(context.Background(), srv.URL+"/leak", nil); !errors.Is(err, ErrDisallowed) {
		t.Errorf("redirect para um caminho proibido: erro = %v, want ErrDisallowed", err)
	}
	got := strings.Join(*seen, " ")
	if strings.Contains(got, "/private") {
		t.Errorf("pediu um caminho proibido pelo robots: %s", got)
	}
	if n := strings.Count(got, "/leak"); n != 1 {
		t.Errorf("/leak pedido %d vezes; um redirect proibido não se repete", n)
	}
}

func TestPercentile(t *testing.T) {
	s := Stats{Latencies: []time.Duration{5, 1, 4, 2, 3, 10, 6, 7, 8, 9}}
	if got := s.Percentile(50); got != 5 {
		t.Errorf("p50 = %d", got)
	}
	if got := s.Percentile(95); got != 10 {
		t.Errorf("p95 = %d", got)
	}
	if got := (Stats{}).Percentile(95); got != 0 {
		t.Errorf("p95 vazio = %d", got)
	}
}
