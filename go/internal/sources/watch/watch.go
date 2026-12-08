package watch

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"regexp"
	"sort"
	"strings"

	"golang.org/x/net/html"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "watch"

// Page é uma página vigiada.
type Page struct {
	Key    string // source_id fixo; nunca muda, senão a página conta como nova
	Name   string // nome que aparece no radar
	URL    string // o que se pede
	Link   string // página pública para o link; vazio = URL
	Accept string // cabeçalho Accept; vazio = o do cliente
	// Block tira da resposta o bloco de texto a vigiar.
	Block func(body []byte) (string, error)
}

func (p Page) link() string {
	if p.Link != "" {
		return p.Link
	}
	return p.URL
}

// DefaultPages é a lista fixa de páginas anuais (ver doc.go para os termos de
// cada uma). Para cada página, o bloco é a parte que muda quando abre uma
// edição nova, e só essa.
func DefaultPages() []Page {
	return []Page{
		// TLS por verificar (ver doc.go): sem ver a página, vigiam-se o título
		// e os cabeçalhos, que mudam de edição para edição.
		{Key: "nasa-space-apps", Name: "NASA Space Apps Challenge", URL: "https://www.spaceappschallenge.org/", Block: TitleAndHeadings},
		{Key: "cassini", Name: "CASSINI Hackathons", URL: "https://www.cassini.eu/hackathons/", Block: MainText},
		{Key: "actinspace", Name: "ActInSpace", URL: "https://www.actinspace.org/", Block: MainText},
		{
			Key: "junction", Name: "Junction (Helsínquia)",
			URL: "https://www.hackjunction.com/api/events", Link: "https://www.hackjunction.com/",
			Accept: "application/json", Block: JunctionEvents,
		},
		{Key: "junctionx-lisbon", Name: "JunctionX Lisbon", URL: "https://lisbon.hackjunction.com/news/", Block: MainText},
		// O JSON-LD da HackUPC está desatualizado (datas de 2024); o <title>
		// tem a edição e as datas certas.
		{Key: "hackupc", Name: "HackUPC", URL: "https://hackupc.com/", Block: Title},
	}
}

// Source vigia Pages.
type Source struct {
	Pages []Page
}

// New devolve a fonte com a lista fixa.
func New() *Source { return &Source{Pages: DefaultPages()} }

func init() { sources.Register(New()) }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

// body é o Raw.Body.
type body struct {
	URL  string `json:"url"`
	Text string `json:"text"`
}

// List pede cada página uma vez. Uma página que falhe não trava as outras:
// conta nos erros do run (sources.PartialError). Só é erro se falharem todas.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	var out []sources.Raw
	var errs []error
	for _, p := range s.Pages {
		text, err := fetchBlock(ctx, c, p)
		if err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			slog.Warn("watch: página falhou; continua com as outras", "page", p.Key, "url", p.URL, "err", err)
			errs = append(errs, fmt.Errorf("%s: %w", p.Key, err))
			continue
		}
		b, err := json.Marshal(body{URL: p.URL, Text: text})
		if err != nil {
			return nil, fmt.Errorf("watch: %s: %w", p.Key, err)
		}
		out = append(out, sources.Raw{SourceID: p.Key, URL: p.link(), Body: b})
	}
	if len(out) == 0 && len(s.Pages) > 0 {
		return nil, fmt.Errorf("watch: todas as páginas falharam: %w", errors.Join(errs...))
	}
	return sources.Partial(out, errs)
}

func fetchBlock(ctx context.Context, c *httpx.Client, p Page) (string, error) {
	var h http.Header
	if p.Accept != "" {
		h = http.Header{"Accept": {p.Accept}}
	}
	resp, err := c.Get(ctx, p.URL, h)
	if err != nil {
		return "", err
	}
	text, err := p.Block(resp.Body)
	if err != nil {
		return "", err
	}
	text = Stabilize(text)
	if text == "" {
		return "", errors.New("bloco vazio (a página mudou de estrutura?)")
	}
	return text, nil
}

// Normalize implementa sources.Source. É pura: o nome vem da lista fixa.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var p *Page
	for i := range s.Pages {
		if s.Pages[i].Key == r.SourceID {
			p = &s.Pages[i]
			break
		}
	}
	if p == nil {
		return model.Hackathon{}, fmt.Errorf("watch: página desconhecida %q", r.SourceID)
	}
	var b body
	if err := json.Unmarshal(r.Body, &b); err != nil {
		return model.Hackathon{}, fmt.Errorf("watch: %s: body inválido: %w", p.Key, err)
	}
	if b.Text == "" {
		return model.Hackathon{}, fmt.Errorf("watch: %s: bloco vazio", p.Key)
	}
	return model.Hackathon{
		Source:   name,
		SourceID: p.Key,
		Kind:     model.KindWatch,
		Name:     p.Name,
		URL:      r.URL,
	}, nil
}

