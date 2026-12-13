package hackquest

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"math"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/extract"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/sources"
)

const name = "hackquest"

// Source lê a lista de ativos de /hackathons e a página de cada um que ainda
// aceita inscrições.
type Source struct {
	SiteURL  string // por omissão https://www.hackquest.io (o hackquest.io faz 301 para aqui)
	MaxPages int    // teto de páginas da lista de ativos (9 por página)
	Now      func() time.Time
}

// New devolve a fonte com o URL real.
func New() *Source {
	return &Source{SiteURL: "https://www.hackquest.io", MaxPages: 5, Now: time.Now}
}

func init() { sources.Register(New()) }

// AllowEmpty implementa sources.EmptyOK: o HackQuest tem poucos ativos (2 a
// 13/12/2026), e um dia sem nenhum aberto é normal (decisão do Miguel, D62). Se a
// estrutura da página mudar, o parser falha com erro, por isso 0 itens não
// esconde uma página partida.
func (s *Source) AllowEmpty() bool { return true }

// Name implementa sources.Source.
func (s *Source) Name() string { return name }

var htmlHeader = http.Header{"Accept": {"text/html"}}

// siteHackathon é o hackathon tal como o site o serializa no RSC. A lista e a
// página do evento usam os mesmos nomes de campos; só a página tem info.address.
// Só se lê o que é facto: a descrição, as regras, o júri, os membros e os links
// de contacto ficam de fora.
type siteHackathon struct {
	ID            string   `json:"id"`
	Name          string   `json:"name"`
	Alias         string   `json:"alias"`
	Participants  *int     `json:"participants"`
	CurrentStatus []string `json:"currentStatus"`
	TotalRewards  number   `json:"totalRewards"`
	Ecosystem     []struct {
		Type string `json:"type"`
	} `json:"ecosystem"`
	Info struct {
		Host       string   `json:"host"`
		Mode       string   `json:"mode"`
		Address    *string  `json:"address"`
		TeachStack []string `json:"teachStack"`
	} `json:"info"`
	Timeline siteTimeline `json:"timeline"`
	Rewards  []struct {
		Mode         string `json:"mode"`
		Currency     string `json:"currency"`
		TotalRewards number `json:"totalRewards"`
	} `json:"rewards"`
}

type siteTimeline struct {
	TimeZone          string `json:"timeZone"`
	RegistrationOpen  string `json:"registrationOpen"`
	RegistrationClose string `json:"registrationClose"`
	SubmissionOpen    string `json:"submissionOpen"`
	SubmissionClose   string `json:"submissionClose"`
	RewardTime        string `json:"rewardTime"`
}

// number aceita um número JSON ou um número entre aspas: o site dá o
// totalRewards do hackathon como "17000" e o de cada prémio como 11000.
type number string

func (n *number) UnmarshalJSON(b []byte) error {
	s := strings.TrimSpace(string(b))
	if s == "null" {
		*n = ""
		return nil
	}
	if strings.HasPrefix(s, `"`) {
		if err := json.Unmarshal(b, &s); err != nil {
			return err
		}
		s = strings.TrimSpace(s)
	}
	if s != "" {
		if _, err := strconv.ParseFloat(s, 64); err != nil {
			return fmt.Errorf("número inválido %q", s)
		}
	}
	*n = number(s)
	return nil
}

// listPage é a lista "All Hackathon" de /hackathons: total é o número de ativos.
type listPage struct {
	Data  []siteHackathon `json:"data"`
	Total int             `json:"total"`
}

// body é o Raw.Body: só factos, sem os inscritos (crescem todos os dias).
type body struct {
	ID                string   `json:"id"`
	Alias             string   `json:"alias"`
	Name              string   `json:"name"`
	Host              string   `json:"host,omitempty"`
	Mode              string   `json:"mode,omitempty"`
	Address           string   `json:"address,omitempty"`
	Ecosystems        []string `json:"ecosystems,omitempty"`
	TechStack         []string `json:"tech_stack,omitempty"`
	Status            []string `json:"status,omitempty"`
	TimeZone          string   `json:"time_zone,omitempty"`
	RegistrationOpen  string   `json:"registration_open,omitempty"`
	RegistrationClose string   `json:"registration_close,omitempty"`
	SubmissionOpen    string   `json:"submission_open,omitempty"`
	SubmissionClose   string   `json:"submission_close,omitempty"`
	RewardTime        string   `json:"reward_time,omitempty"`
	// TotalRewards é o total que o site mostra: soma tudo, incluindo cripto e
	// prémios que não são dinheiro (créditos, viagens).
	TotalRewards string   `json:"total_rewards,omitempty"`
	Rewards      []reward `json:"rewards,omitempty"`
}

