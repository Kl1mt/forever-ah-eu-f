// G1 review: what the trade form sends. Linked into wt/frontend/src/lib/.
// cd wt/frontend && npx vitest run src/lib/ledger.g1.test.ts
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { parseGold } from './format'
import { toLocalInput, tradeBody, type TradeFormState } from './ledger'

// The state `TradeDialog` starts with (components/TradeForm.tsx:49-64) ...
const defaults: TradeFormState = {
  sku_id: null, side: 'buy', house_id: 111, to_house: null, qty: '', price_mode: 'unit', price: '',
  cut: '', when: '', strategy: '', note: '', opp_id: null, move_to: null,
}

describe('G1: the body the trade form sends', () => {
  it('g1-3: a move carries no unit_price and no total (the API then answers 400)', () => {
    const r = tradeBody({ ...defaults, sku_id: 1, side: 'move', house_id: 117, to_house: 111, qty: '5' })
    expect(r).toEqual({ body: { side: 'move', house_id: 117, sku_id: 1, qty: 5, to_house: 111 } })
  })

  it('g1-2: the edit form is not given the opportunity id, so the PUT body has none', () => {
    const src = readFileSync(new URL('../pages/Inventory.tsx', import.meta.url), 'utf8')
    const fn = /function editInit\(t: Trade\): TradeFormInit \{[\s\S]*?\n\}/.exec(src)?.[0] ?? ''
    expect(fn).toContain('strategy: t.strategy')
    // FAILS when fixed in the form: today editInit names no opp_id
    expect(fn).toContain('opp_id')
  })

  it('g1-4: an edit sends the time cut to the minute', () => {
    const stored = '2026-12-10T12:00:37.123Z'
    const r = tradeBody({ ...defaults, sku_id: 1, qty: '10', price: '1', when: toLocalInput(stored) })
    expect('body' in r && r.body.ts).toBe(stored) // FAILS: 2026-12-10T12:00:00.000Z
  })

  it('to check: a decimal comma is read as a thousands separator', () => {
    expect(parseGold('12,5')).not.toBe(1_250_000) // FAILS: "12,5" is 125 g, not 12.5 g
  })
})
