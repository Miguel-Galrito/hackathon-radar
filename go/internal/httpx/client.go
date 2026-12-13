package httpx

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"net/url"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

// DefaultUserAgent identifica o projeto e diz onde ler o que ele faz.
const DefaultUserAgent = "hackathon-radar/0.1 (+https://github.com/Miguel-Galrito/hackathon-radar)"

// robotsToken é o nome com que se procura um grupo próprio no robots.txt.
const robotsToken = "hackathon-radar"

// Options configura o cliente. Os zeros dão os valores por omissão.
type Options struct {
	UserAgent     string
	MinInterval   time.Duration // entre pedidos ao mesmo host; por omissão 1 s
	MaxRetries    int           // por omissão 2; negativo = sem retries
	BaseBackoff   time.Duration // espera antes do 1.º retry, que dobra no 2.º; por omissão 2 s
	MaxRetryAfter time.Duration // Retry-After acima disto → desiste; por omissão 60 s
	Timeout       time.Duration // por pedido; por omissão 30 s
	MaxBodyBytes  int64         // por omissão 10 MiB
	// Por omissão, um cliente sem cookies e com no máximo 5 redirects. Cada
	// redirect é outro pedido: passa pelo robots.txt e espera pela vez do host,
	// como um Get (D67). Um HTTPClient próprio não tem esta garantia.
	HTTPClient *http.Client
}

func (o Options) withDefaults() Options {
	if o.UserAgent == "" {
		o.UserAgent = DefaultUserAgent
	}
	if o.MinInterval == 0 {
		o.MinInterval = time.Second
	}
	switch {
	case o.MaxRetries == 0:
		o.MaxRetries = 2
	case o.MaxRetries < 0:
		o.MaxRetries = 0
	}
	if o.BaseBackoff == 0 {
		o.BaseBackoff = 2 * time.Second
	}
	if o.MaxRetryAfter == 0 {
		o.MaxRetryAfter = 60 * time.Second
	}
	if o.Timeout == 0 {
		o.Timeout = 30 * time.Second
	}
	if o.MaxBodyBytes == 0 {
		o.MaxBodyBytes = 10 << 20
	}
	return o
}

// Response é uma resposta 2xx já lida.
type Response struct {
	URL    string // URL final, depois dos redirects
	Status int
	Header http.Header
	Body   []byte
}

// StatusError é uma resposta que não é 2xx (depois dos retries, se os houve).
type StatusError struct {
	URL    string
	Status int
}

func (e *StatusError) Error() string { return fmt.Sprintf("HTTP %d em %s", e.Status, e.URL) }

var errTooLarge = errors.New("resposta grande demais")

// Client é seguro para usar em várias goroutines. Cria-se um por run de
// fonte, para as estatísticas serem dessa fonte.
type Client struct {
	opt Options
	hc  *http.Client

	mu     sync.Mutex
	next   map[string]time.Time     // host → primeiro instante livre para um pedido
	delay  map[string]time.Duration // host → Crawl-delay do robots.txt
	robots map[string]*robotsRules  // scheme://host → regras
	stats  Stats

	now   func() time.Time
	sleep func(context.Context, time.Duration) error
}

// New cria um cliente.
func New(opt Options) *Client {
	opt = opt.withDefaults()
	c := &Client{
		opt: opt, hc: opt.HTTPClient,
		next:   map[string]time.Time{},
		delay:  map[string]time.Duration{},
		robots: map[string]*robotsRules{},
		now:    time.Now,
		sleep:  sleepCtx,
	}
	if c.hc == nil {
		c.hc = &http.Client{CheckRedirect: c.checkRedirect}
	}
	return c
}

// checkRedirect trata o salto de um redirect como um pedido novo: o robots.txt
// do destino tem de o deixar e espera-se pela vez do host (regra 2: no máximo
// 1 pedido por segundo por host). Antes de 13/12/2026 o salto seguia logo, e um
// /contests/{id} do Hackster dava 2 pedidos no mesmo instante (D67).
func (c *Client) checkRedirect(req *http.Request, via []*http.Request) error {
	if len(via) >= 5 {
		return errors.New("mais de 5 redirects")
	}
	if err := c.checkRobots(req.Context(), req.URL); err != nil {
		return err
	}
	if err := c.wait(req.Context(), req.URL.Host); err != nil {
		return err
	}
	c.mu.Lock()
	c.stats.Requests++
	c.mu.Unlock()
	return nil
}

// Get faz um GET a rawURL, se o robots.txt deixar. header pode ser nil.
// Devolve *StatusError para respostas que não são 2xx e um erro que embrulha
// ErrDisallowed se o robots.txt proibir o caminho.
func (c *Client) Get(ctx context.Context, rawURL string, header http.Header) (*Response, error) {
	u, err := url.Parse(rawURL)
	if err != nil {
		return nil, fmt.Errorf("url inválida %q: %w", rawURL, err)
	}
	if (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		return nil, fmt.Errorf("url inválida %q", rawURL)
	}
	if err := c.checkRobots(ctx, u); err != nil {
		return nil, err
	}
	return c.do(ctx, u, header)
}

