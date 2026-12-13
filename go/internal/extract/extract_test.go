package extract

import (
	"encoding/json"
	"testing"
)

func TestJSONLD(t *testing.T) {
	doc := []byte(`<html><head>
<script type="application/ld+json">{"@type":"Event","name":"A &amp; B"}</script>
<script type="Application/LD+JSON">[{"@type":"Event","name":"C"},{"@type":"Place"}]</script>
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"Event","name":"D"}]}</script>
<script type="application/ld+json">{inválido</script>
<script>var x = {"@type":"Event"};</script>
</head></html>`)
	nodes, err := JSONLD(doc)
	if err == nil {
		t.Error("esperava erro pelo bloco inválido")
	}
	var names []string
	for _, n := range nodes {
		var v struct{ Name string }
		if e := json.Unmarshal(n, &v); e != nil {
			t.Fatal(e)
		}
		names = append(names, v.Name)
	}
	// O conteúdo de <script> não é HTML: "&amp;" fica tal e qual.
	want := []string{"A &amp; B", "C", "", "D"}
	if len(names) != len(want) {
		t.Fatalf("nós = %q, want %q", names, want)
	}
	for i := range want {
		if names[i] != want[i] {
			t.Errorf("nó %d = %q, want %q", i, names[i], want[i])
		}
	}
}

func TestScriptText(t *testing.T) {
	doc := []byte(`<script id="__NEXT_DATA__" type="application/json">{"props":{"x":1}}</script>
<script data-page="app" type="application/json">{"component":"Events"}</script>`)
	if s, ok := ScriptText(doc, "id", "__NEXT_DATA__"); !ok || s != `{"props":{"x":1}}` {
		t.Errorf("__NEXT_DATA__ = %q, %v", s, ok)
	}
	if s, ok := ScriptText(doc, "data-page", "app"); !ok || s != `{"component":"Events"}` {
		t.Errorf("Inertia = %q, %v", s, ok)
	}
	if _, ok := ScriptText(doc, "id", "nada"); ok {
		t.Error("não devia encontrar")
	}
}

func TestText(t *testing.T) {
	got := Text(`<p>Prize&nbsp;<span>$</span>120,000</p><script>x()</script><style>p{}</style> <b>total</b>`)
	if got != "Prize $ 120,000 total" {
		t.Errorf("Text = %q", got)
	}
}

func TestMoney(t *testing.T) {
	tests := []struct {
		in       string
		amount   int64
		currency string
		ok       bool
	}{
		{"$1,620", 1620, "USD", true},
		{"€25 000", 25000, "EUR", true},
		{"₹1,00,000", 100000, "INR", true},
		{"<span>$</span>120,000", 120000, "USD", true},
		{"USD 5000 in prizes", 5000, "USD", true},
		{"$50k", 50000, "USD", true},
		{"$1.5M", 1500000, "USD", true},
		{"25 mil euros", 25000, "", true},
		{"1.000.000 €", 1000000, "EUR", true},
		{"$1,234.56", 1235, "USD", true},
		{"Prémios por anunciar", 0, "", false},
		{"Rs. 50,000", 50000, "INR", true},
	}
	for _, tt := range tests {
		amount, currency, ok := Money(tt.in)
		if amount != tt.amount || currency != tt.currency || ok != tt.ok {
			t.Errorf("Money(%q) = %d %q %v; want %d %q %v", tt.in, amount, currency, ok, tt.amount, tt.currency, tt.ok)
		}
	}
}

func TestLooksLikeHackathon(t *testing.T) {
	tests := []struct {
		texts []string
		want  bool
	}{
		{[]string{"AI Hackday Lisbon"}, true},
		{[]string{"TecStorm'27", "A maior maratona de programação"}, true},
		{[]string{"AI Hacking Lisbon"}, true},
		{[]string{"Global Game Jam Lisboa"}, true},
		{[]string{"Java training Re-Exam"}, false},
		{[]string{"Lisbon Tech Networking"}, false},
		// D69: só no nome, "hack"/"hacks" como palavra e o sufixo "-thon".
		{[]string{"Mango Hacks"}, true},
		{[]string{"Open Hack December 16th"}, true},
		{[]string{"Hack Michigan"}, true},
		{[]string{"Scetathon 2.0"}, true},
		{[]string{"Arcangel AI: $1,000,000 IP-A-THON"}, true},
		{[]string{"Vibe Coding Build-a-Thon"}, true},
		{[]string{"Ewha Medical Ralphthon"}, true},
		{[]string{"Everybody's Getting Hacked"}, false},
		{[]string{"Hackers Meetup"}, false},
		{[]string{"Python Lisbon Meetup"}, false},
		{[]string{"Lisbon Marathon Expo"}, false},
		// Na descrição, as regras novas não contam.
		{[]string{"Productivity Night", "ten life hacks for busy founders"}, false},
		{[]string{"Data Night", "bring your Python notebook"}, false},
	}
	for _, tt := range tests {
		if got := LooksLikeHackathon(tt.texts...); got != tt.want {
			t.Errorf("LooksLikeHackathon(%q) = %v", tt.texts, got)
		}
	}
}

func TestCurrencyCode(t *testing.T) {
	for in, want := range map[string]string{
		"usd": "USD", " USDC ": "USD", "USDT": "USD", "USDG": "USD", "DAI": "USD",
		"EUR": "EUR", "ETH": "ETH", "Other": "OTHER", "": "",
	} {
		if got := CurrencyCode(in); got != want {
			t.Errorf("CurrencyCode(%q) = %q, quero %q", in, got, want)
		}
	}
}
