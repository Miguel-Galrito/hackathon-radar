package tecnico

import (
	"context"
	"encoding/json"
	"encoding/xml"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const sourceName = "tecnico"

// lookback: o feed vem ordenado pela data de início, por isso um evento de
// vários dias que já começou aparece depois dos futuros. Só se para de paginar
// quando a página chega a eventos que começaram há mais do que isto.
const lookback = 7 * 24 * time.Hour

var lisbon = mustLoadLocation("Europe/Lisbon")

func mustLoadLocation(name string) *time.Location {
	loc, err := time.LoadLocation(name)
	if err != nil {
		panic(fmt.Sprintf("tecnico: fuso %s: %v", name, err))
	}
	return loc
}

// Source lê o RSS de eventos do Técnico.
type Source struct {
	FeedURL  string // https://tecnico.ulisboa.pt/pt/eventos/feed/
	MaxPages int
	Now      func() time.Time
}

// New devolve a fonte com o URL real.
func New() *Source {
	return &Source{FeedURL: "https://tecnico.ulisboa.pt/pt/eventos/feed/", MaxPages: 5, Now: time.Now}
}

func init() { sources.Register(New()) }

// Name devolve o nome curto da fonte.
func (s *Source) Name() string { return sourceName }

// AllowEmpty: o feed é a agenda inteira do Técnico e só de vez em quando tem
// um hackathon (o TecStorm, uma vez por ano), por isso 0 itens depois do
// filtro é normal. Um feed sem itens nenhuns é tratado como erro no List.
func (s *Source) AllowEmpty() bool { return true }

type rss struct {
	Items []rssItem `xml:"channel>item"`
}

type rssItem struct {
	Title      string   `xml:"title"`
	Link       string   `xml:"link"`
	PubDate    string   `xml:"pubDate"`
	GUID       string   `xml:"guid"`
	Categories []string `xml:"category"`
	Content    string   `xml:"http://purl.org/rss/1.0/modules/content/ encoded"`
}

// item é o Body: os campos lidos de um item do RSS. Fica de fora o dc:creator
// (o utilizador do backoffice que publicou) e o HTML com as imagens.
type item struct {
	ID         string            `json:"id"` // id do post no WordPress (?p=)
	Title      string            `json:"title"`
	Link       string            `json:"link"`
	Date       string            `json:"date"` // pubDate = dia do evento, AAAA-MM-DD
	Categories []string          `json:"categories"`
	Fields     map[string]string `json:"fields,omitempty"`    // cabeçalho "Data:", "Hora:", "Local:"…
	MoreInfo   []string          `json:"more_info,omitempty"` // links de "Mais informações"
	Text       string            `json:"text"`                // conteúdo em texto simples
}

// List percorre as páginas do feed até chegar a eventos passados e devolve os
// futuros que parecem hackathons.
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	now := s.Now()
	today := model.Date(now.In(lisbon))
	stopBefore := model.Date(now.In(lisbon).Add(-lookback))
	var out []sources.Raw
	seen, past, dropped := 0, 0, 0
	for n := 1; ; n++ {
		if n > s.MaxPages {
			slog.Warn("limite de páginas atingido", "source", sourceName, "max_pages", s.MaxPages)
			break
		}
		pageURL := s.FeedURL
		if n > 1 {
			pageURL += "?paged=" + strconv.Itoa(n)
		}
		resp, err := c.Get(ctx, pageURL, http.Header{"Accept": {"application/rss+xml, application/xml"}})
		var se *httpx.StatusError
		if n > 1 && errors.As(err, &se) && se.Status == http.StatusNotFound {
			break // o WordPress dá 404 depois da última página
		}
		if err != nil {
			return nil, fmt.Errorf("%s: página %d: %w", sourceName, n, err)
		}
		var feed rss
		if err := xml.Unmarshal(resp.Body, &feed); err != nil {
			return nil, fmt.Errorf("%s: RSS inválido na página %d: %w", sourceName, n, err)
		}
		if len(feed.Items) == 0 {
			break
		}
		oldest := ""
		for _, ri := range feed.Items {
			seen++
			it, err := parseItem(ri)
			if err != nil {
				return nil, err
			}
			if oldest == "" || it.Date < oldest {
				oldest = it.Date
			}
			if lastDay(it) < today {
				past++
				continue
			}
			if !extract.LooksLikeHackathon(append([]string{it.Title, it.Text}, it.Categories...)...) {
				dropped++
				continue
			}
			body, err := json.Marshal(it)
			if err != nil {
				return nil, fmt.Errorf("%s %s: %w", sourceName, it.ID, err)
			}
			out = append(out, sources.Raw{SourceID: it.ID, URL: it.Link, Body: body})
		}
		if oldest < stopBefore {
			break
		}
	}
	if seen == 0 {
		return nil, fmt.Errorf("%s: o feed não tem itens", sourceName)
	}
	slog.Info("filtro de hackathons", "source", sourceName, "vistos", seen,
		"passados", past, "fora_do_filtro", dropped, "ficaram", len(out))
	return out, nil
}

