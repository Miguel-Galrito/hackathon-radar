import { type Component, createApp } from 'vue'
import './style.css'

export function mountPage(page: Component): void {
  createApp(page).mount('#app')
}