// GetJSON faz Get com Accept: application/json e descodifica o corpo para v.
func (c *Client) GetJSON(ctx context.Context, rawURL string, v any) error {
	resp, err := c.Get(ctx, rawURL, http.Header{"Accept": {"application/json"}})
	if err != nil {
		return err
	}
	if err := json.Unmarshal(resp.Body, v); err != nil {
		return fmt.Errorf("JSON inválido em %s: %w", rawURL, err)
	}
	return nil
}

func (c *Client) do(ctx context.Context, u *url.URL, header http.Header) (*Response, error) {
	for attempt := 0; ; attempt++ {
		if err := c.wait(ctx, u.Host); err != nil {
			return nil, err
		}
		start := c.now()
		resp, err := c.once(ctx, u.String(), header)
		c.record(c.now().Sub(start), attempt > 0)
		if err == nil && resp.Status >= 200 && resp.Status < 300 {
			return resp, nil
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		fail := err
		if fail == nil {
			fail = &StatusError{URL: u.String(), Status: resp.Status}
		}
		if !retryable(err, resp) || attempt >= c.opt.MaxRetries {
			return nil, fail
		}
		wait := c.opt.BaseBackoff << attempt
		if resp != nil {
			if ra, ok := retryAfter(resp.Header, c.now()); ok {
				if ra > c.opt.MaxRetryAfter {
					return nil, fmt.Errorf("%w (Retry-After de %s, acima do limite de %s)", fail, ra, c.opt.MaxRetryAfter)
				}
				wait = ra
			}
		}
		if err := c.sleep(ctx, wait); err != nil {
			return nil, err
		}
	}
}

func (c *Client) once(ctx context.Context, rawURL string, header http.Header) (*Response, error) {
	ctx, cancel := context.WithTimeout(ctx, c.opt.Timeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return nil, err
	}
	for k, vs := range header {
		for _, v := range vs {
			req.Header.Add(k, v)
		}
	}
	req.Header.Set("User-Agent", c.opt.UserAgent)
	if req.Header.Get("Accept") == "" {
		req.Header.Set("Accept", "*/*")
	}
	resp, err := c.hc.Do(req)
	if err != nil {
		return nil, err
	}
	defer func() { _ = resp.Body.Close() }()
	body, err := io.ReadAll(io.LimitReader(resp.Body, c.opt.MaxBodyBytes+1))
	if err != nil {
		return nil, err
	}
	if int64(len(body)) > c.opt.MaxBodyBytes {
		return nil, fmt.Errorf("%w: mais de %d bytes em %s", errTooLarge, c.opt.MaxBodyBytes, rawURL)
	}
	return &Response{URL: resp.Request.URL.String(), Status: resp.StatusCode, Header: resp.Header, Body: body}, nil
}

// wait reserva o próximo intervalo livre do host e dorme até lá.
func (c *Client) wait(ctx context.Context, host string) error {
	c.mu.Lock()
	now := c.now()
	at := c.next[host]
	if at.Before(now) {
		at = now
	}
	gap := c.opt.MinInterval
	if d := c.delay[host]; d > gap {
		gap = d
	}
	c.next[host] = at.Add(gap)
	c.mu.Unlock()
	return c.sleep(ctx, at.Sub(now))
}

func (c *Client) record(d time.Duration, retry bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.stats.Requests++
	if retry {
		c.stats.Retries++
	}
	c.stats.Latencies = append(c.stats.Latencies, d)
}

// Stats devolve uma cópia das estatísticas acumuladas pelo cliente.
func (c *Client) Stats() Stats {
	c.mu.Lock()
	defer c.mu.Unlock()
	s := c.stats
	s.Latencies = slices.Clone(c.stats.Latencies)
	return s
}

func retryable(err error, resp *Response) bool {
	if err != nil {
		// Um certificado inválido, ou um redirect para um caminho que o robots.txt
		// proíbe, não se resolve a repetir.
		var certErr *tls.CertificateVerificationError
		return !errors.Is(err, errTooLarge) && !errors.Is(err, ErrDisallowed) && !errors.As(err, &certErr)
	}
	return resp.Status == http.StatusTooManyRequests || resp.Status >= 500
}

// retryAfter lê o Retry-After em segundos ou como data HTTP (RFC 9110 §10.2.3).
func retryAfter(h http.Header, now time.Time) (time.Duration, bool) {
	v := strings.TrimSpace(h.Get("Retry-After"))
	if v == "" {
		return 0, false
	}
	if s, err := strconv.Atoi(v); err == nil && s >= 0 {
		return time.Duration(s) * time.Second, true
	}
	if t, err := http.ParseTime(v); err == nil {
		return max(t.Sub(now), 0), true
	}
	return 0, false
}

func sleepCtx(ctx context.Context, d time.Duration) error {
	if d <= 0 {
		return ctx.Err()
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

// Stats são os números de um cliente para a tabela runs.
type Stats struct {
	Requests  int // tentativas feitas, incluindo retries, robots.txt e saltos de redirect
	Retries   int
	Latencies []time.Duration
}

// Percentile devolve o percentil p (0–100) das latências, pelo método
// nearest-rank. Sem pedidos, devolve 0.
func (s Stats) Percentile(p float64) time.Duration {
	if len(s.Latencies) == 0 {
		return 0
	}
	l := slices.Clone(s.Latencies)
	slices.Sort(l)
	rank := int(math.Ceil(p / 100 * float64(len(l))))
	rank = min(max(rank, 1), len(l))
	return l[rank-1]
}
