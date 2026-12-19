// The Inventory page's pure parts (review P15, areas G1, i and L).
import { describe, expect, it } from 'vitest'
import type { Trade } from '@/lib/api'
import { tradeBody, type TradeFormState } from '@/lib/ledger'
import { boughtInit } from '@/components/TradeForm'
import { editInit } from '@/pages/Inventory'

/** The state `TradeDialog` starts with, before the page's `init` is laid over it. */
const defaults: TradeFormState = {
  sku_id: null,
  side: 'buy',
  house_id: 111,
  to_house: null,
  qty: '',
  price_mode: 'unit',
  price: '',
  cut: '',
  when: '',
  strategy: '',
  note: '',
  opp_id: null,
  move_to: null,
}

// A buy logged with "I bought this": stored with seconds and its opportunity.
const BUY: Trade = {
  trade_id: 41,
  ts: '2026-12-18T14:05:37.482913Z',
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
  realized: null,
  craft_cost: null,
  name: 'Item 1',
}

/** What the edit form sends for `t` after the user changed `patch`. */
function saved(t: Trade, patch: Partial<TradeFormState> = {}) {
  const r = tradeBody({ ...defaults, ...editInit(t), ...patch })
  if (!('body' in r)) throw new Error(r.error)
  return r.body
}

describe('the edit form of a trade (g1-4 = i-3, g1-2 = i-2)', () => {
  it('sends no time when the user did not touch it, so the trade keeps its seconds', () => {
    expect(saved(BUY, { note: 'typo fixed' })).toEqual({ side: 'buy', house_id: 111, sku_id: 1, qty: 5, total: 60_000, strategy: 'route', note: 'typo fixed' })
  })
  it('sends no time when the field was emptied (the API keeps the stored time)', () => {
    expect(saved(BUY, { when: '' }).ts).toBeUndefined()
  })
  it('sends the time the user typed', () => {
    expect(saved(BUY, { when: '2026-12-17T09:30' }).ts).toBe(new Date('2026-12-17T09:30').toISOString())
  })
  it('names no opportunity: the API keeps the trade’s own', () => {
    expect(saved(BUY).opp_id).toBeUndefined()
  })
  it('keeps the time of a trade of the second 02:30 on the day the clocks go back', () => {
    const tz = process.env.TZ
    process.env.TZ = 'Europe/Berlin'
    try {
      // 01:30 UTC is the second 02:30 in Berlin; the field's text reads back as 00:30 UTC.
      const t = { ...BUY, ts: '2026-10-25T01:30:00Z' }
      expect(editInit(t).when).toBe('2026-10-25T02:30')
      expect(new Date('2026-10-25T02:30').toISOString()).toBe('2026-10-25T00:30:00.000Z')
      expect(saved(t).ts).toBeUndefined()
    } finally {
      process.env.TZ = tz
    }
  })
})

describe('"I bought this" (answer to question 11 of the review)', () => {
  // A dip of 5 units: the book has 3 at 1g and 2 at 1g 20s, so the plan's limit is
  // 1g 20s and its cost 5g 40s.
  const plan = { opp_id: 9001, sku_id: 1, name: 'Item 1', quality: 1, icon: null, strategy: 'dip' as const, buy_house: 111, sell_house: 111, qty: 5, buy_cost: 54_000, max_buy_price: 12_000 }
  const sent = (patch: Partial<TradeFormState> = {}) => {
    const r = tradeBody({ ...defaults, ...boughtInit(plan), ...patch })
    if (!('body' in r)) throw new Error(r.error)
    return r.body
  }
  it('starts with the plan’s limit as the price each, not the plan’s cost as a total', () => {
    const init = boughtInit(plan)
    expect([init.qty, init.price_mode, init.price]).toEqual(['5', 'unit', '1g 20s 00c'])
    expect(init.context).toContain('5g 40s 00c for all of them')
  })
  it('logs 3 of 5 at the price each when only the quantity is changed', () => {
    // before: { qty: 3, total: 54_000 }, three units at the cost of five
    expect(sent({ qty: '3' })).toEqual({ side: 'buy', house_id: 111, sku_id: 1, qty: 3, unit_price: 12_000, strategy: 'dip', opp_id: 9001 })
  })
  it('still takes a total when the user switches the price to "total"', () => {
    expect(sent({ price_mode: 'total', price: '5g 40s' })).toMatchObject({ qty: 5, total: 54_000 })
  })
})
