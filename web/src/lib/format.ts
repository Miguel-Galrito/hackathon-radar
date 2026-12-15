// Formatação para o site (inglês, D72). As horas são as de Lisboa: é onde o radar vive.
const TZ = 'Europe/Lisbon'

const dayFmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const dayYearFmt = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})
const stampFmt = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: TZ,
})
const int = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 })
const one = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 1 })

/** "2027-01-04" (dia de Lisboa) → "4 Jan" ou "4 Jan 2027". */
export function day(iso: string | null, withYear = false): string {
  if (!iso) return '—'
  const d = new Date(`${iso}T00:00:00Z`)
  return (withYear ? dayYearFmt : dayFmt).format(d)
}

export function span(a: string | null, b: string | null): string {
  if (!a && !b) return '—'
  if (!a) return `until ${day(b, true)}`
  if (!b || a === b) return day(a, true)
  const sameYear = a.slice(0, 4) === b.slice(0, 4)
  return `${day(a, !sameYear)} – ${day(b, true)}`
}

/** Um instante UTC → "15 Dec, 15:16" em Lisboa. */
export function stamp(iso: string | null): string {
  if (!iso) return '—'
  return stampFmt.format(new Date(iso))
}

export function ago(iso: string | null, now = Date.now()): string {
  if (!iso) return '—'
  const min = Math.round((now - new Date(iso).getTime()) / 60000)
  if (min < 2) return 'just now'
  if (min < 60) return `${min} min ago`
  const h = Math.round(min / 60)
  if (h < 48) return `${h} h ago`
  return `${Math.round(h / 24)} days ago`
}

export function money(amount: number | null | undefined, currency?: string | null): string {
  if (amount == null) return '—'
  const s = int.format(amount)
  return currency ? `${s} ${currency}` : s
}

export function eur(v: number | null | undefined): string {
  return v == null ? '—' : `€${int.format(v)}`
}

export function num(v: number | null | undefined, digits = 1): string {
  if (v == null) return '—'
  return digits === 0 ? int.format(v) : one.format(v)
}

export function pct(v: number | null | undefined): string {
  if (v == null) return '—'
  return `${one.format(v * 100)}%`
}

export function ms(v: number | null | undefined): string {
  if (v == null) return '—'
  if (v < 1000) return `${v} ms`
  if (v < 60_000) return `${one.format(v / 1000)} s`
  const m = Math.floor(v / 60000)
  const s = Math.round((v % 60000) / 1000)
  return `${m} min ${s} s`
}

export function score(v: number | null | undefined): string {
  if (v == null) return '—'
  return v >= 10 ? one.format(v) : v.toFixed(2)
}
