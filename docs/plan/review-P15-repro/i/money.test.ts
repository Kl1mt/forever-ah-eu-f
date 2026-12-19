// Review P15 area i: typed gold -> copper, and copper -> text, at the edges.
import { describe, expect, it } from 'vitest'
import { ruleParams, type RuleForm } from '@/lib/alerts'
import { formatGold, parseGold } from '@/lib/format'
import { tradeBody, type TradeFormState } from '@/lib/ledger'

const trade = (patch: Partial<TradeFormState>): TradeFormState => ({
  sku_id: 1,
  side: 'buy',
  house_id: 111,
  to_house: null,
  qty: '1',
  price_mode: 'unit',
  price: '',
  cut: '',
  when: '',
  strategy: '',
  note: '',
  opp_id: null,
  move_to: null,
  ...patch,
})

describe('checked and right', () => {
  it('parses decimal gold exactly (no float)', () => {
    expect(parseGold('1.15')).toBe(11_500)
    expect(parseGold('0.07')).toBe(700)
    expect(parseGold('4.35')).toBe(43_500)
    expect(parseGold('1,234.5678')).toBe(12_345_678)
    expect(parseGold('0.0001')).toBe(1)
    expect(parseGold(' 12g 34s 56c ')).toBe(123_456)
    expect(parseGold('12g34s56c')).toBe(123_456)
  })
  it('rejects negatives, empty, spaces inside a number, five decimals', () => {
    for (const bad of ['-1', '', '   ', '1 500', '1.23456', '+5', '1e3', '.5', '5.']) expect(parseGold(bad)).toBeNull()
  })
  it('round-trips what formatGold prints', () => {
    for (const c of [0, 1, 99, 100, 9_999, 10_000, 10_001, 1_234_567, 12_345_678_901, 10 ** 15])
      expect(parseGold(formatGold(c))).toBe(c)
  })
  it('formats the edges', () => {
    expect(formatGold(9_999)).toBe('99s 99c')
    expect(formatGold(10_000)).toBe('1g 00s 00c')
    expect(formatGold(-9_999)).toBe('-99s 99c')
    expect(formatGold(-0)).toBe('0c')
    expect(formatGold(9_999_999, { compact: true })).toBe('999g 99s 99c')
    expect(formatGold(10_000_000, { compact: true })).toBe('1,000g')
  })
})

describe('i-1: a comma typed as the decimal sign is read as a thousands separator', () => {
  it('reads 1,5 gold as 15 gold and 12,50 as 1,250 gold (expected: 1.5 / 12.5 gold, or a refusal)', () => {
    // What a user with a German, French, Dutch ... keyboard types for one and a half gold.
    const got = [parseGold('1,5'), parseGold('12,50'), parseGold('0,07')]
    // The right answers would be 15_000, 125_000 and 700 copper, or null (refused).
    expect(got).not.toEqual([150_000, 12_500_000, 70_000])
  })
  it('the trade form sends that price to the API', () => {
    const r = tradeBody(trade({ qty: '20', price: '1,5' }))
    expect('body' in r && r.body.unit_price).not.toBe(150_000)
  })
  it('the alert form treats the comma as a decimal sign for confidence and as a thousands separator for gold, in one dialog', () => {
    const form: RuleForm = {
      kind: 'opportunity',
      house_id: 111,
      sku_id: null,
      price: '',
      field: 'min',
      z: '',
      min_profit: '2,5',
      min_confidence: '0,6',
      strategy: '',
      gain_pct: '',
      loss_pct: '',
      falling: false,
      note: '',
    }
    const r = ruleParams(form)
    if (!('params' in r)) throw new Error('unexpected error')
    expect(r.params.min_confidence).toBe(0.6) // comma = decimal sign here
    expect(r.params.min_profit).not.toBe(250_000) // ... and 2,5 gold = 25 gold here
  })
})

describe('very large amounts', () => {
  it('parseGold returns a number that is no longer an exact integer', () => {
    const v = parseGold('1000000000000') // 13 digits of gold
    expect(Number.isSafeInteger(v)).toBe(true)
  })
})
