<script setup lang="ts">
import { Search } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import EventRow from '../components/EventRow.vue'
import FieldHelp from '../components/FieldHelp.vue'
import Reveal from '../components/Reveal.vue'
import SiteLayout from '../components/SiteLayout.vue'
import type { RadarEvent, Source } from '../lib/data'
import { useRanking } from '../lib/data'
import { ago, day, stamp } from '../lib/format'
import { href } from '../lib/links'

const ranking = useRanking()
const data = computed(() => ranking.value.data)
const sources = computed(() => new Map<string, Source>((data.value?.sources ?? []).map((s) => [s.id, s])))

const q = ref('')
const where = ref<'any' | 'online' | 'in_person'>('any')
const within = ref<'any' | '7' | '30'>('any')
const minPrize = ref(0)
const source = ref('all')
const sort = ref<'rank' | 'deadline' | 'prize'>('rank')

function matches(e: RadarEvent): boolean {
  if (q.value && !e.name.toLowerCase().includes(q.value.trim().toLowerCase())) return false
  if (where.value === 'online' && e.format !== 'remote') return false
  if (where.value === 'in_person' && e.format !== 'in_person' && e.format !== 'hybrid') return false
  if (within.value !== 'any' && (e.days_left == null || e.days_left > Number(within.value))) return false
  if (minPrize.value > 0 && (e.prize?.eur ?? 0) < minPrize.value) return false
  if (source.value !== 'all' && e.source !== source.value) return false
  return true
}

const shown = computed(() => {
  const list = (data.value?.events ?? []).filter(matches)
  if (sort.value === 'deadline') return [...list].sort((a, b) => (a.deadline ?? '9999').localeCompare(b.deadline ?? '9999'))
  if (sort.value === 'prize') return [...list].sort((a, b) => (b.prize?.eur ?? 0) - (a.prize?.eur ?? 0))
  return list
})

const filtered = computed(() => shown.value.length !== (data.value?.events.length ?? 0))
function reset() {
  q.value = ''
  where.value = 'any'
  within.value = 'any'
  minPrize.value = 0
  source.value = 'all'
  sort.value = 'rank'
}

const open = ref(new Set<number>())
function toggle(position: number) {
  const s = new Set(open.value)
  if (s.has(position)) s.delete(position)
  else s.add(position)
  open.value = s
}

const credited = computed(() => (data.value?.sources ?? []).filter((s) => s.credit && s.credit_url))
const select =
  'h-9 w-full sm:w-auto rounded-lg bg-surface px-3 text-ui text-fg outline-none transition-colors duration-200 hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-accent cursor-pointer'
</script>

