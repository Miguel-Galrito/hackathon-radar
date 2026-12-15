export type Page = 'home' | 'ranking' | 'method' | 'health'

const PATHS: Record<Page, string> = {
  home: '',
  ranking: 'ranking/',
  method: 'method/',
  health: 'health/',
}

/** Link para uma página do site, com o `base` do Vite (/hackathon-radar/). */
export function href(page: Page, hash = ''): string {
  return `${import.meta.env.BASE_URL}${PATHS[page]}${hash}`
}
