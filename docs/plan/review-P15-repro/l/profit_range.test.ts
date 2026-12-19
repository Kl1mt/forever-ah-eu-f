// L-1: the "N days" range of the Inventory profit card starts on a UTC date, while the
// server bins profit by realm day (Europe/Paris). Between 00:00 and 01:00 realm time in
// winter (00:00 to 02:00 in summer) the range holds N + 1 realm days.
//
// Run from the worktree's frontend directory (the file is copied to src/ for the run):
//   npx vitest run src/l_profit_range.test.ts
import { afterEach, describe, expect, it, vi } from 'vitest'
import { realmDay } from '@/lib/done'
import { daysBefore } from '@/lib/ledger'

// The three lines of ProfitCard in pages/Inventory.tsx (lines 340 to 342), verbatim.
function fromOfProfitCard(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() - (days - 1))
  return d.toISOString().slice(0, 10)
}

// What the server counts as "the last N realm days" (api/ledger.py `_range`).
const realmFrom = (days: number) => daysBefore(realmDay(), days - 1)

afterEach(() => vi.useRealTimers())

describe('profit card range start', () => {
  it('agrees with the realm day at noon', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-19T11:00:00Z'))
    expect(fromOfProfitCard(30)).toBe(realmFrom(30))
  })

  it('agrees with the realm day at 00:30 realm time (23:30 UTC the day before)', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-18T23:30:00Z')) // 2026-12-19 00:30 in Paris
    expect(realmDay()).toBe('2026-12-19')
    // 30 realm days ending today start on 2026-11-20; the card asks for 2026-11-19: 31 days
    expect(fromOfProfitCard(30)).toBe(realmFrom(30))
  })
})
