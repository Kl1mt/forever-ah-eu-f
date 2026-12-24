// Pure helpers of the Model page (spec 11, spec 09).
import type { Backtest, BacktestGroup, BacktestListRow, BacktestPart, DaysBucket, Profile } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { durationLabel, STRATEGY_LABEL } from '@/lib/opportunities'

export const PROFILE_LABEL: Record<Profile, string> = {
  conservative: 'Conservative',
  balanced: 'Balanced',
  aggressive: 'Aggressive',
}

export const PART_LABEL: Partial<Record<BacktestPart, string>> = {
  test: 'Reported part',
  all: 'Whole window',
  steady: 'Without pauses',
}

/** Fewer trades than this in one bucket of a calibration say next to nothing. */
export const MIN_BUCKET = 10

const SETTING_LABEL: Record<string, string> = {
  competition: 'competition',
  min_roi: 'minimum return',
  stale_fill: 'share still there',
}

/** The newest run that stands for the tool's advice with this profile and home house. */
export function newestStandard(rows: BacktestListRow[], profile: Profile, home: number, blackwater: boolean): BacktestListRow | undefined {
  return rows.find((r) => r.standard && r.profile === profile && r.home === home && r.blackwater === blackwater)
}

/** The run with the same question that sold only from the certain sales: the lower bound
 * for how much of a result rests on estimates. */
export function certainOnly(rows: BacktestListRow[], run: Backtest): BacktestListRow | undefined {
  return rows.find(
    (r) =>
      r.certain_only && r.profile === run.profile && r.home === run.home && r.budget === run.budget && r.blackwater === run.blackwater &&
      Object.keys(r.changed).length === 0 && r.start === run.start && r.until === run.until,
  )
}

/** A run in the list: number, profile, budget and what is special about it. */
export function runLabel(r: BacktestListRow): string {
  const extra = Object.entries(r.changed).map(([k, v]) => `${SETTING_LABEL[k] ?? k} ${v}`)
  if (r.certain_only) extra.push('certain sales only')
  if (!r.standard && !extra.length) extra.push(r.strategies.map((s) => STRATEGY_LABEL[s] ?? s).join(', '))
  if (r.own_recipes) extra.push('own professions')
  if (r.blackwater) extra.push('with Blackwater')
  return [`#${r.run_id}`, PROFILE_LABEL[r.profile], `${formatInt(Math.round(r.budget / 10_000))}g`, ...extra].join(' · ')
}

export function daysRange(b: DaysBucket): string {
  if (b.to == null) return `over ${b.from}`
  return b.from === 0 ? `under ${b.to}` : `${b.from}–${b.to}`
}

/** The sale-chance bucket as a range of percent: 0 is 0–10%. */
export const chanceRange = (bucket: number) => `${bucket * 10}–${bucket * 10 + 10}%`

export function groupName(g: Pick<BacktestGroup, 'strategy' | 'tier'>): string {
  const name = STRATEGY_LABEL[g.strategy] ?? g.strategy
  return g.tier ? `${name}, tier ${g.tier}` : name
}

/** `route:A` as the setting stores it, in words. */
export function keyName(key: string): string {
  const [strategy, tier] = key.split(':')
  return groupName({ strategy: strategy as BacktestGroup['strategy'], tier: tier === '-' ? null : tier })
}

export { durationLabel }
