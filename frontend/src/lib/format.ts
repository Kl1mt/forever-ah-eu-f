// Display formatting. Money arrives as integer copper (1g = 100s = 10,000c) and is only
// split into units here; nothing is ever computed in float.

export const COPPER_PER_SILVER = 100
export const COPPER_PER_GOLD = 10_000

export interface GoldParts {
  negative: boolean
  gold: number
  silver: number
  copper: number
}

export function goldParts(copper: number): GoldParts {
  if (!Number.isSafeInteger(copper)) throw new RangeError(`not an integer copper amount: ${copper}`)
  const negative = copper < 0
  const abs = Math.abs(copper)
  return {
    negative,
    gold: Math.floor(abs / COPPER_PER_GOLD),
    silver: Math.floor((abs % COPPER_PER_GOLD) / COPPER_PER_SILVER),
    copper: abs % COPPER_PER_SILVER,
  }
}

const groupGold = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })

/**
 * `12g 34s 56c`. Leading zero units are dropped; units after the first shown one are
 * padded to two digits (`1g 05s 00c`). Gold gets thousands separators. With `compact`,
 * amounts of 1,000 gold or more show gold only (`1,234g`).
 */
export function formatGold(copper: number, opts: { compact?: boolean } = {}): string {
  const p = goldParts(copper)
  const sign = p.negative ? '-' : ''
  const pad = (n: number) => String(n).padStart(2, '0')
  if (p.gold > 0) {
    if (opts.compact && p.gold >= 1000) return `${sign}${groupGold.format(p.gold)}g`
    return `${sign}${groupGold.format(p.gold)}g ${pad(p.silver)}s ${pad(p.copper)}c`
  }
  if (p.silver > 0) return `${sign}${p.silver}s ${pad(p.copper)}c`
  return `${sign}${p.copper}c`
}

/** Minutes between an ISO time and now, or null. */
export function ageMinutes(iso: string | null | undefined, now: number = Date.now()): number | null {
  if (!iso) return null
  const t = Date.parse(iso)
  if (Number.isNaN(t)) return null
  return (now - t) / 60_000
}

/** `just now`, `42 min`, `3 h 05 min`, `2 d 4 h`. Negative ages (in the future) read `in …`. */
export function formatDuration(minutes: number): string {
  const future = minutes < 0
  const m = Math.abs(Math.round(minutes))
  let text: string
  if (m < 1) return future ? 'in under a minute' : 'just now'
  if (m < 60) text = `${m} min`
  else if (m < 48 * 60) text = `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')} min`
  else text = `${Math.floor(m / 1440)} d ${Math.floor((m % 1440) / 60)} h`
  return future ? `in ${text}` : text
}

const integer = new Intl.NumberFormat('en-US')

export function formatInt(n: number | null | undefined): string {
  return n == null ? '–' : integer.format(n)
}

export function formatBytes(n: number | null | undefined): string {
  if (n == null) return '–'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let v = n
  let i = 0
  while (Math.abs(v) >= 1024 && i < units.length - 1) {
    v /= 1024
    i += 1
  }
  return `${i === 0 ? v : v.toFixed(v < 10 ? 2 : 1)} ${units[i]}`
}

/** Share 0..1 as a percentage. */
export function formatPct(share: number | null | undefined, digits = 1): string {
  return share == null ? '–' : `${(share * 100).toFixed(digits)}%`
}

/** A UTC ISO time in the user's time zone (browser default, or the one given). */
export function formatTime(
  iso: string | null | undefined,
  opts: { timeZone?: string; withDate?: boolean } = {},
): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '–'
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: opts.timeZone,
    year: opts.withDate === false ? undefined : 'numeric',
    month: opts.withDate === false ? undefined : '2-digit',
    day: opts.withDate === false ? undefined : '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(d)
}

/**
 * Parse a gold amount typed by the user into integer copper, without floats:
 * `1500`, `1,500`, `12.5` (gold with up to four decimals), or `12g 34s 56c` in any
 * subset. Returns null for anything else.
 */
export function parseGold(input: string): number | null {
  const s = input.trim().toLowerCase().replace(/,/g, '')
  if (s === '') return null
  const plain = /^(\d+)(?:\.(\d{1,4}))?$/.exec(s)
  if (plain) {
    const frac = (plain[2] ?? '').padEnd(4, '0')
    return Number(plain[1]) * COPPER_PER_GOLD + Number(frac)
  }
  const units = /^(?:(\d+)\s*g)?\s*(?:(\d+)\s*s)?\s*(?:(\d+)\s*c)?$/.exec(s)
  if (units && (units[1] || units[2] || units[3])) {
    const [g, sv, c] = [units[1], units[2], units[3]].map((x) => Number(x ?? 0))
    if (sv > 99 || c > 99) return null
    return g * COPPER_PER_GOLD + sv * COPPER_PER_SILVER + c
  }
  return null
}

/** Units per day with one decimal under 10. */
export function formatRate(v: number | null | undefined): string {
  if (v == null) return '–'
  return v < 10 ? v.toFixed(1) : Math.round(v).toLocaleString('en-US')
}

/** Days of supply: listed quantity / sold per day. Zero sales with enough history is ∞. */
export function formatDays(days: number | null | undefined, soldPerDay: number | null | undefined): string {
  if (days == null) return soldPerDay === 0 ? '∞' : '–'
  if (days < 1) return `${Math.max(1, Math.round(days * 24))} h`
  return days < 10 ? `${days.toFixed(1)} d` : `${Math.round(days)} d`
}
