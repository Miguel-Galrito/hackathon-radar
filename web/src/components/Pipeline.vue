<script setup lang="ts">
// O pipeline como linha temporal (DESIGN.md): ponto com contorno, título, pormenor.
// Mesma informação do docs/arquitetura.html, sem animação.
const STAGES = [
  {
    title: '13 public sources',
    tech: 'APIs, JSON inside HTML, RSS',
    text: 'Unstop, Devfolio, Luma, MLH, Kaggle, Hackster, Zindi, dev.events and others. Each source has its terms read and recorded before any data is published.',
  },
  {
    title: 'Ingest',
    tech: 'Go · one HTTP client for all sources',
    text: 'Rate limit per host, robots.txt, retries with Retry-After. A run that returns 0 items, or 3× the last run, fails instead of writing.',
  },
  {
    title: 'SQLite',
    tech: 'the contract between Go and Python',
    text: 'Go owns the schema and writes raw snapshots, events and runs. Python writes only its own tables, enforced by an SQLite authorizer on its connection.',
  },
  {
    title: 'Enrich',
    tech: 'Python · LightGBM · Gemini',
    text: 'A LightGBM model predicts how many people will submit. An LLM extracts eligibility, team size and hours with a quote per field, and removes events that are not hackathons or are closed to Portugal.',
  },
  {
    title: 'Rank',
    tech: 'Python · rank-v3',
    text: 'Expected euros per person per hour, with every factor stored next to the score, so each position can be explained.',
  },
  {
    title: 'Publish',
    tech: 'GitHub Actions, every morning',
    text: 'This site (facts only), my private Google Sheet with personal decisions, and a health page with every run.',
  },
]
</script>

<template>
  <ol class="relative">
    <li v-for="(s, i) in STAGES" :key="s.title" class="relative grid grid-cols-[1.25rem_1fr] gap-x-4 pb-7 last:pb-0">
      <span
        v-if="i < STAGES.length - 1"
        class="absolute left-[0.59rem] top-5 bottom-0 w-px bg-border"
        aria-hidden="true"
      />
      <span class="mt-1.5 size-3 rounded-full border-2 border-fg-faint bg-bg" aria-hidden="true" />
      <div>
        <p class="text-ui font-semibold text-fg">
          {{ s.title }} <span class="ml-1 font-normal text-fg-muted">{{ s.tech }}</span>
        </p>
        <p class="mt-1 text-ui text-fg-secondary">{{ s.text }}</p>
      </div>
    </li>
  </ol>
</template>
