import { describe, expect, it } from 'vitest'
import { readDone, realmDay, todoCount } from '@/lib/done'

describe('realmDay', () => {
  it('is the day in Europe/Paris', () => {
    expect(realmDay(new Date('2026-12-17T22:59:00Z'))).toBe('2026-12-17')
    expect(realmDay(new Date('2026-12-17T23:00:00Z'))).toBe('2026-12-18') // midnight in Paris (UTC+1)
    expect(realmDay(new Date('2026-07-01T22:00:00Z'))).toBe('2026-07-02') // summer time (UTC+2)
  })
})

describe('readDone', () => {
  const raw = JSON.stringify({ user: 1, day: '2026-12-18', keys: ['buy:111:6', 7, 'sell:111:3'] })
  it('returns the ticks of the same user and day', () => {
    expect(readDone(raw, 1, '2026-12-18')).toEqual(['buy:111:6', 'sell:111:3'])
  })
  it('drops another day, another user and broken data', () => {
    expect(readDone(raw, 1, '2026-12-19')).toEqual([])
    expect(readDone(raw, 2, '2026-12-18')).toEqual([])
    expect(readDone('{', 1, '2026-12-18')).toEqual([])
    expect(readDone(null, 1, '2026-12-18')).toEqual([])
  })
})

describe('todoCount', () => {
  it('counts a ticked row that left the plan in the total', () => {
    expect(todoCount(['a', 'b', 'c'], [])).toEqual({ done: 0, total: 3 })
    expect(todoCount(['a', 'b', 'c'], ['a'])).toEqual({ done: 1, total: 3 })
    expect(todoCount(['b', 'c'], ['a', 'b'])).toEqual({ done: 2, total: 3 })
  })
})
