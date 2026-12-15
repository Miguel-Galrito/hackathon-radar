// O contrato com o Python (py/radar/publish/site.py, D72). Se uma chave mudar lá,
// muda aqui; o `vue-tsc` apanha o resto.
import { shallowRef } from 'vue'

export type SubmissionsBasis = 'model' | 'ml_median' | 'leaderboard' | 'other'
export type HoursBasis = 'event_duration' | 'rule_online' | 'rule_ml' | 'llm' | 'other'

export interface Why {
  submissions: number | null
  submissions_basis: SubmissionsBasis | null
  hours: number | null
  hours_basis: HoursBasis | null
  cv_factor: number
  deadline_factor: number
  p_win: number | null
}

export interface Prize {
  amount: number
  currency: string | null
  eur: number | null
}

export interface RadarEvent {
  position: number
  name: string
  url: string
  source: string
  kind: 'hackathon' | 'ml_competition' | string
  status: 'open' | 'closing'
  starts_on: string | null
  ends_on: string | null
  deadline: string | null
  deadline_kind: 'registration' | 'submission' | 'start' | 'end' | null
  days_left: number | null
  format: 'remote' | 'in_person' | 'hybrid' | null
  location: string | null
  prize: Prize | null
  score: number | null
  why: Why
}

export interface Source {
  id: string
  label: string
  credit: string | null
  credit_url: string | null
  events: number
}

export interface Ranking {
  schema: number
  generated_at: string
  fx_day: string
  model: string
  counts: { published: number; hidden_by_terms: number }
  sources: Source[]
  events: RadarEvent[]
}

export interface SourceHealth {
  source: string
  publishable: boolean
  state: 'ok' | 'error' | 'guard_failed' | 'interrupted' | 'running'
  last_run: string
  seen: number
  new: number
  changed: number
  errors: number
  requests: number
  retries: number
  p50_ms: number | null
  p95_ms: number | null
  duration_ms: number | null
  runs_30d: number
  failed_30d: number
}

export interface Health {
  schema: number
  generated_at: string
  last_execution: string | null
  first_run: string | null
  total_runs: number
  total_executions: number
  silent_after_hours: number
  alerts: { level: 'alert' | 'warning'; source: string; message: string }[]
  sources: SourceHealth[]
  executions: {
    started_at: string
    duration_ms: number | null
    sources: number
    failed: number
    seen: number
    new: number
    changed: number
  }[]
  llm: {
    provider: string
    model: string
    prompt: string
    calls: number
    ok: number
    invalid: number
    error: number
    http_429: number
    p50_ms: number | null
    p95_ms: number | null
    input_tokens: number
    output_tokens: number
  }[]
}

type State<T> = { data: T | null; error: string | null; loading: boolean }

// Um pedido por página: o JSON é pequeno (~60 KB) e o browser revalida-o com ETag.
function loader<T>(file: string) {
  const state = shallowRef<State<T>>({ data: null, error: null, loading: false })
  let pending: Promise<void> | null = null
  return function use() {
    if (!pending) {
      state.value = { data: null, error: null, loading: true }
      pending = fetch(`${import.meta.env.BASE_URL}data/${file}`, { cache: 'no-cache' })
        .then(async (r) => {
          if (!r.ok) throw new Error(`HTTP ${r.status}`)
          state.value = { data: (await r.json()) as T, error: null, loading: false }
        })
        .catch((e: unknown) => {
          state.value = { data: null, error: e instanceof Error ? e.message : String(e), loading: false }
          pending = null
        })
    }
    return state
  }
}

export const useRanking = loader<Ranking>('ranking.json')
export const useHealth = loader<Health>('health.json')
