<script setup lang="ts">
import { Motion } from 'motion-v'

// Entrada de secção: opacidade e 16 px, 0,5 s, uma vez (DESIGN.md). O
// prefers-reduced-motion é respeitado pelo MotionConfig do SiteLayout.
withDefaults(defineProps<{ as?: 'section' | 'div' | 'li'; delay?: number }>(), {
  as: 'section',
  delay: 0,
})
</script>

<template>
  <Motion
    :as="as"
    :initial="{ opacity: 0, y: 16 }"
    :while-in-view="{ opacity: 1, y: 0 }"
    :in-view-options="{ once: true, margin: '0px 0px -10% 0px' }"
    :transition="{ duration: 0.5, delay, ease: [0.22, 1, 0.36, 1] }"
  >
    <slot />
  </Motion>
</template>
