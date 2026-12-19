import { describe, expect, it } from 'vitest'
import { USE_A_POINT } from './format'
import { adviceLabel, daysBefore, editCut, importDuplicates, optionDays, rangeStart, tradeBody, valuedPart, type TradeFormState } from './ledger'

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
  // i-1: 1,5 was sent as 15 gold (unit_price 150000).
  it('refuses a price or a cut with a decimal comma and says to use a point', () => {
    for (const price of ['1,5', '12,50', '0,07']) expect(tradeBody({ ...base, price }), price).toEqual({ error: USE_A_POINT })
    expect(tradeBody({ ...base, side: 'sell', cut: '0,5' })).toEqual({ error: USE_A_POINT })
    expect(tradeBody({ ...base, price: '1,500' })).toMatchObject({ body: { unit_price: 15_000_000 } })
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

describe('editCut', () => {
  // Review finding D1-1: the edit form sent the stored cut back, so a sale whose price or
  // house was changed kept the cut of the old total.
  const sale = { ...base, side: 'sell' as const, qty: '1', price_mode: 'total' as const }
  it('leaves a computed cut empty, so the edited sale is sent without a cut', () => {
    const cut = editCut({ side: 'sell', cut: 5_000, cut_computed: true })
    expect(cut).toBe('')
    expect(tradeBody({ ...sale, price: '20g', cut })).toEqual({
      body: { side: 'sell', house_id: 111, sku_id: 7, qty: 1, total: 200_000 },
    })
  })
  it('shows a cut the user typed and sends it back', () => {
    const cut = editCut({ side: 'sell', cut: 4_000, cut_computed: false })
    expect(cut).toBe('40s 00c')
    expect(tradeBody({ ...sale, price: '20g', cut })).toMatchObject({ body: { total: 200_000, cut: 4_000 } })
  })
  it('is empty for every other side', () => {
    expect(editCut({ side: 'buy', cut: 0, cut_computed: true })).toBe('')
    expect(editCut({ side: 'vendor_sell', cut: 0, cut_computed: false })).toBe('')
  })
})

describe('helpers', () => {
  it('labels advice and counts days back', () => {
    expect(adviceLabel(null)).toBeNull()
    expect(daysBefore('2026-03-01', 1)).toBe('2026-02-28')
    expect(daysBefore('2026-12-16', 29)).toBe('2026-11-17')
  })
})

describe('optionDays', () => {
  // Review finding g1-15: an option without a sale plan showed "0.0" days.
  it('shows the days of a sale plan, "now" for the vendor and a dash without a plan', () => {
    expect(optionDays({ name: 'fair', q: 0.8, expected_days: 1.26 })).toBe('1.3')
    expect(optionDays({ name: 'vendor', q: null, expected_days: 0 })).toBe('now')
    expect(optionDays({ name: 'now', q: null, expected_days: 0 })).toBe('–')
  })
})

describe('valuedPart', () => {
  // Review finding l-2: the Inventory tiles showed the cost of unpriced positions as a value.
  it('says whether a total is a price, partly the cost, or only the cost', () => {
    expect(valuedPart(0, 1000)).toBe('all')
    expect(valuedPart(undefined, 1000)).toBe('all')
    expect(valuedPart(200, 1200)).toBe('part')
    expect(valuedPart(1000, 1000)).toBe('none')
    expect(valuedPart(0, 0)).toBe('all')
  })
})

describe('importDuplicates', () => {
  // The user's answer to question 8 of the P15 review: "Check" names the repeats.
  const tail = 'already in your ledger (same time, house, item, type, quantity and total). Import adds'
  it('says nothing when no row of the file is in the ledger', () => {
    expect(importDuplicates(5, 0)).toBeNull()
    expect(importDuplicates(5, undefined)).toBeNull()
  })
  it('counts the rows that are already in the ledger', () => {
    expect(importDuplicates(5, 2)).toBe(`2 of the 5 rows are ${tail} them a second time.`)
    expect(importDuplicates(5, 1)).toBe(`1 of the 5 rows is ${tail} it a second time.`)
    expect(importDuplicates(5, 5)).toBe(`All 5 rows are ${tail} them a second time.`)
    expect(importDuplicates(1, 1)).toBe(`This row is ${tail} it a second time.`)
  })
})

describe('rangeStart', () => {
  // Review findings i-8 = l-1: the Inventory profit card cut its start to the UTC date,
  // so "30 days" held 31 realm days in the first hour (two in summer) of a realm day.
  it('counts back from the realm day, also just after midnight realm time', () => {
    // 00:30 on 19 December in Paris is 23:30 UTC on the 18th
    expect(rangeStart(30, new Date('2026-12-18T23:30:00Z'))).toBe('2026-11-20')
    expect(rangeStart(30, new Date('2026-12-19T11:00:00Z'))).toBe('2026-11-20')
    expect(rangeStart(30, new Date('2026-12-18T22:30:00Z'))).toBe('2026-11-19')
    // summer time: 00:30 on 2 July in Paris is 22:30 UTC on 1 July
    expect(rangeStart(7, new Date('2026-07-01T22:30:00Z'))).toBe('2026-06-26')
    expect(rangeStart(1, new Date('2026-07-01T22:30:00Z'))).toBe('2026-07-02')
  })
  it('is the start the API takes when `from` is left out (to minus days minus 1)', () => {
    expect(rangeStart(30, new Date('2026-12-18T23:30:00Z'))).toBe(daysBefore('2026-12-19', 29))
  })
})