// reward é um prémio (track): a moeda e o montante, sem o nome nem as regras.
type reward struct {
	Mode     string `json:"mode,omitempty"` // RANK (por lugar) ou OTHERS
	Currency string `json:"currency"`       // USD, USDC, USDG, Other…
	Amount   string `json:"amount"`
}

type volatile struct {
	Participants *int `json:"participants,omitempty"`
}

// List lê a lista de ativos, fica com os que ainda aceitam inscrições e junta a
// página de cada um. Uma página que falhe tira só esse hackathon; se falharem
// todas, é erro. Sem nenhum aberto, devolve 0 itens e o run fica ok (AllowEmpty).
func (s *Source) List(ctx context.Context, c *httpx.Client) ([]sources.Raw, error) {
	now := s.Now()
	active, err := s.active(ctx, c)
	if err != nil {
		return nil, err
	}
	var out []sources.Raw
	var errs []error
	picked := 0
	for _, it := range active {
		if !open(it.Timeline, now) {
			continue
		}
		picked++
		d, err := s.detail(ctx, c, it.Alias)
		if err == nil && d.ID != it.ID {
			err = fmt.Errorf("hackquest: %s: a página tem o id %q e a lista %q", it.Alias, d.ID, it.ID)
		}
		if err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			slog.Warn("hackquest: página do hackathon falhou; fica de fora neste run", "alias", it.Alias, "err", err)
			errs = append(errs, err)
			continue
		}
		r, err := s.raw(d)
		if err != nil {
			return nil, err
		}
		out = append(out, r)
	}
	if picked > 0 && len(out) == 0 {
		return nil, fmt.Errorf("hackquest: todas as páginas falharam: %w", errors.Join(errs...))
	}
	return sources.Partial(out, errs)
}

// active lê as páginas da lista de ativos até ter os total (ou até uma página
// sem nada de novo).
func (s *Source) active(ctx context.Context, c *httpx.Client) ([]siteHackathon, error) {
	var all []siteHackathon
	seen := map[string]bool{}
	for page := 1; ; page++ {
		if page > s.MaxPages {
			slog.Warn("hackquest: limite de páginas atingido", "max_pages", s.MaxPages)
			break
		}
		u := s.SiteURL + "/hackathons"
		if page > 1 {
			u += "?page=" + strconv.Itoa(page)
		}
		resp, err := c.Get(ctx, u, htmlHeader)
		if err != nil {
			return nil, fmt.Errorf("hackquest: lista, página %d: %w", page, err)
		}
		lp, err := parseList(resp.Body)
		if err != nil {
			return nil, fmt.Errorf("hackquest: lista, página %d: %w", page, err)
		}
		added := 0
		for _, h := range lp.Data {
			if h.ID == "" || rscText(h.Alias) == "" {
				return nil, fmt.Errorf("hackquest: lista, página %d: hackathon sem id ou alias", page)
			}
			if seen[h.ID] {
				continue
			}
			seen[h.ID] = true
			all = append(all, h)
			added++
		}
		if added == 0 || len(all) >= lp.Total {
			break
		}
	}
	return all, nil
}

// reActive acha a lista "All Hackathon": é a única que o site pagina (page e
// limit). A "Past Hackathon" e os destaques só têm o hackathonPromise.
var reActive = regexp.MustCompile(`"hackathonPromise":"\$@([0-9a-f]+)","page":\d+,"limit":\d+`)

// parseList tira a lista de ativos do RSC de /hackathons. Se a estrutura mudar,
// falha alto em vez de devolver uma lista vazia.
func parseList(html []byte) (listPage, error) {
	stream, err := rscStream(html)
	if err != nil {
		return listPage{}, err
	}
	m := reActive.FindAllStringSubmatch(stream, -1)
	ids := map[string]bool{}
	for _, x := range m {
		ids[x[1]] = true
	}
	if len(ids) != 1 {
		return listPage{}, fmt.Errorf("lista de ativos: %d candidatas no RSC, queria 1 (o site mudou?)", len(ids))
	}
	rows, err := rscRows(stream)
	if err != nil {
		return listPage{}, err
	}
	row, ok := rows[m[0][1]]
	if !ok {
		return listPage{}, fmt.Errorf("lista de ativos: a linha %s não está no RSC", m[0][1])
	}
	var lp listPage
	if err := json.Unmarshal([]byte(row), &lp); err != nil {
		return listPage{}, fmt.Errorf("lista de ativos: %w", err)
	}
	if lp.Data == nil {
		return listPage{}, errors.New("lista de ativos sem data (o site mudou?)")
	}
	return lp, nil
}

func (s *Source) detail(ctx context.Context, c *httpx.Client, alias string) (siteHackathon, error) {
	resp, err := c.Get(ctx, s.pageURL(alias), htmlHeader)
	if err != nil {
		return siteHackathon{}, fmt.Errorf("hackquest: %s: %w", alias, err)
	}
	h, err := parseDetail(resp.Body)
	if err != nil {
		return siteHackathon{}, fmt.Errorf("hackquest: %s: %w", alias, err)
	}
	return h, nil
}

