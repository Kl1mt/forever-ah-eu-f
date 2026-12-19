// Review P15 area i (i-8): the range of "Realized profit" on the Inventory page. The API's
// `from` is a realm day (Europe/Paris, `api/ledger.py:744-750`) and its range ends on the
// realm's today; the page builds `from` from the UTC date.
import { cleanup, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { realmDay } from '@/lib/done'
import { daysBefore } from '@/lib/ledger'
import { InventoryPage } from '@/pages/Inventory'
import { mockApi, SETTINGS, show } from './harness'

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('i-8: "30 days" asks for 30 realm days at half past midnight realm time', async () => {
  // 00:30 on 19 December in Paris (23:30 UTC on the 18th): the realm's today is the 19th.
  vi.setSystemTime(new Date('2026-12-18T23:30:00Z'))
  expect(realmDay()).toBe('2026-12-19')
  const calls = mockApi((url) => {
    if (url.startsWith('/api/settings')) return SETTINGS
    if (url.startsWith('/api/positions')) return { user_id: 1, items: [], totals: { cost_basis: 0, liquidation: 0, fair: 0 }, wallet: { set: null, estimated: null }, net_worth: null }
    if (url.startsWith('/api/trades')) return { user_id: 1, items: [], total: 0, limit: 25, offset: 0 }
    if (url.startsWith('/api/pnl')) return { group: 'day', from: '2026-11-19', to: '2026-12-19', rows: [], total: 0 }
    if (url.startsWith('/api/networth')) return { points: [], wallet_set: false }
    if (url.startsWith('/api/advice-scores')) return { user_id: 1, items: [], totals: { pred_profit: 0, realized: 0 } }
    return {}
  })
  show(<InventoryPage />)
  await screen.findByTestId('profit')
  await waitFor(() => expect(calls.some((c) => c.url.startsWith('/api/pnl?group=day'))).toBe(true))
  const from = new URL(calls.find((c) => c.url.startsWith('/api/pnl?group=day'))!.url, 'http://x').searchParams.get('from')
  // 30 realm days ending today (the 19th) start on 20 November, as the Dashboard counts
  // them (`daysBefore(to, n - 1)`) and as the API does when `from` is left out.
  expect(from).toBe(daysBefore('2026-12-19', 29))
})
