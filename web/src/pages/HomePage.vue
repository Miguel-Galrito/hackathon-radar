<script setup lang="ts">
import { ArrowRight, Github } from 'lucide-vue-next'
import { computed } from 'vue'
import Pipeline from '../components/Pipeline.vue'
import Reveal from '../components/Reveal.vue'
import SiteLayout from '../components/SiteLayout.vue'
import { BUILT, DECISIONS_URL, decision, NOT_SHIPPED, REPO, RULES } from '../content/numbers'
import { useRanking } from '../lib/data'
import { ago, day, money, score, stamp } from '../lib/format'
import { href } from '../lib/links'

const ranking = useRanking()
const data = computed(() => ranking.value.data)
const top = computed(() => data.value?.events.slice(0, 3) ?? [])
const labels = computed(() => new Map((data.value?.sources ?? []).map((s) => [s.id, s.label])))
const decisions = Object.keys(__DECISION_ANCHORS__).length
</script>

<template>
  <SiteLayout page="home">
    <Reveal class="site-w">
      <h1 class="text-display">Hackathon Radar</h1>
      <p class="mt-2 text-ui text-fg-muted">Miguel Galrito · student at Instituto Superior Técnico, Lisbon</p>
      <p class="mt-6 text-copy text-fg-secondary">
        Hundreds of hackathons are open at any time, spread over a dozen sites with different formats. I built a data
        pipeline that collects them every day, cleans them into one database and ranks the open ones by what they are
        worth per hour of work. Most people who register never submit, so a model predicts the real competition.
      </p>
      <div class="mt-7 flex flex-wrap items-center gap-2">
        <a
          :href="href('ranking')"
          class="inline-flex h-9 items-center gap-1.5 rounded-full bg-fg px-4 text-ui font-medium text-bg no-underline transition-opacity duration-200 hover:opacity-85"
          >Today's ranking <ArrowRight class="size-4" aria-hidden="true"
        /></a>
        <a
          :href="href('method')"
          class="inline-flex h-9 items-center rounded-full bg-surface px-4 text-ui font-medium text-fg no-underline transition-colors duration-200 hover:bg-surface-raised"
          >How it works</a
        >
        <a
          :href="REPO"
          class="inline-flex h-9 items-center gap-1.5 rounded-full px-3 text-ui text-fg-muted no-underline transition-colors duration-200 hover:text-fg"
          ><Github class="size-4" aria-hidden="true" /> Code</a
        >
      </div>
    </Reveal>

    <Reveal class="site-w mt-14" :delay="0.08" aria-label="Live ranking">
      <div class="rounded-2xl bg-bg-subtle p-5">
        <p class="flex items-center gap-2 text-meta text-fg-muted">
          <span class="relative flex size-2" aria-hidden="true">
            <span class="absolute inline-flex size-full rounded-full bg-brand opacity-40 motion-safe:animate-ping" />
            <span class="relative inline-flex size-2 rounded-full bg-brand" />
          </span>
          <template v-if="data">
            Live · updated {{ stamp(data.generated_at) }} ({{ ago(data.generated_at) }}) · {{ data.counts.published }} open
            events
          </template>
          <template v-else-if="ranking.error">Live data unavailable right now</template>
          <template v-else>Loading today's ranking…</template>
        </p>
        <ol v-if="top.length" class="mt-4 space-y-3">
          <li v-for="e in top" :key="e.position" class="grid grid-cols-[1.25rem_1fr_auto] items-baseline gap-x-3">
            <span class="text-ui tnum text-fg-muted">{{ e.position }}</span>
            <span class="min-w-0">
              <span class="block truncate text-ui font-medium text-fg">{{ e.name }}</span>
              <span class="block text-meta text-fg-muted">
                {{ labels.get(e.source) ?? e.source }} ·
                {{ e.prize ? money(e.prize.amount, e.prize.currency) : 'no cash prize' }} · deadline {{ day(e.deadline) }}
              </span>
            </span>
            <span class="text-ui tnum font-semibold text-fg">{{ score(e.score) }}</span>
          </li>
        </ol>
        <a v-if="data" :href="href('ranking')" class="mt-4 inline-flex items-center gap-1 text-ui text-accent no-underline hover:underline"
          >All {{ data.counts.published }}, with the reason behind each position <ArrowRight class="size-4" aria-hidden="true"
        /></a>
      </div>
    </Reveal>

    <Reveal class="site-w mt-20">
      <h2 class="text-title">What I built</h2>
      <ul class="mt-6 space-y-6">
        <li v-for="b in BUILT" :key="b.title">
          <p class="text-ui font-semibold text-fg">{{ b.title }}</p>
          <p class="mt-1 text-ui text-fg-secondary">{{ b.text }}</p>
          <p class="mt-1.5 text-meta text-fg-faint">
            Decisions
            <template v-for="(r, i) in b.ref" :key="r">
              <a :href="decision(r)" class="hover:text-fg">{{ r }}</a><span v-if="i < b.ref.length - 1">, </span>
            </template>
          </p>
        </li>
      </ul>
    </Reveal>

    <Reveal class="site-w mt-20">
      <h2 class="text-title">How the data flows</h2>
      <p class="mt-2 mb-6 text-ui text-fg-muted">Two languages, one database between them, and a daily run.</p>
      <Pipeline />
    </Reveal>

    <Reveal class="site-w mt-20">
      <h2 class="text-title">What I measured and did not ship</h2>
      <p class="mt-2 text-ui text-fg-muted">
        Every change gets a rule written before the result. The first four failed theirs and stayed out; the last one
        found a hole in my own filter.
      </p>
      <ul class="mt-6 space-y-5">
        <li v-for="n in NOT_SHIPPED" :key="n.what" class="grid grid-cols-[1fr_auto] gap-x-4">
          <div>
            <p class="text-ui font-semibold text-fg">{{ n.what }}</p>
            <p class="mt-1 text-ui text-fg-secondary">{{ n.result }}</p>
          </div>
          <a :href="decision(n.ref)" class="text-meta tnum text-fg-faint hover:text-fg">{{ n.ref }}</a>
        </li>
      </ul>
    </Reveal>

    <Reveal class="site-w mt-20">
      <h2 class="text-title">Rules I keep with every source</h2>
      <ul class="mt-6 space-y-2.5">
        <li v-for="r in RULES" :key="r" class="grid grid-cols-[1rem_1fr] gap-x-3 text-ui text-fg-secondary">
          <span class="mt-2 size-1.5 rounded-full bg-fg-faint" aria-hidden="true" />{{ r }}
        </li>
      </ul>
    </Reveal>

    <Reveal class="site-w mt-20">
      <h2 class="text-title">Why I built it</h2>
      <p class="mt-4 text-copy text-fg-secondary">
        I was choosing hackathons by hand, from a spreadsheet. On 8 December 2026 that list had 28 rows; the first
        version of the radar found 83 open events I could enter that the list did not have. Now the list builds itself
        every morning, and every decision about how it is built is written down with the number that justified it:
        <a :href="DECISIONS_URL" class="text-accent">{{ decisions }} so far</a>.
      </p>
      <p class="mt-4 text-ui text-fg-muted">
        Want to talk about it? I'm on
        <a href="https://github.com/Miguel-Galrito" class="text-accent">GitHub</a>.
      </p>
    </Reveal>
  </SiteLayout>
</template>
