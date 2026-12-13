package hackquest

import (
	"encoding/json"
	"errors"
	"fmt"
	"strconv"
	"strings"
)

const pushPrefix = "self.__next_f.push("

// rscStream junta os pedaços do RSC que o Next.js põe na página, em scripts
// self.__next_f.push([1,"..."]). O [0] é o arranque e o 2 e o 3 (estado de
// formulários e binário) não trazem dados; ficam de fora. Os pedaços partem as
// linhas em sítios arbitrários, por isso só se lê o stream depois de juntar tudo.
func rscStream(html []byte) (string, error) {
	s := string(html)
	var sb strings.Builder
	n := 0
	for {
		i := strings.Index(s, pushPrefix)
		if i < 0 {
			break
		}
		s = s[i+len(pushPrefix):]
		j := strings.Index(s, ")</script>")
		if j < 0 {
			return "", errors.New("self.__next_f.push sem </script>")
		}
		var arr []json.RawMessage
		if err := json.Unmarshal([]byte(s[:j]), &arr); err != nil {
			return "", fmt.Errorf("self.__next_f.push inválido: %w", err)
		}
		s = s[j:]
		if len(arr) < 2 || string(arr[0]) != "1" {
			continue
		}
		var chunk string
		if err := json.Unmarshal(arr[1], &chunk); err != nil {
			return "", fmt.Errorf("pedaço do RSC inválido: %w", err)
		}
		sb.WriteString(chunk)
		n++
	}
	if n == 0 {
		return "", errors.New("a página não tem RSC (self.__next_f)")
	}
	return sb.String(), nil
}

// rscRows parte o stream em linhas "id:valor" e devolve-as por id (hexadecimal).
// As linhas de texto ("id:T<tamanho em hex>,<texto>") têm o tamanho em bytes e
// não acabam em \n: a linha seguinte pode vir logo a seguir ao texto. As outras
// (JSON, I[...], HL[...]) acabam em \n.
func rscRows(stream string) (map[string]string, error) {
	rows := map[string]string{}
	s := stream
	for len(s) > 0 {
		colon := strings.IndexByte(s, ':')
		if colon <= 0 || !isHex(s[:colon]) {
			// Não é o início de uma linha: salta até à próxima.
			nl := strings.IndexByte(s, '\n')
			if nl < 0 {
				break
			}
			s = s[nl+1:]
			continue
		}
		id := s[:colon]
		s = s[colon+1:]
		if strings.HasPrefix(s, "T") {
			comma := strings.IndexByte(s, ',')
			if comma < 0 {
				return nil, fmt.Errorf("linha de texto %s sem tamanho", id)
			}
			n, err := strconv.ParseInt(s[1:comma], 16, 64)
			if err != nil || n < 0 || int64(len(s)-comma-1) < n {
				return nil, fmt.Errorf("linha de texto %s com tamanho inválido %q", id, s[1:comma])
			}
			rows[id] = s[comma+1 : comma+1+int(n)]
			s = s[comma+1+int(n):]
			continue
		}
		nl := strings.IndexByte(s, '\n')
		if nl < 0 {
			rows[id] = s
			break
		}
		rows[id] = s[:nl]
		s = s[nl+1:]
	}
	return rows, nil
}

func isHex(s string) bool {
	for i := 0; i < len(s); i++ {
		c := s[i]
		if (c < '0' || c > '9') && (c < 'a' || c > 'f') {
			return false
		}
	}
	return s != ""
}

// rscText desfaz o escape do RSC numa string: "$$x" é o texto "$x"; outro valor
// começado por "$" é uma referência ("$undefined", "$33", "$D2026-…") e não um
// texto, por isso fica vazio.
func rscText(s string) string {
	s = strings.TrimSpace(s)
	switch {
	case strings.HasPrefix(s, "$$"):
		return s[1:]
	case strings.HasPrefix(s, "$"):
		return ""
	}
	return s
}
