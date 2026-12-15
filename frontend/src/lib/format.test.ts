import { describe, expect, it } from 'vitest'
import { ageMinutes, formatBytes, formatDuration, formatGold, formatPct, goldParts, parseGold } from './format'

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
})
