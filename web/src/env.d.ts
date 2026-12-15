/// <reference types="vite/client" />

/** D-número → âncora no docs/DECISOES.md do GitHub (vite.config.ts). */
declare const __DECISION_ANCHORS__: Record<string, string>

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<object, object, unknown>
  export default component
}