<template>
  <SiteLayout page="ranking">
    <Reveal class="site-w">
      <h1 class="text-display">Today's ranking</h1>
      <p class="mt-3 text-copy text-fg-secondary">
        Open hackathons for someone in Lisbon or taking part online, ranked by the expected prize per person per hour
        of work. This page uses a generic profile, not mine, and shows facts only. Open any row to see the numbers
        behind its position.
      </p>
      <p v-if="data" class="mt-3 text-ui text-fg-muted">
        <span class="mr-1.5 inline-block size-1.5 rounded-full bg-brand align-middle" aria-hidden="true" />
        Updated {{ stamp(data.generated_at) }} Lisbon time ({{ ago(data.generated_at) }}).
        {{ data.counts.published }} open events.
      </p>
      <p class="mt-5 rounded-lg bg-bg-subtle px-4 py-3 font-mono text-ui text-fg-secondary">
        score = prize € ÷ predicted submissions ÷ hours × CV × deadline
      </p>
      <p class="mt-2 text-meta text-fg-muted">
        Only the predicted submissions are learned from data; the rest are rules.
        <a :href="href('method', '#ranking')" class="text-accent">How each part is computed</a>
      </p>
    </Reveal>

    <section class="wide-w mt-12" aria-label="Ranking">
      <div v-if="ranking.error" class="site-w rounded-xl bg-bg-subtle p-5 text-ui text-fg-secondary">
        The ranking data did not load ({{ ranking.error }}). It is rebuilt every morning; try again later.
      </div>
      <template v-else-if="data">
        <form class="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:items-center" role="search" @submit.prevent>
          <label class="relative col-span-2 sm:min-w-52 sm:flex-1">
            <span class="sr-only">Search by name</span>
            <Search class="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-faint" aria-hidden="true" />
            <input
              v-model="q"
              type="search"
              placeholder="Search by name"
              class="h-9 w-full rounded-lg bg-surface pl-9 pr-3 text-ui text-fg placeholder:text-fg-faint outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
          </label>
          <label class="min-w-0">
            <span class="sr-only">Where</span>
            <select v-model="where" :class="select">
              <option value="any">Anywhere</option>
              <option value="online">Online</option>
              <option value="in_person">In person (Lisbon)</option>
            </select>
          </label>
          <label class="min-w-0">
            <span class="sr-only">Deadline</span>
            <select v-model="within" :class="select">
              <option value="any">Any deadline</option>
              <option value="7">Next 7 days</option>
              <option value="30">Next 30 days</option>
            </select>
          </label>
          <label class="min-w-0">
            <span class="sr-only">Minimum prize</span>
            <select v-model.number="minPrize" :class="select">
              <option :value="0">Any prize</option>
              <option :value="500">€500 or more</option>
              <option :value="2000">€2,000 or more</option>
              <option :value="10000">€10,000 or more</option>
            </select>
          </label>
          <label class="min-w-0">
            <span class="sr-only">Source</span>
            <select v-model="source" :class="select">
              <option value="all">All sources</option>
              <option v-for="s in data.sources.filter((s) => s.events > 0)" :key="s.id" :value="s.id">
                {{ s.label }} ({{ s.events }})
              </option>
            </select>
          </label>
          <label class="min-w-0">
            <span class="sr-only">Sort</span>
            <select v-model="sort" :class="select">
              <option value="rank">Sort by rank</option>
              <option value="deadline">Sort by deadline</option>
              <option value="prize">Sort by prize</option>
            </select>
          </label>
        </form>
        <p class="mt-3 text-meta text-fg-muted" aria-live="polite">
          Showing {{ shown.length }} of {{ data.events.length }}.
          <button v-if="filtered || sort !== 'rank'" type="button" class="text-accent cursor-pointer" @click="reset">
            Clear filters
          </button>
        </p>

        <div
          class="rank-grid mt-4 hidden md:grid gap-x-4 border-b border-border px-2 pb-2 text-meta text-fg-muted"
        >
          <span class="[grid-area:n] flex items-center">#<FieldHelp id="rank" /></span>
          <span class="[grid-area:name]">Event</span>
          <span class="[grid-area:dates]">Dates</span>
          <span class="[grid-area:where] flex items-center gap-1">Where <FieldHelp id="format" /></span>
          <span class="[grid-area:prize] flex items-center gap-1">Prize <FieldHelp id="prize" /></span>
          <span class="[grid-area:deadline] flex items-center gap-1">Deadline <FieldHelp id="deadline" /></span>
          <span class="[grid-area:score] flex items-center justify-end gap-1">Score <FieldHelp id="score" /></span>
        </div>

        <ol class="mt-1 md:mt-0">
          <EventRow
            v-for="e in shown"
            :key="e.position"
            :event="e"
            :source="sources.get(e.source)"
            :open="open.has(e.position)"
            :fx-day="data.fx_day"
            @toggle="toggle(e.position)"
          />
        </ol>
        <p v-if="!shown.length" class="py-10 text-center text-ui text-fg-muted">
          Nothing matches these filters.
          <button type="button" class="text-accent cursor-pointer" @click="reset">Clear filters</button>
        </p>
      </template>
      <div v-else class="space-y-3 pt-6" aria-busy="true" aria-label="Loading">
        <div v-for="i in 8" :key="i" class="h-12 rounded-lg bg-bg-subtle" />
      </div>
    </section>

    <section v-if="data" class="site-w mt-16 space-y-3 text-ui text-fg-muted">
      <h2 class="text-title text-fg">About this list</h2>
      <p>
        Sources shown: {{ data.sources.map((s) => s.label).join(', ') }}.
        {{ data.counts.hidden_by_terms }} more open events come from sources whose terms do not allow republishing
        (Kaggle, MLH, Zindi, HackQuest and others); they count in my private ranking but are not listed here.
      </p>
      <p>
        Prizes are shown in the source currency. Euros are only for ordering, at the European Central Bank rate of
        {{ day(data.fx_day, true) }}. Always confirm the rules and eligibility on the source page.
      </p>
      <p v-if="credited.length">
        Credits requested by the sources:
        <template v-for="(s, i) in credited" :key="s.id">
          <a :href="s.credit_url!" class="hover:text-fg">{{ s.credit }}</a><span v-if="i < credited.length - 1">, </span>
        </template>.
      </p>
      <p>
        If you run one of these sources and want an event removed,
        <a href="https://github.com/Miguel-Galrito/hackathon-radar/issues" class="text-accent">open an issue</a>; it
        leaves on the next daily run.
      </p>
    </section>
  </SiteLayout>
</template>
