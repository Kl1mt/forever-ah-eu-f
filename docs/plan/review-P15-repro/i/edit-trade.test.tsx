// Review P15 area i: what the browser sends when a stored trade is opened in the edit form
// and saved without a change.
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { InventoryPage } from '@/pages/Inventory'
import { mockApi, SETTINGS, show, type Call } from './harness'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

// A buy logged with "I bought this" on a cross-house plan: the API stores the buy and a
// move with the same time (api/ledger.py:312, `replace(t, side="move", ...)`).
const TS = '2026-12-18T14:05:37.482913Z'
const BUY = {
  trade_id: 41,
  ts: TS,
  house_id: 111,
  sku_id: 1,
  side: 'buy',
  qty: 5,
  unit_price: 12_000,
  total: 60_000,
  cut: 0,
  cut_computed: false,
  strategy: 'route',
  opp_id: 9001,
  batch: null,
  to_house: null,
  note: '',
  source: 'form',
  name: 'Item 1',
}
const MOVE = { ...BUY, trade_id: 42, side: 'move', unit_price: 0, total: 0, opp_id: null, to_house: 114 }

function routes(url: string, method: string): unknown {
  if (method !== 'GET') return { trade_id: 0 }
  if (url.startsWith('/api/settings')) return SETTINGS
  if (url.startsWith('/api/positions')) return { user_id: 1, items: [], totals: { cost_basis: 0, liquidation: 0, fair: 0 }, wallet: { set: null, estimated: null }, net_worth: null }
  if (url.startsWith('/api/trades')) return { user_id: 1, items: [MOVE, BUY], total: 2, limit: 25, offset: 0 }
  if (url.startsWith('/api/pnl')) return { group: 'day', from: '2026-11-19', to: '2026-12-18', rows: [], total: 0 }
  if (url.startsWith('/api/networth')) return { points: [], wallet_set: false }
  if (url.startsWith('/api/advice-scores')) return { user_id: 1, items: [], totals: { pred_profit: 0, realized: 0 } }
  return {}
}

async function editAndSave(row: number): Promise<Call> {
  const calls = mockApi(routes)
  show(<InventoryPage />)
  await screen.findAllByLabelText('Edit trade')
  // let every query of the page settle, then take the buttons that are on screen now
  await waitFor(() => expect(calls.filter((c) => c.url.startsWith('/api/pnl')).length).toBe(3))
  await new Promise((r) => setTimeout(r, 100))
  fireEvent.click(screen.getAllByLabelText('Edit trade')[row])
  fireEvent.click(await screen.findByRole('button', { name: 'Save' }))
  await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
  return calls.find((c) => c.method === 'PUT')!
}

describe('i-2: the edit form of a trade', () => {
  it('sends the link to the opportunity back (opp_id), since PUT /api/trades replaces the whole row', async () => {
    const put = await editAndSave(1) // the buy
    expect(put.url).toBe('/api/trades/41')
    expect((put.body as { opp_id?: number }).opp_id).toBe(9001)
  })
})

describe('i-3: the edit form of a trade', () => {
  it('sends the stored time back unchanged when the user did not touch it', async () => {
    const put = await editAndSave(0) // the move
    expect(put.url).toBe('/api/trades/42')
    const sent = (put.body as { ts?: string }).ts
    // Either no `ts` (keep the stored one) or the same instant.
    expect(sent === undefined || new Date(sent).getTime() === new Date(TS).getTime()).toBe(true)
  })
})
