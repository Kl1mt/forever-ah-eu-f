// P12: words for what each length of history unlocks. The day counts come from the API
// (the analytics constants); nothing here states a number.
import type { MilestoneId, ReadinessResponse } from '@/lib/api'

export const MILESTONE_TEXT: Record<MilestoneId, string> = {
  now: 'Prices, order books and charts; vendor flips; crafting at today’s lowest listing',
  sales: 'Estimated sales per day, liquidity tiers and volatility',
  fair_value: 'Fair value and z; dip and route flips; crafting at fair value; sell advice',
  fair_value_full: 'Fair value over its full window',
  daily_cycle: 'Daily price patterns and cycle flips on them',
  weekly_cycle: 'Weekly price patterns and cycle flips on them',
}

/** "2.5 days", "1 day", "under an hour". */
export function formatHistoryDays(days: number): string {
  if (days < 1 / 24) return 'under an hour'
  if (days < 1) {
    const h = Math.floor(days * 24)
    return `${h} hour${h === 1 ? '' : 's'}`
  }
  const d = Math.floor(days * 10) / 10
  return `${d} day${d === 1 ? '' : 's'}`
}

/** Days left until a milestone, rounded up to whole days (at least 1 while not reached). */
export function daysLeft(r: Pick<ReadinessResponse, 'days'>, at: number): number {
  return Math.max(1, Math.ceil(at - r.days - 1e-9))
}

function lower(s: string): string {
  return s.charAt(0).toLowerCase() + s.slice(1)
}

/** One sentence for an empty or thin list: what is missing and when it arrives. */
export function readinessSentence(r: ReadinessResponse, houseName: string): string {
  const have = `${houseName} has ${formatHistoryDays(r.days)} of price history.`
  const next = r.milestones.find((m) => m.id === r.next)
  if (!next) return `${have} Every statistic has enough history; an item listed rarely can still lack its own.`
  const left = daysLeft(r, next.days)
  return `${have} Next, after ${next.days} days (about ${left} more day${left === 1 ? '' : 's'}): ${lower(MILESTONE_TEXT[next.id])}.`
}
