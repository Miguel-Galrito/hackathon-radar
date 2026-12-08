package httpx

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"slices"
	"strconv"
	"strings"
	"time"
)

// ErrDisallowed: o robots.txt do host proíbe o caminho pedido.
var ErrDisallowed = errors.New("proibido pelo robots.txt")

type robotsRule struct {
	allow   bool
	pattern string
}

type robotsRules struct {
	rules       []robotsRule
	disallowAll bool
	reason      string // porque é que se proíbe tudo (robots inacessível)
	crawlDelay  time.Duration
}

// parseRobots lê um robots.txt e fica com as regras do grupo do token (ou,
// se não houver, as do grupo "*"). Grupos repetidos para o mesmo agente
// juntam-se, como manda a RFC 9309 §2.2.1.
func parseRobots(body []byte, token string) *robotsRules {
	type group struct {
		agents []string
		rules  []robotsRule
		delay  time.Duration
	}
	var groups []*group
	var cur *group
	lastWasAgent := false
	text := strings.TrimPrefix(string(body), "FEFF")
	for _, line := range strings.Split(text, "\n") {
		if i := strings.IndexByte(line, '#'); i >= 0 {
			line = line[:i]
		}
		key, val, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		key = strings.ToLower(strings.TrimSpace(key))
		val = strings.TrimSpace(val)
		switch key {
		case "user-agent":
			if cur == nil || !lastWasAgent {
				cur = &group{}
				groups = append(groups, cur)
			}
			if val != "" {
				cur.agents = append(cur.agents, strings.ToLower(val))
			}
			lastWasAgent = true
		case "allow", "disallow":
			lastWasAgent = false
			if cur != nil && val != "" { // "Disallow:" vazio não proíbe nada
				cur.rules = append(cur.rules, robotsRule{allow: key == "allow", pattern: val})
			}
		case "crawl-delay":
			lastWasAgent = false
			if s, err := strconv.ParseFloat(val, 64); cur != nil && err == nil && s > 0 {
				cur.delay = time.Duration(s * float64(time.Second))
			}
		}
	}
	pick := func(agent string) *robotsRules {
		var r *robotsRules
		for _, g := range groups {
			if !slices.Contains(g.agents, agent) {
				continue
			}
			if r == nil {
				r = &robotsRules{}
			}
			r.rules = append(r.rules, g.rules...)
			r.crawlDelay = max(r.crawlDelay, g.delay)
		}
		return r
	}
	if r := pick(token); r != nil {
		return r
	}
	if r := pick("*"); r != nil {
		return r
	}
	return &robotsRules{}
}

// allowed aplica a regra mais específica (o padrão mais comprido); em caso de
// empate, ganha o Allow (RFC 9309 §2.2.2).
func (r *robotsRules) allowed(path string) bool {
	if r.disallowAll {
		return false
	}
	best, allow := -1, true
	for _, rule := range r.rules {
		if !robotsMatch(rule.pattern, path) {
			continue
		}
		if n := len(rule.pattern); n > best || (n == best && rule.allow) {
			best, allow = n, rule.allow
		}
	}
	return allow
}

// robotsMatch compara um padrão do robots.txt (com * e $) com caminho+query.
func robotsMatch(pattern, path string) bool {
	anchored := strings.HasSuffix(pattern, "$")
	pattern = strings.TrimSuffix(pattern, "$")
	parts := strings.Split(pattern, "*")
	if !strings.HasPrefix(path, parts[0]) {
		return false
	}
	pos := len(parts[0])
	for i := 1; i < len(parts); i++ {
		p := parts[i]
		if anchored && i == len(parts)-1 {
			return len(path)-len(p) >= pos && strings.HasSuffix(path, p)
		}
		idx := strings.Index(path[pos:], p)
		if idx < 0 {
			return false
		}
		pos += idx + len(p)
	}
	return !anchored || pos == len(path)
}

func (c *Client) checkRobots(ctx context.Context, u *url.URL) error {
	key := u.Scheme + "://" + u.Host
	c.mu.Lock()
	r, ok := c.robots[key]
	c.mu.Unlock()
	if !ok {
		var err error
		if r, err = c.fetchRobots(ctx, key); err != nil {
			return err
		}
		c.mu.Lock()
		c.robots[key] = r
		if r.crawlDelay > 0 {
			c.delay[u.Host] = r.crawlDelay
		}
		c.mu.Unlock()
	}
	p := u.EscapedPath()
	if p == "" {
		p = "/"
	}
	if p == "/robots.txt" {
		return nil
	}
	if u.RawQuery != "" {
		p += "?" + u.RawQuery
	}
	if !r.allowed(p) {
		if r.reason != "" {
			return fmt.Errorf("%w: %s (%s)", ErrDisallowed, u.Redacted(), r.reason)
		}
		return fmt.Errorf("%w: %s", ErrDisallowed, u.Redacted())
	}
	return nil
}

// fetchRobots segue a RFC 9309 §2.3.1: 2xx → regras; 4xx → sem restrições;
// 429, 5xx ou erro de rede → tudo proibido. Só devolve erro se o contexto
// acabar (nesse caso não se guarda nada em cache).
func (c *Client) fetchRobots(ctx context.Context, base string) (*robotsRules, error) {
	u, err := url.Parse(base + "/robots.txt")
	if err != nil {
		return nil, err
	}
	resp, err := c.do(ctx, u, http.Header{"Accept": {"text/plain"}})
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	var se *StatusError
	switch {
	case err == nil:
		return parseRobots(resp.Body, robotsToken), nil
	case errors.As(err, &se) && se.Status >= 400 && se.Status < 500 && se.Status != http.StatusTooManyRequests:
		return &robotsRules{}, nil
	default:
		return &robotsRules{disallowAll: true, reason: fmt.Sprintf("robots.txt inacessível: %v", err)}, nil
	}
}