// parseDetail tira o hackathon do RSC da página /hackathons/<alias>: está no
// estado do react-query que a página leva já preenchido (findUniqueHackathon).
func parseDetail(html []byte) (siteHackathon, error) {
	stream, err := rscStream(html)
	if err != nil {
		return siteHackathon{}, err
	}
	const key = `{"findUniqueHackathon":`
	i := strings.Index(stream, key)
	if i < 0 {
		return siteHackathon{}, errors.New("findUniqueHackathon não está no RSC (o site mudou?)")
	}
	var v struct {
		H *siteHackathon `json:"findUniqueHackathon"`
	}
	if err := json.NewDecoder(strings.NewReader(stream[i:])).Decode(&v); err != nil {
		return siteHackathon{}, fmt.Errorf("findUniqueHackathon: %w", err)
	}
	if v.H == nil || v.H.ID == "" {
		return siteHackathon{}, errors.New("findUniqueHackathon vazio")
	}
	return *v.H, nil
}

func (s *Source) pageURL(alias string) string {
	return s.SiteURL + "/hackathons/" + url.PathEscape(rscText(alias))
}

// open: ainda dá para entrar. Conta o fim das inscrições ou, sem ele, o das
// submissões. Sem nenhuma das datas, fica (o site põe-no nos ativos).
func open(tl siteTimeline, now time.Time) bool {
	for _, v := range []string{tl.RegistrationClose, tl.SubmissionClose} {
		if t, ok := parseTime(rscDate(v)); ok {
			return t.After(now)
		}
	}
	return true
}

// raw passa o hackathon da página para o Body (factos) e o Volatile (inscritos).
func (s *Source) raw(h siteHackathon) (sources.Raw, error) {
	b := body{
		ID: h.ID, Alias: rscText(h.Alias), Name: rscText(h.Name),
		Host: rscText(h.Info.Host), Mode: strings.ToUpper(rscText(h.Info.Mode)),
		TimeZone:          rscText(h.Timeline.TimeZone),
		RegistrationOpen:  rscDate(h.Timeline.RegistrationOpen),
		RegistrationClose: rscDate(h.Timeline.RegistrationClose),
		SubmissionOpen:    rscDate(h.Timeline.SubmissionOpen),
		SubmissionClose:   rscDate(h.Timeline.SubmissionClose),
		RewardTime:        rscDate(h.Timeline.RewardTime),
		TotalRewards:      string(h.TotalRewards),
	}
	if b.Name == "" {
		return sources.Raw{}, fmt.Errorf("hackquest: %s: hackathon sem nome", h.ID)
	}
	if h.Info.Address != nil {
		b.Address = rscText(*h.Info.Address)
	}
	for _, e := range h.Ecosystem {
		if t := rscText(e.Type); t != "" {
			b.Ecosystems = append(b.Ecosystems, t)
		}
	}
	for _, t := range h.Info.TeachStack {
		if t = rscText(t); t != "" {
			b.TechStack = append(b.TechStack, t)
		}
	}
	// USER_NOT_REGISTER e afins dizem respeito a quem vê a página, não ao evento.
	for _, st := range h.CurrentStatus {
		if st = rscText(st); st != "" && !strings.HasPrefix(st, "USER_") {
			b.Status = append(b.Status, st)
		}
	}
	for _, r := range h.Rewards {
		b.Rewards = append(b.Rewards, reward{
			Mode: rscText(r.Mode), Currency: rscText(r.Currency), Amount: string(r.TotalRewards),
		})
	}
	raw, err := json.Marshal(b)
	if err != nil {
		return sources.Raw{}, fmt.Errorf("hackquest: %s: %w", h.ID, err)
	}
	r := sources.Raw{SourceID: h.ID, URL: s.pageURL(h.Alias), Body: raw}
	if h.Participants != nil {
		if r.Volatile, err = json.Marshal(volatile{Participants: h.Participants}); err != nil {
			return sources.Raw{}, fmt.Errorf("hackquest: %s: %w", h.ID, err)
		}
	}
	return r, nil
}

