<script setup lang="ts">
import { CircleHelp } from 'lucide-vue-next'
import { PopoverArrow, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed } from 'vue'
import { FIELD } from '../content/fields'
import { href } from '../lib/links'

const props = defineProps<{ id: string }>()
const field = computed(() => FIELD[props.id])
</script>

<template>
  <PopoverRoot v-if="field">
    <PopoverTrigger
      class="inline-flex items-center justify-center rounded-full size-5 -my-1 text-fg-faint hover:text-fg-secondary transition-colors duration-200 cursor-pointer"
      :aria-label="`What is ${field.label}?`"
    >
      <CircleHelp class="size-3.5" aria-hidden="true" />
    </PopoverTrigger>
    <PopoverPortal>
      <PopoverContent
        side="bottom"
        :side-offset="6"
        :collision-padding="12"
        class="z-50 w-72 rounded-xl bg-surface-raised p-4 shadow-(--shadow-overlay) ring-1 ring-border text-ui text-fg-secondary normal-case tracking-normal font-normal"
      >
        <p class="font-semibold text-fg">{{ field.label }}</p>
        <p class="mt-1">{{ field.short }}</p>
        <p class="mt-2 text-meta text-fg-muted">
          {{ field.measured ? 'Trained and measured on data.' : 'A rule I chose, not a measurement.' }}
          <a :href="href('method', `#field-${field.id}`)" class="text-accent">More</a>
        </p>
        <PopoverArrow class="fill-surface-raised" />
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
