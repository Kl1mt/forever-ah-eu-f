import { describe, expect, it } from 'vitest'
import { buyKey, craftKey, readDone, realmDay, SALES_A_DAY, salesToDo, todoCount, validTicks } from '@/lib/done'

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

// After an import of the whole stock the sell list has a row for every kind of goods.
describe('salesToDo', () => {
  const sells = Array.from({ length: 74 }, (_, n) => `sell:111:${n}`)
  it('is the best ten rows', () => {
    expect(SALES_A_DAY).toBe(10)
    expect(salesToDo(sells, [])).toEqual(sells.slice(0, 10))
    expect(salesToDo(sells.slice(0, 3), [])).toEqual(sells.slice(0, 3))
  })
  it('no next row takes the place of a sale that was ticked, so the ten can be finished', () => {
    // the first was sold out and has left the list, the third is ticked and still there
    const done = ['buy:111:6@x', 'sell:111:0', 'sell:111:2']
    const rows = salesToDo(sells.slice(1), done)
    expect(rows).toEqual([1, 3, 4, 5, 6, 7, 8, 9].map((n) => `sell:111:${n}`))
    expect(todoCount(rows, done)).toEqual({ done: 3, total: 11 }) // ten sales and the buy
  })
  it('more than ten ticked sales leave nothing to do', () => {
    const done = sells.slice(0, 12)
    expect(salesToDo(sells, done)).toEqual([])
    expect(todoCount([], done)).toEqual({ done: 12, total: 12 })
  })
})

// The user's answer Q12: a tick belongs to the offer it was set on. When the plan later
// offers a new buy of the same item (a row of a newer snapshot), that row is open.
describe('buyKey', () => {
  const at5 = { buy_house: 111, sku_id: 6, snapshot_ts: '2026-12-16T05:02:32Z' }
  const at6 = { ...at5, snapshot_ts: '2026-12-16T06:02:31Z' }
  it('is the same for the row the tick was set on, whatever else of it changed', () => {
    expect(buyKey(at5)).toBe(buyKey({ ...at5 }))
    expect(buyKey(at5)).toBe('buy:111:6@2026-12-16T05:02:32Z')
  })
  it('differs for a new offer of the same item from a later snapshot, and for another house', () => {
    expect(buyKey(at6)).not.toBe(buyKey(at5))
    expect(buyKey({ ...at5, buy_house: 114 })).not.toBe(buyKey(at5))
  })
  it('the old tick still counts as done beside the new open row', () => {
    const ticked = [buyKey(at5)]
    expect(todoCount([buyKey(at5), 'sell:111:3'], ticked)).toEqual({ done: 1, total: 2 })
    expect(todoCount([buyKey(at6), 'sell:111:3'], ticked)).toEqual({ done: 1, total: 3 })
  })
})

// A logged cast is left out by the API, so a craft row with a cooldown is always still to do.
describe('craftKey', () => {
  const free = { characters: 2, waiting: 0, ready_at: null, cast_at: null, recipe: null, shared: true, by: null, made: 0, full_until: null }
  const one = { ...free, waiting: 1, ready_at: '2026-12-28T10:00:00Z', cast_at: '2026-12-26T11:00:00Z', recipe: 'Transmute: Arcanite', by: 'ledger' as const, made: 1 }
  const row = { buy_house: 111, recipe_id: 9840, sku_id: 5 }
  it('is one key a day without a cooldown', () => {
    expect(craftKey(row)).toBe('craft:111:9840')
    expect(craftKey({ ...row, recipe_id: null })).toBe('craft:111:5')
  })
  it('one of two casts logged: the other one is open, the first counts as done', () => {
    const ticked = [craftKey({ ...row, cooldown: free })]
    const left = craftKey({ ...row, cooldown: one })
    expect(ticked).not.toContain(left)
    expect(todoCount([left], ticked)).toEqual({ done: 1, total: 2 })
  })
  it('the second of three casts written down with the time of the first is a tick of its own', () => {
    const [first, second] = [1, 2].map((waiting) => craftKey({ ...row, cooldown: { ...one, characters: 3, waiting } }))
    expect(second).not.toBe(first)
  })
  it('a tick counts only for a craft with a cooldown that is not in the plan', () => {
    const [now, before] = [craftKey({ ...row, cooldown: one }), craftKey({ ...row, cooldown: free })]
    expect(validTicks([before, now, 'buy:111:6@x'], [{ ...row, cooldown: one }])).toEqual([before, 'buy:111:6@x'])
    expect(validTicks([before, now], [])).toEqual([before, now])
    expect(validTicks([craftKey(row)], [row])).toEqual([craftKey(row)]) // no cooldown: a tick for the day
  })
  it('an hour later the hourly transmute is offered again', () => {
    expect(craftKey({ ...row, cooldown: { ...one, waiting: 0, ready_at: null } })).not.toBe(craftKey({ ...row, cooldown: free }))
  })
})