// Normalize implementa sources.Source. É pura: só lê r.Body, r.Volatile e r.URL.
func (s *Source) Normalize(r sources.Raw) (model.Hackathon, error) {
	var b body
	if err := json.Unmarshal(r.Body, &b); err != nil {
		return model.Hackathon{}, fmt.Errorf("hackquest: body inválido: %w", err)
	}
	var v volatile
	if len(r.Volatile) > 0 {
		if err := json.Unmarshal(r.Volatile, &v); err != nil {
			return model.Hackathon{}, fmt.Errorf("hackquest: volatile inválido: %w", err)
		}
	}
	h := model.Hackathon{
		Source:       name,
		SourceID:     b.ID,
		Kind:         model.KindHackathon,
		Name:         b.Name,
		URL:          r.URL,
		Format:       format(b.Mode),
		Participants: v.Participants,
		Themes:       themes(b.Ecosystems, b.TechStack),
		SourceStatus: strings.Join(b.Status, ","),
	}
	if b.Host != "" {
		h.Organizers = []string{b.Host}
	}
	if h.Format != model.FormatRemote {
		h.Location = b.Address
	}
	starts := b.SubmissionOpen
	if starts == "" {
		starts = b.RegistrationOpen
	}
	for _, f := range []struct {
		dst      *string
		src, col string
	}{
		{&h.StartsAt, starts, "submission_open"},
		{&h.EndsAt, b.SubmissionClose, "submission_close"},
		{&h.RegistrationDeadline, b.RegistrationClose, "registration_close"},
		{&h.SubmissionDeadline, b.SubmissionClose, "submission_close"},
	} {
		if f.src == "" {
			continue
		}
		t, ok := parseTime(f.src)
		if !ok {
			return model.Hackathon{}, fmt.Errorf("hackquest: %s: %s: data inválida %q", b.ID, f.col, f.src)
		}
		*f.dst = model.Timestamp(t)
	}
	h.PrizeTotal, h.PrizeCurrency = prizeTotal(b.Rewards)
	return h, nil
}

// format: ONLINE e HYBRID foram vistos a 13/12/2026; OFFLINE é a suposição para
// os presenciais. Outro valor fica vazio ("a fonte não diz").
func format(mode string) model.Format {
	switch mode {
	case "ONLINE":
		return model.FormatRemote
	case "HYBRID":
		return model.FormatHybrid
	case "OFFLINE", "IN_PERSON", "ONSITE":
		return model.FormatInPerson
	}
	return model.FormatUnknown
}

// prizeTotal soma os prémios por moeda e só conta dinheiro: fiat (ISO 4217) e as
// stablecoins de dólar (USDC, USDG, USDT…), que contam como USD 1:1 (D62). Os
// outros tokens e "Other" (créditos, viagens) ficam de fora. Com duas moedas com
// valor não se soma nada: não há câmbio no ingest.
func prizeTotal(rs []reward) (*int64, string) {
	sums := map[string]float64{}
	for _, r := range rs {
		code := extract.CurrencyCode(r.Currency)
		if !fiat[code] {
			continue
		}
		v, err := strconv.ParseFloat(r.Amount, 64)
		if err != nil || v <= 0 {
			continue
		}
		sums[code] += v
	}
	if len(sums) != 1 {
		return nil, ""
	}
	for code, v := range sums {
		return model.Ptr(int64(math.Round(v))), code
	}
	return nil, ""
}

// fiat são os códigos ISO 4217 aceites (os do Devfolio e o TWD).
var fiat = map[string]bool{
	"USD": true, "EUR": true, "INR": true, "GBP": true, "CAD": true, "AUD": true,
	"SGD": true, "JPY": true, "CHF": true, "BRL": true, "AED": true, "THB": true,
	"IDR": true, "MYR": true, "PHP": true, "VND": true, "KRW": true, "CNY": true,
	"HKD": true, "NGN": true, "KES": true, "ZAR": true, "PKR": true, "BDT": true,
	"LKR": true, "NPR": true, "TRY": true, "PLN": true, "SEK": true, "NOK": true,
	"DKK": true, "MXN": true, "ARS": true, "NZD": true, "TWD": true,
}

// themes junta os ecossistemas e a stack, sem "All" e sem repetidos.
func themes(lists ...[]string) []string {
	var out []string
	seen := map[string]bool{}
	for _, l := range lists {
		for _, t := range l {
			t = strings.TrimSpace(t)
			k := strings.ToLower(t)
			if t == "" || k == "all" || seen[k] {
				continue
			}
			seen[k] = true
			out = append(out, t)
		}
	}
	return out
}

// rscDate tira o "$D" com que o RSC marca um Date; as datas do HackQuest vêm
// como texto ISO, mas assim não dependem disso.
func rscDate(s string) string {
	s = strings.TrimSpace(s)
	if strings.HasPrefix(s, "$D") {
		return s[2:]
	}
	return rscText(s)
}

// parseTime lê "2027-01-12T15:59:00.000Z" (com ou sem milissegundos).
func parseTime(s string) (time.Time, bool) {
	s = strings.TrimSpace(s)
	if s == "" {
		return time.Time{}, false
	}
	t, err := time.Parse(time.RFC3339Nano, s)
	if err != nil {
		return time.Time{}, false
	}
	return t.UTC(), true
}
