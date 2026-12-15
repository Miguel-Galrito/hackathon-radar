<script setup lang="ts">
import { ChevronDown } from 'lucide-vue-next'
import { AnimatePresence, Motion } from 'motion-v'
import { computed } from 'vue'
import { FORMAT } from '../content/fields'
import type { RadarEvent, Source } from '../lib/data'
import { day, money, score, span } from '../lib/format'
import WhyFormula from './WhyFormula.vue'

const props = defineProps<{ event: RadarEvent; source: Source | undefined; open: boolean; fxDay: string }>()
defineEmits<{ toggle: [] }>()

const e = computed(() => props.event)
const where = computed(() => {
  const f = e.value.format ? FORMAT[e.value.format] : 'Not stated'
  return e.value.location ? `${f}, ${e.value.location}` : f
})
const prize = computed(() => (e.value.prize ? money(e.value.prize.amount, e.value.prize.currency) : 'No cash prize'))
const closing = computed(() => e.value.status === 'closing' && e.value.days_left != null)
const closingText = computed(() => {
  const d = e.value.days_left
  if (d == null) return ''
  return d <= 0 ? 'closes today' : d === 1 ? 'closes tomorrow' : `closes in ${d} days`
})
const panelId = computed(() => `why-${e.value.position}`)
</script>

<template>
  <li class="border-b border-border">
    <button
      type="button"
      class="rank-grid grid w-full cursor-pointer items-baseline gap-x-4 py-3.5 text-left transition-colors duration-200 hover:bg-bg-subtle rounded-md px-2"
      :aria-expanded="open"
      :aria-controls="panelId"
      @click="$emit('toggle')"
    >
      <span class="text-ui tnum text-fg-muted [grid-area:n]">{{ e.position }}</span>
      <span class="min-w-0 [grid-area:name]">
        <span class="block text-ui font-medium text-fg">{{ e.name }}</span>
        <span class="mt-0.5 block text-meta text-fg-muted">
          {{ source?.label ?? e.source }}<template v-if="e.kind === 'ml_competition'"> · ML competition</template>
        </span>
      </span>
      <span class="hidden md:block text-ui text-fg-secondary [grid-area:dates]">{{ span(e.starts_on, e.ends_on) }}</span>
      <span class="hidden md:block text-ui text-fg-secondary [grid-area:where]">{{ where }}</span>
      <span class="hidden md:block text-ui tnum text-fg-secondary [grid-area:prize]">{{ prize }}</span>
      <span class="hidden md:block text-ui text-fg-secondary [grid-area:deadline]">
        {{ day(e.deadline) }}
        <span v-if="closing" class="block text-meta text-warn">{{ closingText }}</span>
      </span>
      <span class="text-ui tnum font-semibold text-fg text-right [grid-area:score]">{{ score(e.score) }}</span>
      <ChevronDown
        class="size-4 self-center text-fg-faint transition-transform duration-300 ease-emphasized [grid-area:chev]"
        :class="open ? 'rotate-180' : ''"
        aria-hidden="true"
      />
      <!-- Ecrãs estreitos: os factos numa linha por baixo do nome. -->
      <span class="md:hidden text-meta text-fg-secondary [grid-area:meta]">
        {{ where }} · {{ prize }} · deadline {{ day(e.deadline) }}
        <span v-if="closing" class="text-warn"> · {{ closingText }}</span>
      </span>
    </button>
    <AnimatePresence :initial="false">
      <Motion
        v-if="open"
        :id="panelId"
        :initial="{ height: 0, opacity: 0 }"
        :animate="{ height: 'auto', opacity: 1 }"
        :exit="{ height: 0, opacity: 0 }"
        :transition="{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }"
        class="overflow-hidden"
      >
        <div class="pb-4">
          <WhyFormula :event="e" :source-label="source?.label ?? e.source" :fx-day="fxDay" />
          <p v-if="source?.credit && source.credit_url" class="mt-2 text-meta text-fg-muted">
            Listed <a :href="source.credit_url" class="hover:text-fg">{{ source.credit }}</a>
          </p>
        </div>
      </Motion>
    </AnimatePresence>
  </li>
</template>
