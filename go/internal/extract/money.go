package extract

import (
	"math"
	"regexp"
	"strconv"
	"strings"
)

var (
	reAmount = regexp.MustCompile(`(?i)(\d[\d.,'\s\x{00a0}\x{202f}]*\d|\d)(\s*(?:k|m|mn|mil|thousand|million|milhões|milhão)\b)?`)
	reCode   = regexp.MustCompile(`(?i)\b(USD|EUR|GBP|INR|CHF|CAD|AUD|SGD|BRL|JPY|PLN|SEK|NOK|DKK|NGN|KES|ZAR)\b`)
)

// symbols: os de vários caracteres primeiro, para "US$" não virar só "$".
var symbols = []struct{ sym, code string }{
	{"US$", "USD"}, {"R$", "BRL"}, {"C$", "CAD"}, {"A$", "AUD"}, {"S$", "SGD"},
	{"$", "USD"}, {"€", "EUR"}, {"£", "GBP"}, {"₹", "INR"}, {"Rs.", "INR"}, {"Rs ", "INR"},
}

// Money lê o primeiro valor de s: devolve o montante em unidades inteiras e
// a moeda ISO 4217 ("" se não houver símbolo nem código). ok é falso se não
// houver número. Aceita separadores de milhares com vírgula, ponto, espaço ou
// apóstrofo, o formato indiano ("1,00,000") e os sufixos k/M/mil/million.
//
// "Mil" é lido como milhar (português), não como milhão.
func Money(s string) (amount int64, currency string, ok bool) {
	s = Text(s)
	if m := reCode.FindString(s); m != "" {
		currency = strings.ToUpper(m)
	} else {
		for _, sy := range symbols {
			if strings.Contains(s, sy.sym) {
				currency = sy.code
				break
			}
		}
	}
	m := reAmount.FindStringSubmatch(s)
	if m == nil {
		return 0, currency, false
	}
	v, ok := parseNumber(m[1])
	if !ok {
		return 0, currency, false
	}
	switch strings.ToLower(strings.TrimSpace(m[2])) {
	case "k", "mil", "thousand":
		v *= 1e3
	case "m", "mn", "million", "milhões", "milhão":
		v *= 1e6
	}
	return int64(math.Round(v)), currency, true
}

// parseNumber decide se o último separador é decimal (1 ou 2 dígitos depois
// dele) ou de milhares (3 dígitos), e remove os outros.
func parseNumber(s string) (float64, bool) {
	s = strings.Map(func(r rune) rune {
		switch r {
		case ' ', ' ', ' ', '\'', '\t', '\n':
			return -1
		}
		return r
	}, s)
	last := strings.LastIndexAny(s, ".,")
	if last >= 0 && len(s)-last-1 != 3 {
		intPart := strings.NewReplacer(".", "", ",", "").Replace(s[:last])
		v, err := strconv.ParseFloat(intPart+"."+s[last+1:], 64)
		return v, err == nil
	}
	v, err := strconv.ParseFloat(strings.NewReplacer(".", "", ",", "").Replace(s), 64)
	return v, err == nil
}

var hackathonTerms = []string{
	"hackathon", "hackaton", "hack-a-thon", "hackfest", "hackday", "hack day",
	"hacknight", "hack night", "hacking", "datathon", "ideathon", "buildathon",
	"makeathon", "codefest", "game jam", "gamejam", "maratona de programação",
	"maratona de programacao", "desafio de programação",
}

// LooksLikeHackathon é o filtro por regras para as fontes ruidosas (pesquisas
// no Luma, Meetup, Eventbrite, Unstop…): verdadeiro se algum dos textos
// (nome, descrição, etiquetas) tiver um termo de hackathon, em PT ou EN.
// O 1.º texto é o nome do evento: nele contam também "hack"/"hacks" como palavra
// e as palavras acabadas em "-thon" (D69). Na Fase 3 entra o classificador com
// LLM; isto é a base para o medir.
func LooksLikeHackathon(texts ...string) bool {
	if len(texts) > 0 && nameLooksLikeHackathon(texts[0]) {
		return true
	}
	for _, t := range texts {
		l := strings.ToLower(t)
		for _, term := range hackathonTerms {
			if strings.Contains(l, term) {
				return true
			}
		}
	}
	return false
}

// reHackWord apanha "hack" ou "hacks" como palavra ("Mango Hacks", "Open Hack"),
// não "hacker", "hacked" nem "hackney".
var reHackWord = regexp.MustCompile(`(?i)\bhacks?\b`)

// reWord parte um nome em palavras, com os hífens dentro ("Build-a-Thon").
var reWord = regexp.MustCompile(`[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*`)

// thonStop são palavras acabadas em "-thon" que não são eventos de construir.
var thonStop = map[string]bool{"marathon": true, "marathons": true, "telethon": true, "telethons": true}

// nameLooksLikeHackathon são as regras que só valem no nome (D69). Na descrição
// davam falsos positivos ("life hacks", "Everybody's Getting Hacked", "Python"),
// e nos 139 rejeitados da D63 não apanhavam nenhum hackathon a mais [M].
func nameLooksLikeHackathon(name string) bool {
	if reHackWord.MatchString(name) {
		return true
	}
	for _, w := range reWord.FindAllString(strings.ToLower(name), -1) {
		w = strings.ReplaceAll(w, "-", "")
		if len(w) <= 5 || strings.HasSuffix(w, "python") || thonStop[w] {
			continue
		}
		if strings.HasSuffix(w, "thon") || strings.HasSuffix(w, "thons") {
			return true
		}
	}
	return false
}

// usdStablecoins são as stablecoins de dólar que contam como USD 1:1 (decisão do
// Miguel, 13/12/2026, D62). Os outros tokens (ETH, SOL…) continuam de fora.
var usdStablecoins = map[string]bool{
	"USDC": true, "USDT": true, "USDG": true, "DAI": true, "PYUSD": true, "FDUSD": true,
}

// CurrencyCode normaliza um código de moeda: maiúsculas, sem espaços, e as
// stablecoins de dólar passam a "USD".
func CurrencyCode(code string) string {
	c := strings.ToUpper(strings.TrimSpace(code))
	if usdStablecoins[c] {
		return "USD"
	}
	return c
}
