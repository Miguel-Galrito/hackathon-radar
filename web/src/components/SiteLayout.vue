<script setup lang="ts">
import { Github } from 'lucide-vue-next'
import { MotionConfig } from 'motion-v'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { REPO } from '../content/numbers'
import { href, type Page } from '../lib/links'

defineProps<{ page: Page }>()

const NAV: { page: Page; label: string }[] = [
  { page: 'ranking', label: 'Ranking' },
  { page: 'method', label: 'Method' },
  { page: 'health', label: 'Health' },
]

// O único momento de movimento do site: o cabeçalho encolhe para uma pílula (DESIGN.md).
const scrolled = ref(false)
const onScroll = () => {
  scrolled.value = window.scrollY > 24
}
onMounted(() => {
  onScroll()
  window.addEventListener('scroll', onScroll, { passive: true })
})
onBeforeUnmount(() => window.removeEventListener('scroll', onScroll))
</script>

<template>
  <div class="min-h-dvh flex flex-col">
    <a
      href="#main"
      class="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:bg-surface-raised focus:px-3 focus:py-2 focus:rounded-md text-ui"
      >Skip to content</a
    >
    <header class="fixed inset-x-0 top-0 z-40 flex justify-center pointer-events-none pt-3">
      <nav
        aria-label="Main"
        class="pointer-events-auto flex items-center justify-between gap-3 sm:gap-6 rounded-full pl-3 pr-2 sm:px-4 h-11 transition-[width,background-color,box-shadow] duration-500 ease-emphasized"
        :class="
          scrolled
            ? 'w-[min(100%-1.5rem,32rem)] bg-surface-raised/90 backdrop-saturate-150 shadow-(--shadow-overlay)'
            : 'w-[min(100%-1.5rem,64rem)] bg-transparent'
        "
      >
        <a :href="href('home')" class="flex shrink-0 items-center gap-2 text-ui font-semibold text-fg no-underline" aria-label="Hackathon Radar, home">
          <svg viewBox="0 0 32 32" class="size-5" aria-hidden="true">
            <rect width="32" height="32" rx="8" class="fill-fg" />
            <circle cx="16" cy="16" r="9" fill="none" stroke-width="1.6" class="stroke-bg" opacity=".45" />
            <circle cx="16" cy="16" r="4.5" fill="none" stroke-width="1.6" class="stroke-bg" opacity=".7" />
            <path d="M16 16 L23.5 9.5" stroke-width="1.8" stroke-linecap="round" class="stroke-bg" />
            <circle cx="16" cy="16" r="1.6" class="fill-bg" />
          </svg>
          <span class="hidden sm:inline">Hackathon Radar</span>
        </a>
        <ul class="flex items-center gap-0.5 sm:gap-1 text-ui">
          <li v-for="n in NAV" :key="n.page">
            <a
              :href="href(n.page)"
              class="rounded-full px-2.5 py-1.5 no-underline transition-colors duration-200"
              :class="page === n.page ? 'text-fg bg-surface' : 'text-fg-muted hover:text-fg'"
              :aria-current="page === n.page ? 'page' : undefined"
              >{{ n.label }}</a
            >
          </li>
          <li>
            <a
              :href="REPO"
              class="flex items-center rounded-full p-1.5 text-fg-muted hover:text-fg transition-colors duration-200"
              aria-label="Code on GitHub"
              ><Github class="size-4" aria-hidden="true"
            /></a>
          </li>
        </ul>
      </nav>
    </header>

    <main id="main" class="flex-1 pt-28 pb-20">
      <MotionConfig reduced-motion="user">
        <slot />
      </MotionConfig>
    </main>

    <footer class="site-w border-t border-border py-8 text-meta text-fg-muted flex flex-wrap gap-x-4 gap-y-1">
      <span>Built by Miguel Galrito in Lisbon.</span>
      <a :href="REPO" class="hover:text-fg">Code and every measurement on GitHub</a>
      <a :href="href('health')" class="hover:text-fg">Pipeline health</a>
      <slot name="footer" />
    </footer>
  </div>
</template>
