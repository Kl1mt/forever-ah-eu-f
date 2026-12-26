import { describe, expect, it } from 'vitest'
import { ageMinutes, formatBytes, formatDuration, formatGold, formatPct, goldAxis, goldError, goldParts, MAX_COPPER, parseGold, TOO_MUCH_GOLD, USE_A_POINT } from './format'

describe('formatGold', () => {
  it('formats the P05 reference amounts', () => {
    expect(formatGold(0)).toBe('0c')
    expect(formatGold(99)).toBe('99c')
    expect(formatGold(100)).toBe('1s 00c')
    expect(formatGold(10_000)).toBe('1g 00s 00c')
    expect(formatGold(1_234_567)).toBe('123g 45s 67c')
  })

  it('formats negatives with a leading minus', () => {
    expect(formatGold(-1)).toBe('-1c')
    expect(formatGold(-99)).toBe('-99c')
    expect(formatGold(-100)).toBe('-1s 00c')
    expect(formatGold(-10_000)).toBe('-1g 00s 00c')
    expect(formatGold(-1_234_567)).toBe('-123g 45s 67c')
  })

  it('groups gold and pads inner units', () => {
    expect(formatGold(12_345_678_901)).toBe('1,234,567g 89s 01c')
    expect(formatGold(10_501)).toBe('1g 05s 01c')
    expect(formatGold(12_345_678_901, { compact: true })).toBe('1,234,567g')
    expect(formatGold(9_990_000, { compact: true })).toBe('999g 00s 00c')
    expect(formatGold(-10_000_000, { compact: true })).toBe('-1,000g')
  })

  it('rejects non-integer copper', () => {
    expect(() => formatGold(1.5)).toThrow(RangeError)
    expect(() => goldParts(Number.NaN)).toThrow(RangeError)
  })
})

describe('goldAxis', () => {
  it('names the unit of every number on an axis, odd amounts from 10 gold up as whole gold', () => {
    const amounts = [0, 20, -84, 250, 99_999, 100_000, -300_000, 1_234_567, 40_000_000]
    expect(amounts.map(goldAxis)).toEqual(['0', '20c', '-84c', '2s 50c', '9g 99s 99c', '10g', '-30g', '123g', '4,000g'])
  })
  it('keeps the steps of a narrow axis apart: 45g to 46g is not 45g four times', () => {
    expect([450_000, 452_000, 454_000, 456_000, 10_005_000].map(goldAxis)).toEqual(['45g', '45g 20s', '45g 40s', '45g 60s', '1,000g 50s'])
  })
  it('leaves empty units at the end out, not in the middle', () => {
    expect([25_000, 80_000, 7_000, -100, 20_005].map(goldAxis)).toEqual(['2g 50s', '8g', '70s', '-1s', '2g 00s 05c'])
  })
})

describe('time and size helpers', () => {
  it('ages and durations', () => {
    const now = Date.parse('2026-12-15T14:00:00Z')
    expect(ageMinutes('2026-12-15T13:03:00Z', now)).toBe(57)
    expect(ageMinutes(null, now)).toBeNull()
    expect(formatDuration(0.4)).toBe('just now')
    expect(formatDuration(57)).toBe('57 min')
    expect(formatDuration(75)).toBe('1 h 15 min')
    expect(formatDuration(3000)).toBe('2 d 2 h')
    expect(formatDuration(-12)).toBe('in 12 min')
  })

  it('bytes and percentages', () => {
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(9.8 * 1024 * 1024)).toBe('9.80 MB')
    expect(formatBytes(62 * 1024 ** 3)).toBe('62.0 GB')
    expect(formatPct(0.99994)).toBe('100.0%')
    expect(formatPct(null)).toBe('–')
  })
})

describe('parseGold', () => {
  it('reads plain and unit forms into copper', () => {
    expect(parseGold('1500')).toBe(15_000_000)
    expect(parseGold('1,500')).toBe(15_000_000)
    expect(parseGold('12.5')).toBe(125_000)
    expect(parseGold('0.0001')).toBe(1)
    expect(parseGold('12g 34s 56c')).toBe(123_456)
    expect(parseGold('5s')).toBe(500)
    expect(parseGold('0')).toBe(0)
  })
  it('rejects the rest', () => {
    for (const bad of ['', 'abc', '-5', '1.23456', '1s 100c', 'g']) expect(parseGold(bad)).toBeNull()
  })
  // Review i, "checked and right": typed gold becomes copper without a float.
  it('parses decimal gold exactly', () => {
    expect(parseGold('1.15')).toBe(11_500)
    expect(parseGold('0.07')).toBe(700)
    expect(parseGold('4.35')).toBe(43_500)
    expect(parseGold('1,234.5678')).toBe(12_345_678)
    expect(parseGold(' 12g 34s 56c ')).toBe(123_456)
    expect(parseGold('12g34s56c')).toBe(123_456)
  })
  it('rejects a sign, a space inside the number, an exponent and a dot without digits', () => {
    for (const bad of ['   ', '1 500', '+5', '1e3', '.5', '5.']) expect(parseGold(bad)).toBeNull()
  })
  it('reads back what formatGold prints', () => {
    for (const c of [0, 1, 99, 100, 9_999, 10_000, 10_001, 1_234_567, 12_345_678_901, 10 ** 15]) expect(parseGold(formatGold(c))).toBe(c)
  })
  // i-1 (= g1-14): a comma is read only where it groups thousands. One typed as the
  // decimal sign (1,5 for one and a half gold) was dropped, so 1,5 became 15 gold.
  it('takes a comma only where it groups thousands', () => {
    expect(parseGold('1,500')).toBe(15_000_000)
    expect(parseGold('1,234,567')).toBe(12_345_670_000)
    expect(parseGold('1,500.25')).toBe(15_002_500)
    expect(parseGold('1,234g 50s')).toBe(12_345_000)
  })
  it('refuses a comma typed as the decimal sign', () => {
    for (const bad of ['1,5', '12,5', '12,50', '0,07', '0,500', '1,2345', '1,50,000', '1500,5', '12,5g', '1,5g 20s', ',5', '5,', '1,,500', '12g 3,4s']) {
      expect(parseGold(bad), bad).toBeNull()
    }
  })
  // i-7: more than the API stores (10^15 copper) was returned as a number above 2^53,
  // which is no longer exact and makes goldParts throw.
  it('refuses more than the largest amount the API stores', () => {
    expect(MAX_COPPER).toBe(10 ** 15)
    expect(parseGold('100000000000')).toBe(10 ** 15)
    expect(parseGold('100,000,000,000g 00s 00c')).toBe(10 ** 15)
    for (const bad of ['100000000000.0001', '100000000001', '1000000000000', '900719925475', '100000000000g 1c', '9'.repeat(40)]) {
      expect(parseGold(bad), bad).toBeNull()
    }
  })
})

describe('goldError', () => {
  it('tells a decimal comma to use a point', () => {
    for (const text of ['1,5', '12,50', '0,07', ' 12,5 ', '12,5g', '1500,5']) expect(goldError(text, 'Enter a price'), text).toBe(USE_A_POINT)
    expect(USE_A_POINT).toContain('12.5')
  })
  it('says when the amount is too large', () => {
    expect(goldError('1000000000000', 'Enter a price')).toBe(TOO_MUCH_GOLD)
    expect(goldError('100,000,000,001', 'Enter a price')).toBe(TOO_MUCH_GOLD)
  })
  it('gives the form\'s own message for anything else', () => {
    for (const text of ['', 'abc', 'a,b', '-5', '1.23456']) expect(goldError(text, 'Enter a price'), text).toBe('Enter a price')
  })
})
