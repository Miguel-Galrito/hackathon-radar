<script setup lang="ts">
import { computed } from 'vue'
import Reveal from '../components/Reveal.vue'
import SiteLayout from '../components/SiteLayout.vue'
import { useHealth } from '../lib/data'
import { ago, day, ms, num, stamp } from '../lib/format'

const health = useHealth()
const h = computed(() => health.value.data)

const STATE: Record<string, string> = {
  ok: 'ok',
  error: 'failed',
  guard_failed: 'stopped by guard',
  interrupted: 'interrupted',
  running: 'running',
}
const failedNow = computed(() => h.value?.sources.filter((s) => s.state !== 'ok').length ?? 0)
const cell = 'py-2.5 pr-4 text-ui tnum whitespace-nowrap'
</script>

<template>
  <SiteLayout page="health">
    <Reveal class="site-w">
      <h1 class="text-display">Pipeline health</h1>
      <p class="mt-4 text-copy text-fg-secondary">
        The last run of every source, the latest daily executions and the calls to the LLM. Only data about the
        pipeline itself: states, counts and latencies. Sources I do not publish appear here with counts only.
      </p>
      <p v-if="h" class="mt-3 text-ui text-fg-muted">
        Last execution {{ stamp(h.last_execution) }} Lisbon time ({{ ago(h.last_execution) }}).
        {{ num(h.total_runs, 0) }} source runs in {{ num(h.total_executions, 0) }} executions since
        {{ h.first_run ? day(h.first_run.slice(0, 10), true) : '—' }}.
      </p>
    </Reveal>

    <div v-if="health.error" class="site-w mt-10 rounded-xl bg-bg-subtle p-5 text-ui text-fg-secondary">
      The health data did not load ({{ health.error }}).
    </div>

    <template v-else-if="h">
      <Reveal class="site-w mt-12" aria-label="Alerts">
        <h2 class="text-title">Alerts</h2>
        <p class="mt-2 text-ui text-fg-muted">
          An alert when a source fails, is stopped by a guard, stops halfway, returns 0 items or has not run for
          {{ h.silent_after_hours }} h. Partial failures are warnings. Messages are the pipeline's own log lines, in
          Portuguese.
        </p>
        <p v-if="!h.alerts.length" class="mt-4 rounded-xl bg-bg-subtle p-4 text-ui text-fg-secondary">
          No alerts: every source ran fine in the last execution.
        </p>
        <ul v-else class="mt-4 space-y-2">
          <li v-for="a in h.alerts" :key="a.source + a.message" class="rounded-xl bg-bg-subtle p-4">
            <p class="text-ui font-semibold" :class="a.level === 'alert' ? 'text-warn' : 'text-fg'">
              {{ a.level === 'alert' ? 'Alert' : 'Warning' }} · {{ a.source }}
            </p>
            <p class="mt-1 break-words font-mono text-meta text-fg-secondary">{{ a.message }}</p>
          </li>
        </ul>
      </Reveal>

      <Reveal class="wide-w mt-16" aria-label="Sources">
        <h2 class="text-title">Sources</h2>
        <p class="mt-2 text-ui text-fg-muted">
          {{ h.sources.length - failedNow }} of {{ h.sources.length }} ok in their last run. p50 and p95 are the HTTP
          request latencies of that run.
        </p>
        <div class="mt-4 overflow-x-auto">
          <table class="w-full min-w-[46rem] border-collapse text-left">
            <thead class="text-meta text-fg-muted">
              <tr class="border-b border-border">
                <th class="py-2 pr-4 font-normal">Source</th>
                <th class="py-2 pr-4 font-normal">Last run</th>
                <th class="py-2 pr-4 font-normal">State</th>
                <th class="py-2 pr-4 font-normal">Seen</th>
                <th class="py-2 pr-4 font-normal">New</th>
                <th class="py-2 pr-4 font-normal">Changed</th>
                <th class="py-2 pr-4 font-normal">Requests</th>
                <th class="py-2 pr-4 font-normal">p50</th>
                <th class="py-2 pr-4 font-normal">p95</th>
                <th class="py-2 pr-4 font-normal">Failed, 30 d</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="s in h.sources" :key="s.source" class="border-b border-border">
                <td :class="cell" class="font-medium text-fg">
                  {{ s.source }}
                  <span v-if="!s.publishable" class="ml-1 text-meta font-normal text-fg-faint">private</span>
                </td>
                <td :class="cell" class="text-fg-secondary">{{ stamp(s.last_run) }}</td>
                <td :class="cell" class="font-medium">
                  <span :class="s.state === 'ok' ? 'text-brand' : 'text-warn'">{{ STATE[s.state] ?? s.state }}</span>
                </td>
                <td :class="cell" class="text-fg-secondary">{{ num(s.seen, 0) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ num(s.new, 0) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ num(s.changed, 0) }}</td>
                <td :class="cell" class="text-fg-secondary">
                  {{ num(s.requests, 0) }}<span v-if="s.retries" class="text-fg-faint"> ({{ s.retries }} retries)</span>
                </td>
                <td :class="cell" class="text-fg-secondary">{{ ms(s.p50_ms) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ ms(s.p95_ms) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ s.failed_30d }} of {{ s.runs_30d }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Reveal>

      <Reveal class="wide-w mt-16" aria-label="Executions">
        <h2 class="text-title">Latest executions</h2>
        <div class="mt-4 overflow-x-auto">
          <table class="w-full min-w-[36rem] border-collapse text-left">
            <thead class="text-meta text-fg-muted">
              <tr class="border-b border-border">
                <th class="py-2 pr-4 font-normal">Started</th>
                <th class="py-2 pr-4 font-normal">Sources</th>
                <th class="py-2 pr-4 font-normal">Failed</th>
                <th class="py-2 pr-4 font-normal">Seen</th>
                <th class="py-2 pr-4 font-normal">New</th>
                <th class="py-2 pr-4 font-normal">Changed</th>
                <th class="py-2 pr-4 font-normal">Duration</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in h.executions" :key="e.started_at" class="border-b border-border">
                <td :class="cell" class="text-fg">{{ stamp(e.started_at) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ e.sources }}</td>
                <td :class="[cell, e.failed ? 'text-warn' : 'text-fg-secondary']">{{ e.failed }}</td>
                <td :class="cell" class="text-fg-secondary">{{ num(e.seen, 0) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ num(e.new, 0) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ num(e.changed, 0) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ ms(e.duration_ms) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Reveal>

      <Reveal class="wide-w mt-16" aria-label="LLM calls">
        <h2 class="text-title">LLM calls, last 7 days</h2>
        <p v-if="!h.llm.length" class="mt-3 text-ui text-fg-muted">
          No calls in the last 7 days. The extraction only runs for an adopted model, and none is adopted yet.
        </p>
        <div v-else class="mt-4 overflow-x-auto">
          <table class="w-full min-w-[40rem] border-collapse text-left">
            <thead class="text-meta text-fg-muted">
              <tr class="border-b border-border">
                <th class="py-2 pr-4 font-normal">Model</th>
                <th class="py-2 pr-4 font-normal">Prompt</th>
                <th class="py-2 pr-4 font-normal">Calls</th>
                <th class="py-2 pr-4 font-normal">ok / invalid / error</th>
                <th class="py-2 pr-4 font-normal">429</th>
                <th class="py-2 pr-4 font-normal">p95</th>
                <th class="py-2 pr-4 font-normal">Tokens in / out</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="u in h.llm" :key="u.provider + u.model + u.prompt" class="border-b border-border">
                <td :class="cell" class="text-fg">{{ u.provider }} · {{ u.model }}</td>
                <td :class="cell" class="text-fg-secondary">{{ u.prompt }}</td>
                <td :class="cell" class="text-fg-secondary">{{ num(u.calls, 0) }}</td>
                <td :class="cell" class="text-fg-secondary">{{ u.ok }} / {{ u.invalid }} / {{ u.error }}</td>
                <td :class="cell" class="text-fg-secondary">{{ u.http_429 }}</td>
                <td :class="cell" class="text-fg-secondary">{{ ms(u.p95_ms) }}</td>
                <td :class="cell" class="text-fg-secondary">
                  {{ num(u.input_tokens, 0) }} / {{ num(u.output_tokens, 0) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </Reveal>
    </template>
  </SiteLayout>
</template>
