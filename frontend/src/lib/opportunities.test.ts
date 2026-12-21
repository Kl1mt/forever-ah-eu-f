import { describe, expect, it } from 'vitest'
import type { Opportunity } from '@/lib/api'
import { durationLabel, VISIT_GAP_MS, firstSeen, formatDaysToSell, isNew, nextVisit, shoppingList, sumCopper } from '@/lib/opportunities'

function opp(p: Partial<Opportunity>): Opportunity {
  return {
    opp_id: 1,
    generated_at: '',
    snapshot_ts: '',
    strategy: 'dip',
    buy_house: 111,
    sell_house: 111,
    sku_id: 1,
    qty: 25,
    max_buy_price: 826,
    buy_cost: 16_500,
    sell_price: 1000,
    exp_profit: 5932,
    cons_profit: 2535,
    roi: 0.3595,
    days_to_sell: 0.7875,
    confidence: 0.4371,
    score: 0.0853,
    details: {},
    item_id: 2589,
    name: 'Linen Cloth',
    quality: 1,
    icon: null,
    icon_status: null,
    class_id: 7,
    class_name: null,
    subclass_id: null,
    subclass_name: null,
    item_level: null,
    bonus_key: '',
    suffix_name: null,
    ...p,
  }
}

describe('shoppingList', () => {
  it('writes Item name; quantity; max price per line', () => {
    // The second row is another item (its own ids): lines are merged by item, and the
    // fixture's defaults are those of Linen Cloth.
    const rows = [opp({}), opp({ sku_id: 2, item_id: 9801, bonus_key: '1182', name: 'Bracers', suffix_name: 'of the Bear', qty: 1, max_buy_price: 123_456 })]
    expect(shoppingList(rows)).toBe('Linen Cloth; 25; 8s 26c\nBracers of the Bear; 1; 12g 34s 56c')
  })
  it('groups by buy house when the rows span houses', () => {
    const rows = [opp({}), opp({ buy_house: 117, sell_house: 111, qty: 3 })]
    expect(shoppingList(rows)).toBe('# Alliance\nLinen Cloth; 25; 8s 26c\n\n# Blackwater\nLinen Cloth; 3; 8s 26c')
  })
  it('expands craft rows into their reagents, merges shared ones and lists vendor goods last', () => {
    const shopping = [
      { item_id: 1, source: 'ah' as const, qty: 15, cost: 1700, limit: 120, name: 'Synthetic Ore' },
      { item_id: 2, source: 'vendor' as const, qty: 5, cost: 250, limit: null, name: 'Synthetic Flux' },
    ]
    const craft = opp({ strategy: 'craft', name: 'Synthetic Blade', qty: 5, details: { recipe: 'Synthetic Blade', shopping } })
    expect(shoppingList([craft])).toBe('Synthetic Ore; 15; 1s 20c\n\n# Vendor\nSynthetic Flux; 5; 50c')
    const other = opp({ strategy: 'craft', details: { shopping: [{ ...shopping[0], qty: 3, limit: 130 }] } })
    expect(shoppingList([craft, other, opp({})])).toBe(
      'Synthetic Ore; 18; 1s 30c\nLinen Cloth; 25; 8s 26c\n\n# Vendor\nSynthetic Flux; 5; 50c',
    )
  })
  // "To check" of the review: lines were merged by the item's name, so two different items
  // that read the same (two rolls of "Bracers of the Bear") became one line with the
  // quantities added under the higher of the two limits.
  it('keeps two different items with the same name apart, each under its own limit', () => {
    const bear = { name: 'Bracers', suffix_name: 'of the Bear', item_id: 9801, qty: 1 }
    const rows = [opp({ ...bear, sku_id: 51, bonus_key: '1182', max_buy_price: 50_000 }), opp({ ...bear, sku_id: 52, bonus_key: '1185', max_buy_price: 120_000 })]
    expect(shoppingList(rows)).toBe('Bracers of the Bear; 1; 5g 00s 00c\nBracers of the Bear; 1; 12g 00s 00c')
  })
  it('still merges the same item: a reagent of two crafts, and a reagent that is also bought as a flip', () => {
    const cloth = { item_id: 2589, source: 'ah' as const, qty: 10, cost: 9_000, limit: 900, name: 'Linen Cloth' }
    const craft = opp({ strategy: 'craft', sku_id: 77, item_id: 2996, name: 'Bolt of Linen Cloth', details: { shopping: [cloth] } })
    expect(shoppingList([opp({}), craft])).toBe('Linen Cloth; 35; 9s 00c')
    // Two items that only share the name are not the same reagent.
    const twin = opp({ strategy: 'craft', sku_id: 78, item_id: 2997, details: { shopping: [{ ...cloth, item_id: 99_999, qty: 2, limit: 100 }] } })
    expect(shoppingList([craft, twin])).toBe('Linen Cloth; 10; 9s 00c\nLinen Cloth; 2; 1s 00c')
  })
  it('is empty for no rows', () => {
    expect(shoppingList([])).toBe('')
  })
})

describe('formatting', () => {
  it('names durations and days to sell', () => {
    expect(durationLabel(1440)).toBe('24 h')
    expect(durationLabel(120)).toBe('2 h')
    expect(formatDaysToSell(0)).toBe('at once')
    expect(formatDaysToSell(0.7875)).toBe('19 h')
    expect(formatDaysToSell(2.25)).toBe('2.3 d')
  })
  it('sums copper as integers', () => {
    expect(sumCopper([opp({}), opp({ buy_cost: 1 })], 'buy_cost')).toBe(16_501)
  })
})

describe('new since the last visit', () => {
  const run = '2026-12-21T12:05:00Z'
  const old = { first_seen: '2026-12-20T08:05:00Z', generated_at: run }
  const fresh = { first_seen: run, generated_at: run }
  const before = Date.parse('2026-12-21T09:00:00Z')

  it('marks what appeared after the visit before this one', () => {
    expect(isNew(old, before)).toBe(false)
    expect(isNew(fresh, before)).toBe(true)
    expect(isNew({ first_seen: '2026-12-21T10:05:00Z', generated_at: run }, before)).toBe(true)
  })

  it('without an earlier visit marks the rows of the newest run', () => {
    expect(isNew(old, null)).toBe(false)
    expect(isNew(fresh, null)).toBe(true)
  })

  it('reads a row without first_seen as first seen when it was generated', () => {
    expect(firstSeen({ first_seen: null, generated_at: run })).toBe(Date.parse(run))
    expect(isNew({ generated_at: run }, before)).toBe(true)
  })

  it('keeps a visit while the list is looked at, and starts one after a break', () => {
    const t = Date.parse('2026-12-21T12:00:00Z')
    expect(nextVisit(null, t)).toEqual({ before: null, seen: t })
    // a reload 5 minutes later: the same visit, the marks stay
    expect(nextVisit({ before: 100, seen: t }, t + 5 * 60_000)).toEqual({ before: 100, seen: t + 5 * 60_000 })
    expect(nextVisit({ before: 100, seen: t }, t + VISIT_GAP_MS)).toEqual({ before: 100, seen: t + VISIT_GAP_MS })
    // back after three hours: what came since the last look is new
    expect(nextVisit({ before: 100, seen: t }, t + 180 * 60_000)).toEqual({ before: t, seen: t + 180 * 60_000 })
  })
})