var (
	rePostID     = regexp.MustCompile(`[?&]p=(\d+)`)
	reParagraph  = regexp.MustCompile(`(?s)<p[^>]*>(.*?)</p>`)
	reBreak      = regexp.MustCompile(`(?i)<br\s*/?>`)
	reField      = regexp.MustCompile(`^([\p{L} ]{2,40}?)\s*:\s*(.*)$`)
	reHref       = regexp.MustCompile(`href="([^"]+)"`)
	reDateRange  = regexp.MustCompile(`(?i)^de\s+(\d{1,2})(?:\s+de\s+(\p{L}+))?\s+a\s+(\d{1,2})\s+de\s+(\p{L}+)(?:\s+de\s+(\d{4}))?`)
	reSoldOutTag = regexp.MustCompile(`(?i)\s*\[esgotado\]\s*$`)
)

// parseItem lê um item do RSS. O pubDate é a data do evento.
func parseItem(ri rssItem) (item, error) {
	it := item{
		Title:      strings.TrimSpace(ri.Title),
		Link:       strings.TrimSpace(ri.Link),
		Categories: ri.Categories,
		Text:       extract.Text(ri.Content),
	}
	if m := rePostID.FindStringSubmatch(ri.GUID); m != nil {
		it.ID = m[1]
	} else {
		it.ID = it.Link
	}
	t, err := time.Parse(time.RFC1123Z, strings.TrimSpace(ri.PubDate))
	if err != nil {
		return item{}, fmt.Errorf("%s %s: pubDate %q: %w", sourceName, it.ID, ri.PubDate, err)
	}
	// O tema grava a data do evento à meia-noite UTC: é um dia, não um instante.
	it.Date = model.Date(t.UTC())
	it.Fields, it.MoreInfo = headerFields(ri.Content)
	return it, nil
}

// headerFields lê o parágrafo de cabeçalho ("Data: … / Hora: … / Local: …")
// com que o Técnico abre cada evento.
func headerFields(content string) (map[string]string, []string) {
	for _, m := range reParagraph.FindAllStringSubmatch(content, -1) {
		if !strings.HasPrefix(extract.Text(m[1]), "Data") {
			continue
		}
		fields := map[string]string{}
		var links []string
		for _, line := range reBreak.Split(m[1], -1) {
			f := reField.FindStringSubmatch(extract.Text(line))
			if f == nil {
				continue
			}
			key := strings.ToLower(strings.Join(strings.Fields(f[1]), " "))
			fields[key] = f[2]
			if strings.HasPrefix(key, "mais informações") {
				for _, h := range reHref.FindAllStringSubmatch(line, -1) {
					links = append(links, h[1])
				}
			}
		}
		return fields, links
	}
	return nil, nil
}

// lastDay é o último dia do evento: o fim do intervalo "De X a Y de mês", se
// o houver, senão o dia do pubDate.
func lastDay(it item) string {
	if end := endDate(it); end != "" {
		return end
	}
	return it.Date
}

var months = map[string]time.Month{
	"janeiro": time.January, "fevereiro": time.February, "março": time.March, "marco": time.March,
	"abril": time.April, "maio": time.May, "junho": time.June, "julho": time.July,
	"agosto": time.August, "setembro": time.September, "outubro": time.October,
	"novembro": time.November, "dezembro": time.December,
}

// endDate lê o fim de "Data: De 16 a 18 de abril" (ou "De 30 de abril a 2 de
// maio de 2027"). O ano, se faltar, é o do início, mais um se o mês do fim
// for anterior ao do início. Devolve "" se o campo não for um intervalo.
func endDate(it item) string {
	m := reDateRange.FindStringSubmatch(strings.TrimSpace(it.Fields["data"]))
	if m == nil {
		return ""
	}
	start, err := time.Parse("2006-01-02", it.Date)
	if err != nil {
		return ""
	}
	month, ok := months[strings.ToLower(m[4])]
	if !ok {
		return ""
	}
	day, _ := strconv.Atoi(m[3])
	year := start.Year()
	if m[5] != "" {
		year, _ = strconv.Atoi(m[5])
	} else if month < start.Month() {
		year++
	}
	end := time.Date(year, month, day, 0, 0, 0, 0, time.UTC)
	if end.Day() != day || end.Before(start) {
		return "" // dia impossível ou fim antes do início: não se inventa
	}
	return model.Date(end)
}

// Normalize transforma um item num hackathon. Não usa rede.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var it item
	if err := json.Unmarshal(r.Body, &it); err != nil {
		return model.Hackathon{}, fmt.Errorf("%s %s: JSON inválido: %w", sourceName, r.SourceID, err)
	}
	h := model.Hackathon{
		Source:   sourceName,
		SourceID: it.ID,
		Kind:     model.KindHackathon,
		Name:     reSoldOutTag.ReplaceAllString(it.Title, ""),
		URL:      it.Link,
		StartsAt: it.Date,
		EndsAt:   endDate(it),
		Location: strings.TrimSpace(it.Fields["local"]),
	}
	if reSoldOutTag.MatchString(it.Title) {
		h.SourceStatus = "esgotado"
	}
	h.Format = format(h.Location)
	return h, nil
}

// format: o campo "Local" com uma morada quer dizer presencial; um local que
// diga online/Zoom/webinar quer dizer remoto. Sem "Local", a fonte não diz.
func format(local string) model.Format {
	l := strings.ToLower(local)
	switch {
	case l == "":
		return model.FormatUnknown
	case strings.Contains(l, "online"), strings.Contains(l, "zoom"), strings.Contains(l, "webinar"):
		return model.FormatRemote
	}
	return model.FormatInPerson
}
