import { describe, expect, it } from 'vitest'
import { adviceLabel, daysBefore, tradeBody, type TradeFormState } from './ledger'

const base: TradeFormState = {
  sku_id: 7,
  side: 'buy',
  house_id: 111,
  to_house: null,
  qty: '20',
  price_mode: 'unit',
  price: '1.5',
  cut: '',
  when: '',
  strategy: '',
  note: '',
  opp_id: null,
  move_to: null,
}

describe('tradeBody', () => {
  it('parses a buy at a unit price to copper', () => {
    expect(tradeBody(base)).toEqual({ body: { side: 'buy', house_id: 111, sku_id: 7, qty: 20, unit_price: 15_000 } })
  })
  it('takes a total and a sale cut in gold units', () => {
    const r = tradeBody({ ...base, side: 'sell', price_mode: 'total', price: '12g 50s', cut: '62s 50c' })
    expect(r).toEqual({ body: { side: 'sell', house_id: 111, sku_id: 7, qty: 20, total: 125_000, cut: 6_250 } })
  })
  it('keeps the opportunity and the route move', () => {
    const r = tradeBody({ ...base, opp_id: 42, move_to: 111, house_id: 117, strategy: 'route' })
    expect(r).toMatchObject({ body: { opp_id: 42, move_to: 111, house_id: 117, strategy: 'route' } })
  })
  it('rejects bad quantities and prices', () => {
    expect(tradeBody({ ...base, qty: '2.5' })).toEqual({ error: 'Quantity must be a whole number' })
    expect(tradeBody({ ...base, qty: '-3' })).toHaveProperty('error')
    expect(tradeBody({ ...base, price: 'abc' })).toHaveProperty('error')
    expect(tradeBody({ ...base, sku_id: null })).toEqual({ error: 'Pick an item' })
  })
  it('allows a write-off at 0 and a move without money', () => {
    expect(tradeBody({ ...base, side: 'adjust', qty: '-3', price: '' })).toEqual({
      body: { side: 'adjust', house_id: 111, sku_id: 7, qty: -3, unit_price: 0 },
    })
    expect(tradeBody({ ...base, side: 'move', price: '', to_house: 117 })).toEqual({
      body: { side: 'move', house_id: 111, sku_id: 7, qty: 20, to_house: 117 },
    })
    expect(tradeBody({ ...base, side: 'move', to_house: 111 })).toHaveProperty('error')
  })
})

describe('helpers', () => {
  it('labels advice and counts days back', () => {
    expect(adviceLabel(null)).toBeNull()
    expect(daysBefore('2026-03-01', 1)).toBe('2026-02-28')
    expect(daysBefore('2026-12-16', 29)).toBe('2026-11-17')
  })
})
