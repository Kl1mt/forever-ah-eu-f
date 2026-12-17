import { describe, expect, it } from 'vitest'
import type { ReadinessResponse } from '@/lib/api'
import { daysLeft, formatHistoryDays, readinessSentence } from '@/lib/readiness'

// The day counts are whatever the API sends (the analytics constants); the text must
// repeat them, never its own numbers. Odd values prove nothing is typed in.
const r: ReadinessResponse = {
  house: 111,
  first_ts: '2026-12-15T13:03:00Z',
  as_of: '2026-12-17T13:03:00Z',
  days: 2.5,
  covered_min: 12,
  rules: { covered_min: 12, fv_min_days: 3, fv_days: 7, vol_min_points: 48, rate_min_hours: 48, min_daily_days: 10, min_weekly_days: 21 },
  milestones: [
    { id: 'now', days: 0, reached: true },
    { id: 'sales', days: 2, reached: true },
    { id: 'fair_value', days: 4.25, reached: false },
    { id: 'weekly_cycle', days: 33, reached: false },
  ],
  next: 'fair_value',
}

describe('readiness text', () => {
  it('formats history lengths', () => {
    expect(formatHistoryDays(0)).toBe('under an hour')
    expect(formatHistoryDays(5 / 24)).toBe('5 hours')
    expect(formatHistoryDays(1)).toBe('1 day')
    expect(formatHistoryDays(2.58)).toBe('2.5 days')
  })

  it('counts whole days left, at least one', () => {
    expect(daysLeft(r, 4.25)).toBe(2)
    expect(daysLeft(r, 3.5)).toBe(1)
    expect(daysLeft(r, 2.5)).toBe(1)
  })

  it('names the next milestone with the API thresholds', () => {
    expect(readinessSentence(r, 'Alliance')).toBe(
      'Alliance has 2.5 days of price history. Next, after 4.25 days (about 2 more days): fair value and z; dip and route flips; crafting at fair value; sell advice.',
    )
    expect(readinessSentence({ ...r, next: null }, 'Alliance')).toContain('Every statistic has enough history')
  })
})
