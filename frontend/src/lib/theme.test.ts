import { describe, expect, it } from 'vitest'
import { healthInterval, homeStream, processedMark } from '@/lib/live'
import { areaFade, parseColor, resolveColor, resolveTokens, tok } from '@/lib/theme'
import type { StreamHealth } from '@/lib/api'

const vars: Record<string, string> = { pos: '#45dba0', line: 'rgb(255 255 255 / 0.06)', short: '#fff' }
const read = (n: string) => vars[n] ?? ''

describe('chart tokens', () => {
  it('names a token, with or without an opacity', () => {
    expect(tok('pos')).toBe('var(--pos)')
    expect(tok('pos', 0.1)).toBe('var(--pos / 0.1)')
  })

  it('parses the forms index.css uses', () => {
    expect(parseColor('#45dba0')).toEqual([69, 219, 160, 1])
    expect(parseColor('#fff')).toEqual([255, 255, 255, 1])
    expect(parseColor('rgb(255 255 255 / 0.06)')).toEqual([255, 255, 255, 0.06])
    expect(parseColor('red')).toBeNull()
  })

  it('resolves a token to a colour the canvas understands', () => {
    expect(resolveColor(tok('pos'), read)).toBe('#45dba0')
    expect(resolveColor(tok('pos', 0.5), read)).toBe('rgba(69,219,160,0.5)')
    expect(resolveColor(tok('line', 0.5), read)).toBe('rgba(255,255,255,0.03)')
    expect(resolveColor('transparent', read)).toBe('transparent')
    expect(resolveColor('3 var(--pos)', read)).toBe('3 var(--pos)') // only a whole string is a token
  })

  it('resolves at any depth and keeps functions and other values', () => {
    const fmt = () => 'x'
    const out = resolveTokens(
      { series: [{ lineStyle: { color: tok('pos') }, areaStyle: { color: areaFade('pos') }, data: [1, null, 'a'], formatter: fmt }], n: 2 },
      read,
    )
    expect(out.series[0].lineStyle.color).toBe('#45dba0')
    expect(out.series[0].areaStyle.color.colorStops[1].color).toBe('rgba(69,219,160,0)')
    expect(out.series[0].data).toEqual([1, null, 'a'])
    expect(out.series[0].formatter).toBe(fmt)
    expect(out.n).toBe(2)
  })
})

const stream = (house_id: number, kind: StreamHealth['kind'], processed_at: string | null, flows_done = true): StreamHealth => ({
  house_id,
  kind,
  latest_ts: processed_at,
  processed_at,
  flows_done,
})

describe('live data age', () => {
  const streams = [
    stream(111, 'commodities', '2026-12-16T00:04:21Z'),
    stream(111, 'auctions', '2026-12-16T00:04:17Z'),
    stream(114, 'auctions', '2026-12-16T01:04:30Z', false),
  ]

  it('shows the home house, auctions first', () => {
    expect(homeStream(streams, 111)?.kind).toBe('auctions')
    expect(homeStream(streams, 114)?.house_id).toBe(114)
    expect(homeStream(streams, 999)?.house_id).toBe(111) // unknown house: the first stream
    expect(homeStream([], 111)).toBeUndefined()
  })

  it('the processed mark is the newest finished snapshot', () => {
    expect(processedMark(streams)).toBe('2026-12-16T00:04:21Z') // 114 has no flows yet
    expect(processedMark([])).toBeNull()
  })

  it('asks faster around the expected snapshot', () => {
    const due = '2026-12-16T01:03:54Z'
    const at = (iso: string) => new Date(iso).getTime()
    expect(healthInterval(due, at('2026-12-16T00:30:00Z'))).toBe(60_000)
    expect(healthInterval(due, at('2026-12-16T01:02:30Z'))).toBe(20_000)
    expect(healthInterval(due, at('2026-12-16T01:10:00Z'))).toBe(20_000)
    expect(healthInterval(due, at('2026-12-16T01:30:00Z'))).toBe(60_000)
    expect(healthInterval(undefined, 0)).toBe(60_000)
  })
})

describe('one-shot animations', () => {
  it('plays nothing before the first change, then alternates so each change restarts it', async () => {
    const { oneShot } = await import('@/lib/motion')
    expect([0, 1, 2, 3].map((n) => oneShot(n, 'a', 'b'))).toEqual(['', 'a', 'b', 'a'])
  })
})
