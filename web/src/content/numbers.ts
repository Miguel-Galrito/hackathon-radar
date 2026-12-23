// Números medidos ([M]) que o site mostra, cada um com a decisão de onde vem
// (docs/DECISOES.md). Só números medidos: nada estimado aqui.
export const REPO = 'https://github.com/Miguel-Galrito/hackathon-radar'
export const DECISIONS_URL = `${REPO}/blob/main/docs/DECISOES.md`

/** Link para a secção da decisão no GitHub (as âncoras vêm do vite.config.ts). */
export function decision(id: string): string {
  const a = __DECISION_ANCHORS__[id]
  return a ? `${DECISIONS_URL}#${a}` : DECISIONS_URL
}

export interface Built {
  title: string
  text: string
  ref: string[]
}

export const BUILT: Built[] = [
  {
    title: 'Ingest in Go, 13 sources',
    text: 'Public APIs first, then JSON embedded in HTML, then HTML. Never a headless browser. One request per second per host, robots.txt respected, retries only on 429 and 5xx. Every item is upserted by a content hash, so a second run in a row changes 0 rows.',
    ref: ['D11', 'D12', 'D21'],
  },
  {
    title: 'A model of competition',
    text: 'Most registrants never submit. A LightGBM trained on 2,130 finished events predicts how many will. On a pre-registered temporal test it errs by 8.60 submissions on average, against 11.26 for the baseline (difference −2.66, 95% CI [−5.25, −0.72]). Inference runs in pure Python from exported trees.',
    ref: ['D67'],
  },
  {
    title: 'LLM extraction that has to prove itself',
    text: 'Gemini reads each event page and must quote the text behind every field. Code checks that each quote exists; a field without proof is dropped. 98% of quotes are valid. Only pages whose hash changed go back to the model, so a second run makes 0 calls. API spend so far: €0.',
    ref: ['D31', 'D33', 'D45'],
  },
  {
    title: 'Evaluation like a small research project',
    text: 'Gold labels come from two blind LLM judges (Claude Opus and Sonnet); I decide only their disagreements. On the newest test set (112 events) they agreed with κ between 0.91 and 1.00. Adoption rules and test sets are committed before any result, and each test set is used once.',
    ref: ['D30', 'D54', 'D63', 'D65'],
  },
  {
    title: 'Runs every day on its own',
    text: 'A GitHub Actions cron runs the whole pipeline and publishes this site. The SQLite database is kept between runs in the Actions cache, encrypted with AES-256 (6.3 MB becomes 1.1 MB; 2.2 s to encrypt). A health page tracks every run of every source.',
    ref: ['D64'],
  },
]

export interface NotShipped {
  what: string
  result: string
  ref: string
}

export const NOT_SHIPPED: NotShipped[] = [
  {
    what: 'An LLM extraction that passes my own bar',
    result: 'Three one-shot tests, three misses: 84% and 85% on eligibility, then 88.3% correct ranking decisions, against a bar of 90%. I use it anyway, as an explicit override, because on all three tests it beat the rules it replaces (98, 90 and 88% against 89, 74 and 67%).',
    ref: 'D82',
  },
  {
    what: 'Deduplication with embeddings',
    result: 'Combined with the rules, precision fell to 21%. The simple rules have 100% precision and 50% recall, so the rules stay.',
    ref: 'D65',
  },
  {
    what: 'A small distilled classifier',
    result: 'Embeddings plus logistic regression reached F1 0.65 on "is it a hackathon?", against 0.94 for Gemini. Not adopted.',
    ref: 'D66',
  },
  {
    what: 'More history for the competition model',
    result: 'Adding 233 Zindi competitions did not improve it: +2.64 MAE, 95% CI [−0.90, +6.28]. The model stayed as it was.',
    ref: 'D71',
  },
  {
    what: 'What my "is it a hackathon?" filter throws away',
    result: 'Two judges read the 139 events the filter rejected: 14% were hackathons (recall ≈ 94%). I widened the rule; it recovers 13 of those 20.',
    ref: 'D69',
  },
]

export const RULES: string[] = [
  'Public API first; never a headless browser.',
  'At most one request per second per host, with robots.txt respected.',
  'No login, no session cookies, no getting around anti-bot protection. A source that blocks us stays out.',
  'This page shows facts only (name, dates, place, prize, deadline) and links to the original page. No descriptions, no images.',
  'Sources whose terms forbid republishing are used for my private ranking only.',
]
