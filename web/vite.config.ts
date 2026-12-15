import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url))

// Âncoras do GitHub para cada decisão ("## D67. …" → "#d67-…"), lidas do
// docs/DECISOES.md no build, para os links "D67" do site irem à secção certa.
function decisionAnchors(): Record<string, string> {
  const md = readFileSync(here('../docs/DECISOES.md'), 'utf8')
  const out: Record<string, string> = {}
  for (const m of md.matchAll(/^## (D\d+)\. (.+)$/gm)) {
    out[m[1]] = `${m[1]}. ${m[2]}`
      .toLowerCase()
      .replace(/[^\p{L}\p{M}\p{N}\p{Pc} -]/gu, '')
      .replace(/ /g, '-')
  }
  return out
}

// Páginas reais em vez de um router (D72): URLs limpos no GitHub Pages, que não
// reescreve rotas, e cada página com o seu título e descrição para as pré-visualizações.
export default defineConfig({
  // GitHub Pages serve o site em /hackathon-radar/; no Vercel fica na raiz (SITE_BASE=/).
  base: process.env.SITE_BASE ?? '/hackathon-radar/',
  plugins: [vue(), tailwindcss()],
  define: {
    __DECISION_ANCHORS__: JSON.stringify(decisionAnchors()),
  },
  build: {
    rolldownOptions: {
      input: {
        home: here('index.html'),
        ranking: here('ranking/index.html'),
        method: here('method/index.html'),
        health: here('health/index.html'),
      },
    },
  },
})
