// Package extract tem as ajudas comuns aos adaptadores:
//   - tirar JSON de dentro do HTML (JSON-LD, __NEXT_DATA__, Inertia);
//   - converter HTML em texto;
//   - ler valores de prémios ("€25 000", "$1,620", "₹1,00,000");
//   - o filtro "isto parece um hackathon?".
//
// Assim nenhum adaptador escreve o seu próprio parser destas coisas.
package extract

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"golang.org/x/net/html"
)

// scripts devolve o conteúdo dos <script> cujos atributos passam em keep.
func scripts(doc []byte, keep func(attrs map[string]string) bool) []string {
	z := html.NewTokenizer(bytes.NewReader(doc))
	var out []string
	for {
		switch z.Next() {
		case html.ErrorToken:
			return out
		case html.StartTagToken:
			name, hasAttr := z.TagName()
			if string(name) != "script" {
				continue
			}
			attrs := map[string]string{}
			for hasAttr {
				var k, v []byte
				k, v, hasAttr = z.TagAttr()
				attrs[strings.ToLower(string(k))] = string(v)
			}
			if !keep(attrs) {
				continue
			}
			if z.Next() == html.TextToken {
				out = append(out, string(z.Text()))
			} else {
				out = append(out, "")
			}
		}
	}
}

// ScriptText devolve o texto do primeiro <script> com o atributo attr igual a
// value. Exemplos: ("id", "__NEXT_DATA__") e ("data-page", "app") no Inertia.
func ScriptText(doc []byte, attr, value string) (string, bool) {
	s := scripts(doc, func(a map[string]string) bool {
		v, ok := a[strings.ToLower(attr)]
		return ok && v == value
	})
	if len(s) == 0 {
		return "", false
	}
	return s[0], true
}

// JSONLD devolve os nós JSON-LD da página, já achatados: os arrays de topo e
// os "@graph" dão um elemento por nó. Os blocos inválidos são ignorados, mas
// contam para o erro devolvido (que vem junto com os nós válidos).
func JSONLD(doc []byte) ([]json.RawMessage, error) {
	blocks := scripts(doc, func(a map[string]string) bool {
		return strings.EqualFold(strings.TrimSpace(a["type"]), "application/ld+json")
	})
	var nodes []json.RawMessage
	var errs []error
	for i, b := range blocks {
		b = strings.TrimSpace(b)
		if b == "" {
			continue
		}
		got, err := flatten(json.RawMessage(b))
		if err != nil {
			errs = append(errs, fmt.Errorf("bloco JSON-LD %d: %w", i, err))
			continue
		}
		nodes = append(nodes, got...)
	}
	return nodes, errors.Join(errs...)
}

func flatten(raw json.RawMessage) ([]json.RawMessage, error) {
	var arr []json.RawMessage
	if err := json.Unmarshal(raw, &arr); err == nil {
		var out []json.RawMessage
		for _, el := range arr {
			got, err := flatten(el)
			if err != nil {
				return nil, err
			}
			out = append(out, got...)
		}
		return out, nil
	}
	var obj struct {
		Graph []json.RawMessage `json:"@graph"`
	}
	if err := json.Unmarshal(raw, &obj); err != nil {
		return nil, err
	}
	if len(obj.Graph) > 0 {
		return flatten(mustMarshal(obj.Graph))
	}
	return []json.RawMessage{raw}, nil
}

func mustMarshal(v any) json.RawMessage {
	b, err := json.Marshal(v)
	if err != nil {
		panic(err) // só se chama com valores que vieram de json.Unmarshal
	}
	return b
}

// Text tira as tags HTML, descodifica as entidades e junta os espaços.
// O conteúdo de <script> e <style> é ignorado.
func Text(s string) string {
	z := html.NewTokenizer(strings.NewReader(s))
	var b strings.Builder
	skip := false
	for {
		switch z.Next() {
		case html.ErrorToken:
			return strings.Join(strings.Fields(b.String()), " ")
		case html.TextToken:
			if !skip {
				b.Write(z.Text())
			}
		case html.StartTagToken:
			name, _ := z.TagName()
			skip = string(name) == "script" || string(name) == "style"
			b.WriteByte(' ')
		case html.EndTagToken, html.SelfClosingTagToken:
			skip = false
			b.WriteByte(' ')
		}
	}
}
