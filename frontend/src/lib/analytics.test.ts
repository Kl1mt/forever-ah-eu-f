import { describe, expect, it } from 'vitest'
import { effectPct, fanPoints, heatCells, howLabel, realmShiftHours, tzOffsetMinutes, zWord } from '@/lib/analytics'
import type { ForecastResponse } from '@/lib/api'

const winter = new Date('2026-12-16T12:00:00Z')
const summer = new Date('2027-07-01T12:00:00Z')

describe('time zones', () => {
  it('reads offsets', () => {
    expect(tzOffsetMinutes('Europe/Paris', winter)).toBe(60)
    expect(tzOffsetMinutes('Europe/Paris', summer)).toBe(120)
    expect(tzOffsetMinutes('UTC', winter)).toBe(0)
    expect(tzOffsetMinutes('Asia/Kolkata', winter)).toBe(330)
  })
  it('shifts realm bins into whole-hour zones only', () => {
    expect(realmShiftHours('Europe/Berlin', winter)).toBe(0)
    expect(realmShiftHours('Europe/London', winter)).toBe(-1)
    expect(realmShiftHours('America/New_York', summer)).toBe(-6)
    expect(realmShiftHours('Asia/Kolkata', winter)).toBeNull()
  })
})

describe('heat map cells', () => {
  const effects = Array.from({ length: 168 }, (_, k) => (k === 0 ? Math.log(1.1) : 0))
  const n = Array(168).fill(4)

  it('places a weekly profile and outlines both windows', () => {
    const cells = heatCells(effects, n, 168, 166, 10, 3)
    expect(cells[0]).toMatchObject({ day: 0, hour: 0, n: 4 })
    expect(cells[0].pct).toBeCloseTo(10)
    // buy window wraps from Sunday 22:00 into Monday 00:00
    expect(cells.filter((c) => c.window === 'buy').map((c) => [c.day, c.hour])).toEqual([
      [0, 0],
      [6, 22],
      [6, 23],
    ])
    expect(cells.filter((c) => c.window === 'sell').map((c) => c.hour)).toEqual([10, 11, 12])
  })

  it('repeats daily windows on every day and shifts into the viewer zone', () => {
    const cells = heatCells(effects, n, 24, 17, 5, 3, -1)
    expect(cells.filter((c) => c.window === 'buy')).toHaveLength(21)
    expect(cells.filter((c) => c.window === 'sell')).toHaveLength(21)
    // realm Monday 00:00 is Sunday 23:00 one hour west
    expect(cells[0]).toMatchObject({ day: 6, hour: 23 })
    expect(cells.find((c) => c.window === 'buy' && c.day === 0)?.hour).toBe(16)
  })

  it('labels hours', () => {
    expect(howLabel(66, 168)).toBe('Wed 18:00')
    expect(howLabel(0, 168, -1)).toBe('Sun 23:00')
    expect(howLabel(17, 24)).toBe('17:00')
    expect(howLabel(0, 24, -1)).toBe('23:00')
    expect(effectPct(0)).toBe(0)
  })
})

describe('forecast fan', () => {
  const q = (m: number) => ({ p10: m - 2, p25: m - 1, p50: m, p75: m + 1, p90: m + 2 })
  const f: ForecastResponse = {
    sku_id: 1,
    house_id: 111,
    as_of: '2026-12-16T12:00:00Z',
    any_skill: true,
    insufficient: false,
    horizons: [
      { h: 6, target_ts: 'a', model: q(110), naive: q(100), skill: true },
      { h: 24, target_ts: 'b', model: q(120), naive: q(100), skill: false },
      { h: 72, target_ts: 'c', model: null, naive: q(100), skill: false },
      { h: 168, target_ts: 'd', model: q(90), naive: null, skill: false },
    ],
  }
  it('uses the model only where it has skill, else the naive band', () => {
    expect(fanPoints(f).map((p) => [p.h, p.source, p.q.p50])).toEqual([
      [6, 'model', 110],
      [24, 'naive', 100],
      [72, 'naive', 100],
    ])
  })
  it('words z', () => {
    expect(zWord(-2)).toBe('cheap')
    expect(zWord(0.3)).toBe('normal')
    expect(zWord(1.5)).toBe('expensive')
  })
})
