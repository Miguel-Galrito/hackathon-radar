// Package sources define a interface de um adaptador de fonte e o registo
// dos adaptadores.
//
// Cada fonte vive no seu subpacote (go/internal/sources/<fonte>) e regista-se
// no init() com Register. O pacote sources/all importa-os todos.
//
// Um adaptador tem dois passos, separados para se testarem sem rede:
//   - List vai à rede (só pelo httpx.Client recebido) e devolve os registos
//     brutos, um por evento;
//   - Normalize é puro: transforma um registo bruto num model.Hackathon.
package sources
