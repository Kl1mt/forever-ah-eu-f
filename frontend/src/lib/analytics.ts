// Pure helpers for the P07 statistics on the Item and Market pages (spec 06).
import type { ForecastResponse, Quantiles, Regime, Tier } from '@/lib/api'

export const REALM_TZ = 'Europe/Paris'
export const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

/** Offset of `tz` from UTC in minutes at `at`. */
export function tzOffsetMinutes(tz: string, at: Date): number {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: tz,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).formatToParts(at)
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value)
  const local = Date.UTC(get('year'), get('month') - 1, get('day'), get('hour'), get('minute'))
  const utc = Math.floor(at.getTime() / 60_000) * 60_000
  return Math.round((local - utc) / 60_000)
}

/** Whole hours to add to a realm-time bin to get the viewer's time, or null when the
 * difference is not a whole number of hours (the heat map then stays in realm time). */
export function realmShiftHours(viewerTz: string, at: Date = new Date()): number | null {
  const diff = tzOffsetMinutes(viewerTz, at) - tzOffsetMinutes(REALM_TZ, at)
  return diff % 60 === 0 ? diff / 60 : null
}

/** Log effect to percent: exp(e) - 1. */
export const effectPct = (e: number) => (Math.exp(e) - 1) * 100

export interface HeatCell {
  day: number // 0 = Monday, in the shown time zone
  hour: number
  pct: number
  n: number
  window: 'buy' | 'sell' | null
}

/** The 168 cells of the heat map. `effects` are indexed by realm hour of week; `shift`
 * moves them into the viewer's time zone. Buy and sell windows are the three hours
 * from `buy` and `sell`; for a daily cycle (`cycle` 24) they recur on every day. */
export function heatCells(
  effects: number[],
  n: number[],
  cycle: number,
  buy: number | null,
  sell: number | null,
  windowHours: number,
  shift = 0,
): HeatCell[] {
  const inWindow = (start: number | null, how: number) => {
    if (start == null) return false
    const k = how % cycle
    for (let i = 0; i < windowHours; i++) if ((start + i) % cycle === k) return true
    return false
  }
  return effects.map((e, how) => {
    const shown = (((how + shift) % 168) + 168) % 168
    return {
      day: Math.floor(shown / 24),
      hour: shown % 24,
      pct: effectPct(e),
      n: n[how] ?? 0,
      window: inWindow(buy, how) ? 'buy' : inWindow(sell, how) ? 'sell' : null,
    }
  })
}

/** "Wed 18:00" for an hour of week, "18:00" for an hour of day, in the shown zone. */
export function howLabel(how: number, cycle: number, shift = 0): string {
  const h = (((how + shift) % cycle) + cycle) % cycle
  const hh = `${String(h % 24).padStart(2, '0')}:00`
  return cycle === 168 ? `${DAYS[Math.floor(h / 24)]} ${hh}` : hh
}

export interface FanPoint {
  h: number
  ts: string
  q: Quantiles
  source: 'model' | 'naive'
}

/** The band per horizon: the model's quantiles where it has skill, else the naive band
 * (spec 06 section 5: no directional statement without skill). */
export function fanPoints(f: ForecastResponse): FanPoint[] {
  const out: FanPoint[] = []
  for (const h of f.horizons) {
    if (h.skill && h.model) out.push({ h: h.h, ts: h.target_ts, q: h.model, source: 'model' })
    else if (h.naive) out.push({ h: h.h, ts: h.target_ts, q: h.naive, source: 'naive' })
  }
  return out
}

export const TIER_HELP: Record<Tier, string> = {
  A: 'Tier A: at least 100 gold and 20 units sold a day',
  B: 'Tier B: at least 10 gold and 5 units sold a day',
  C: 'Tier C: at least one unit sold a day',
  D: 'Tier D: rarely sold, or sales unknown',
}

export const REGIME_HELP: Record<Regime, string> = {
  falling: 'Falling: the 7-day trend is below -2% a day',
  flat: 'Flat: the 7-day trend is within ±2% a day',
  rising: 'Rising: the 7-day trend is above +2% a day',
}

/** |z| from which the app calls a price cheap or expensive. */
export const Z_WORD = 1.5

/** z text with a word: cheap at -Z_WORD or below, expensive at +Z_WORD or above. */
export function zWord(z: number): string {
  return z <= -Z_WORD ? 'cheap' : z >= Z_WORD ? 'expensive' : 'normal'
}