// volatile são os pedaços de texto que mudam sem a página mudar a sério.
var volatile = []*regexp.Regexp{
	// emails (podem ser pessoais e não interessam ao bloco)
	regexp.MustCompile(`[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}`),
	// "updated 3 days ago", "posted 2 hours ago"
	regexp.MustCompile(`(?i)\b(?:(?:last\s+)?updated|posted|edited)?\s*\d+\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)\s+ago\b`),
	// "atualizado há 3 dias", "há 2 horas"
	regexp.MustCompile(`(?i)(?:\b(?:atualizado|actualizado|publicado)\s+)?\bh[áa]\s+\d+\s+(?:segundos?|minutos?|horas?|dias?|semanas?|meses?|anos?)\b`),
	// contagens decrescentes: "3 days left", "12 hours remaining"
	regexp.MustCompile(`(?i)\b\d+\s*(?:seconds?|minutes?|hours?|days?|weeks?)\s+(?:left|remaining|to go)\b`),
	regexp.MustCompile(`(?i)\b(?:just now|agora mesmo)\b`),
	// tokens, hashes e ids de sessão
	regexp.MustCompile(`\b[A-Za-z0-9_-]{32,}\b`),
}

// Stabilize tira do bloco o que é volátil e junta os espaços.
func Stabilize(s string) string {
	for _, re := range volatile {
		s = re.ReplaceAllString(s, " ")
	}
	return strings.Join(strings.Fields(s), " ")
}

func parse(b []byte) (*html.Node, error) {
	doc, err := html.Parse(bytes.NewReader(b))
	if err != nil {
		return nil, fmt.Errorf("HTML inválido: %w", err)
	}
	return doc, nil
}

// findAll devolve os elementos com estes nomes, pela ordem do documento.
func findAll(n *html.Node, tags ...string) []*html.Node {
	var out []*html.Node
	var walk func(*html.Node)
	walk = func(n *html.Node) {
		if n.Type == html.ElementNode {
			for _, t := range tags {
				if n.Data == t {
					out = append(out, n)
					return
				}
			}
		}
		for ch := n.FirstChild; ch != nil; ch = ch.NextSibling {
			walk(ch)
		}
	}
	walk(n)
	return out
}

// text dá o texto de um nó com o extract.Text (sem <script> nem <style>).
func text(n *html.Node) (string, error) {
	var buf bytes.Buffer
	if err := html.Render(&buf, n); err != nil {
		return "", err
	}
	return extract.Text(buf.String()), nil
}

// MainText é o texto do <main> (ou do <body>, se não houver <main>).
func MainText(b []byte) (string, error) {
	doc, err := parse(b)
	if err != nil {
		return "", err
	}
	for _, tag := range []string{"main", "body"} {
		if ns := findAll(doc, tag); len(ns) > 0 {
			return text(ns[0])
		}
	}
	return "", errors.New("sem <main> nem <body>")
}

// Title é o texto do <title>.
func Title(b []byte) (string, error) {
	doc, err := parse(b)
	if err != nil {
		return "", err
	}
	ns := findAll(doc, "title")
	if len(ns) == 0 {
		return "", errors.New("sem <title>")
	}
	return text(ns[0])
}

// TitleAndHeadings é o <title> seguido dos <h1>, <h2> e <h3>.
func TitleAndHeadings(b []byte) (string, error) {
	doc, err := parse(b)
	if err != nil {
		return "", err
	}
	var parts []string
	for _, n := range findAll(doc, "title", "h1", "h2", "h3") {
		t, err := text(n)
		if err != nil {
			return "", err
		}
		if t != "" {
			parts = append(parts, t)
		}
	}
	return strings.Join(parts, " | "), nil
}

// JunctionEvents resume /api/events: uma linha por evento, ordenada pelo slug,
// com o nome, o local e as datas. Fica de fora a display_priority (ordem no
// site) e o created_at.
func JunctionEvents(b []byte) (string, error) {
	var evs []struct {
		Name            string  `json:"name"`
		Slug            string  `json:"slug"`
		EventType       *string `json:"event_type"`
		Location        *string `json:"location"`
		StartTime       *string `json:"start_time"`
		EndTime         *string `json:"end_time"`
		ApproximateDate *string `json:"approximate_date"`
		RegStart        *string `json:"registration_start_time"`
		RegEnd          *string `json:"registration_end_time"`
		Visible         *bool   `json:"visible"`
		IsTeaser        bool    `json:"is_teaser"`
	}
	if err := json.Unmarshal(b, &evs); err != nil {
		return "", fmt.Errorf("JSON inválido: %w", err)
	}
	sort.SliceStable(evs, func(i, j int) bool { return evs[i].Slug < evs[j].Slug })
	str := func(p *string) string {
		if p == nil || *p == "" {
			return "-"
		}
		return *p
	}
	var lines []string
	for _, e := range evs {
		if e.Visible != nil && !*e.Visible {
			continue
		}
		lines = append(lines, fmt.Sprintf("%s (%s) | tipo %s | local %s | início %s | fim %s | data aproximada %s | inscrições %s a %s | teaser %t",
			e.Name, e.Slug, str(e.EventType), str(e.Location), str(e.StartTime), str(e.EndTime),
			str(e.ApproximateDate), str(e.RegStart), str(e.RegEnd), e.IsTeaser))
	}
	return strings.Join(lines, " || "), nil
}
