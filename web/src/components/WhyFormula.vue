<script setup lang="ts">
import { ArrowUpRight } from 'lucide-vue-next'
import { computed } from 'vue'
import { DEADLINE_KIND, HOURS_BASIS, SUBMISSIONS_BASIS } from '../content/fields'
import type { RadarEvent } from '../lib/data'
import { day, eur, money, num, pct, score } from '../lib/format'
import FieldHelp from './FieldHelp.vue'

const props = defineProps<{ event: RadarEvent; sourceLabel: string; fxDay: string }>()

const e = computed(() => props.event)
const w = computed(() => props.event.why)

interface Term {
  op: string
  value: string
  label: string
  note?: string
  help: string
}

const terms = computed<Term[]>(() => {
  const p = e.value.prize
  const converted = p && p.currency && p.currency !== 'EUR'
  return [
    {
      op: '',
      value: eur(p?.eur),
      label: 'prize',
      note: converted ? `${money(p.amount, p.currency)} at the ECB rate of ${day(props.fxDay, true)}` : undefined,
      help: 'prize',
    },
    {
      op: '÷',
      value: num(w.value.submissions),
      label: 'predicted submissions',
      note: w.value.submissions_basis ? SUBMISSIONS_BASIS[w.value.submissions_basis] : undefined,
      help: 'submissions',
    },
    {
      op: '÷',
      value: `${num(w.value.hours)} h`,
      label: 'hours of work',
      note: w.value.hours_basis ? HOURS_BASIS[w.value.hours_basis] : undefined,
      help: 'hours',
    },
    { op: '×', value: num(w.value.cv_factor, 1), label: 'CV factor', note: 'generic profile', help: 'cv' },
    {
      op: '×',
      value: num(w.value.deadline_factor, 1),
      label: 'deadline factor',
      note: w.value.deadline_factor < 1 ? 'less than 2 days left' : undefined,
      help: 'deadline',
    },
  ]
})

const deadlineLine = computed(() => {
  const ev = e.value
  if (!ev.deadline) return null
  const what = ev.deadline_kind ? DEADLINE_KIND[ev.deadline_kind] : 'deadline'
  const left =
    ev.days_left == null ? '' : ev.days_left === 0 ? ' · today' : ev.days_left === 1 ? ' · tomorrow' : ` · ${ev.days_left} days left`
  return `${what[0].toUpperCase()}${what.slice(1)} on ${day(ev.deadline, true)}${left}`
})
</script>

<template>
  <div class="rounded-xl bg-bg-subtle p-4 sm:p-5">
    <p class="text-meta text-fg-muted">Why #{{ e.position }}</p>
    <p v-if="!e.prize" class="mt-2 text-ui text-fg-secondary">
      The source states no cash prize, so the score is 0. It is listed because it is open and eligible.
    </p>
    <dl v-else class="mt-3 flex flex-wrap items-start gap-x-6 gap-y-4">
      <div v-for="t in terms" :key="t.label" class="flex min-w-0 flex-col">
        <dt class="order-2 flex items-center gap-1 text-meta text-fg-muted">
          {{ t.label }} <FieldHelp :id="t.help" />
        </dt>
        <dd class="order-1 text-title tnum text-fg">
          <span v-if="t.op" class="mr-2 text-fg-faint" aria-hidden="true">{{ t.op }}</span>{{ t.value }}
        </dd>
        <dd v-if="t.note" class="order-3 max-w-44 text-meta text-fg-faint">{{ t.note }}</dd>
      </div>
      <div class="flex flex-col">
        <dt class="order-2 text-meta text-fg-muted">score, € per person-hour</dt>
        <dd class="order-1 text-title tnum text-brand">
          <span class="mr-2 text-fg-faint" aria-hidden="true">=</span>{{ score(e.score) }}
        </dd>
      </div>
    </dl>
    <div class="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-ui text-fg-secondary">
      <span v-if="deadlineLine">{{ deadlineLine }}</span>
      <span v-if="w.p_win != null" class="flex items-center gap-1">
        P(any prize) {{ pct(w.p_win) }} <FieldHelp id="p_win" />
      </span>
      <a
        :href="e.url"
        rel="nofollow noopener"
        target="_blank"
        class="ml-auto inline-flex items-center gap-1 text-accent no-underline hover:underline"
        >Rules and sign-up on {{ sourceLabel }} <ArrowUpRight class="size-4" aria-hidden="true"
      /></a>
    </div>
  </div>
</template>
