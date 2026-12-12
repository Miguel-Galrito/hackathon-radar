package sources

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"sort"
	"sync"

	"github.com/Miguel-Galrito/hackathon-radar/go/internal/httpx"
	"github.com/Miguel-Galrito/hackathon-radar/go/internal/model"
)

// Raw é o registo bruto de um evento, tal como veio da fonte.
type Raw struct {
	SourceID string // id estável na fonte (o id da API, o slug ou o URL)
	URL      string // página do evento

	// Body é um objeto JSON com o registo da fonte. É a base do content_hash:
	// tira-se dele o que muda sem o evento mudar (contagens decrescentes como
	// "faltam 3 dias", posição na listagem, URLs de imagens com tokens).
	// Para fontes em HTML/RSS, é o nó JSON-LD ou um objeto com os campos lidos.
	Body json.RawMessage

	// Volatile tem os números que mudam sem o evento mudar: inscritos,
	// visualizações, submissões. Chega ao Normalize (que deve pôr os inscritos
	// em Hackathon.Participants), mas não entra no content_hash. Opcional:
	// um objeto JSON ou nil.
	Volatile json.RawMessage
}

// Source é um adaptador de fonte.
type Source interface {
	// Name é o nome curto e estável da fonte: [a-z0-9_]+ (vai para a coluna source).
	Name() string
	// List vai buscar os registos brutos. Só usa c para a rede.
	List(ctx context.Context, c *httpx.Client) ([]Raw, error)
	// Normalize transforma um registo bruto num hackathon. Não usa rede.
	Normalize(r Raw) (model.Hackathon, error)
}

// PartialError é o erro de um List que devolveu itens, mas em que algumas
// partes falharam (por exemplo, a página de detalhe de um concurso). O ingest
// grava os itens que vieram e soma Failed aos erros do run, que fica "ok" mas
// com errors > 0. Se nada vier, o List devolve um erro normal.
type PartialError struct {
	Failed int
	Err    error
}

func (e *PartialError) Error() string {
	return fmt.Sprintf("%d partes falharam: %v", e.Failed, e.Err)
}

func (e *PartialError) Unwrap() error { return e.Err }

// Partial devolve out e, se houver falhas, um *PartialError com elas.
func Partial(out []Raw, errs []error) ([]Raw, error) {
	if len(errs) == 0 {
		return out, nil
	}
	return out, &PartialError{Failed: len(errs), Err: errors.Join(errs...)}
}

// Configured é opcional: uma fonte que precisa de configuração do utilizador (por
// exemplo, uma chave pessoal de API) diz se a tem e, se não, porquê. Sem ela, o
// ingest de todas as fontes salta-a com um aviso; pedida com -source, corre e falha.
type Configured interface {
	Configured() (ok bool, why string)
}

// EmptyOK é opcional: uma fonte que pode, com razão, devolver 0 itens (por
// exemplo, sem competições ativas) implementa-o para a guarda de 0 itens não
// falhar o run.
type EmptyOK interface {
	AllowEmpty() bool
}

var (
	mu       sync.Mutex
	registry = map[string]Source{}
	reName   = regexp.MustCompile(`^[a-z0-9_]+$`)
)

// Register regista uma fonte. Chama-se no init() do adaptador. Entra em pânico
// com um nome inválido ou repetido (é um erro de programação).
func Register(s Source) {
	mu.Lock()
	defer mu.Unlock()
	name := s.Name()
	if !reName.MatchString(name) {
		panic(fmt.Sprintf("sources: nome inválido %q", name))
	}
	if _, dup := registry[name]; dup {
		panic(fmt.Sprintf("sources: fonte %q registada duas vezes", name))
	}
	registry[name] = s
}

// All devolve as fontes registadas, por ordem de nome.
func All() []Source {
	mu.Lock()
	defer mu.Unlock()
	out := make([]Source, 0, len(registry))
	for _, s := range registry {
		out = append(out, s)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Name() < out[j].Name() })
	return out
}

// Get devolve a fonte com esse nome.
func Get(name string) (Source, bool) {
	mu.Lock()
	defer mu.Unlock()
	s, ok := registry[name]
	return s, ok
}
