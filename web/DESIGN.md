# Design do site (web/)

O site público do Hackathon Radar: quatro páginas estáticas (Home, Ranking, Method, Health) que leem `data/ranking.json` e `data/health.json`, gerados pelo `radar-py site` (D72). O texto do site é em inglês; este ficheiro e os comentários do código são em português, como o resto do repo.

A base é o sistema "design-jose" (contenção: poucos tamanhos, paleta quente, nenhum efeito sem motivo). Cada regra tem a razão ao lado. Quem mudar algo visual acrescenta aqui, no mesmo commit.

## Stack

| Peça | Escolha | Porquê |
|---|---|---|
| Framework | Vue 3 (`<script setup>`) + TypeScript | O TypeScript tipa o contrato com o Python (`src/lib/data.ts`): uma chave que mude no `site.py` parte o `vue-tsc` no CI |
| Build | Vite 8, **multi-página** (`build.rolldownOptions.input`) | URLs reais (`/ranking/`, `/method/`) no GitHub Pages, que não reescreve rotas; cada página tem o seu `<title>` e a descrição para as pré-visualizações |
| Estilo | Tailwind v4 com os tokens em `src/style.css` | Utilitários, mas só com os tokens (nunca `bg-purple-500`) |
| Animação | motion-v | A entrada das secções e o abrir do "Why #N" |
| Componentes | reka-ui (Popover) | O "?" de cada campo tem foco, teclado e Escape certos |
| Ícones | lucide-vue-next, `size-4` | Traço fino e consistente |
| Letra | Inter variável, servida pelo próprio site (`@fontsource-variable/inter`) | Sem pedidos ao Google Fonts: um domínio a menos e nada a dizer sobre privacidade |

## Tokens

- **Cores:** as do Notion (neutros quentes), claro e escuro pelo `prefers-color-scheme`. Fundo `#f7f6f3` / `#191919`, texto `#37352f` / `#e3e2de`, accent `#2383e2` / `#529cca`.
- **Cor do projeto (`brand`):** o verde do Notion, `#0f7b6c` / `#4dab9a`. Só no ponto "Live", no score do painel "Why" e no estado "ok" da saúde. Nunca em texto corrido.
- **Aviso (`warn`):** `#c4554d` / `#df5452`, só para "closes in N days" e fontes com falha.
- **Tipo:** só os 5 tamanhos (display 28, title 20, copy 16, ui 14, meta 12) e 3 pesos (400, 500, 600). Números em `tabular-nums` (`tnum`) para as colunas alinharem.
- **Larguras:** texto em `site-w` (42rem); a tabela do ranking e as da saúde em `wide-w` (64rem). O texto nunca sai dos 42rem.

## Regras que aprendemos

- **O cabeçalho é o único movimento contínuo:** no topo ocupa a largura da tabela; ao fazer scroll encolhe para uma pílula centrada com a sombra de overlay. No telemóvel, o nome "Hackathon Radar" esconde-se e fica só o ícone, porque com o nome a pílula transbordava a 375 px (medido).
- **Secções entram uma vez:** opacidade e 16 px, 0,5 s, `ease-emphasized`, com `once: true`. O `MotionConfig reduced-motion="user"` e o CSS desligam tudo com `prefers-reduced-motion`.
- **O ranking é uma lista, não uma `<table>`:** cada linha é um `<button aria-expanded>` que abre o "Why #N". Uma tabela com linhas expansíveis e cartões no telemóvel dava mais código e pior leitura. O cabeçalho das colunas usa a mesma grelha (`.rank-grid`, em `style.css`) e o mesmo `px-2` das linhas; com margens negativas nas linhas as colunas desalinhavam.
- **No telemóvel,** as colunas Datas, Onde, Prémio e Prazo juntam-se numa linha por baixo do nome; os filtros passam a uma grelha de 2 colunas.
- **O "?" de cada campo** abre um popover com uma frase e diz se o número é "learned from data" ou "a rule I chose". O texto vem todo de `src/content/fields.ts`, que também alimenta a secção "Every field" da página Method.
- **Números só medidos:** tudo o que a Home e a Method afirmam está em `src/content/numbers.ts` ou nas páginas com a decisão ao lado (D67…). Os links das decisões vão à secção certa do `docs/DECISOES.md`: o `vite.config.ts` lê os títulos no build e gera as âncoras do GitHub.
- **Sem formato na fonte,** o site diz "Not stated" em vez de adivinhar "Online".
- **Os erros da saúde** aparecem como linhas de log, em monoespaçado e em português, tal como o Go os escreve.

## Checklist antes de publicar

- [ ] Nenhum gradiente, neon, glow ou emoji.
- [ ] Só os 5 tamanhos e os tokens (procurar `#`, `rgb(` e `-500` em `src/`).
- [ ] Funciona a 375 px sem scroll horizontal, em claro e escuro.
- [ ] `npm run build` sem erros (inclui o `vue-tsc`).
- [ ] Este ficheiro atualizado.
