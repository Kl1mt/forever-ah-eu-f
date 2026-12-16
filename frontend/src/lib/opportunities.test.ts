import { describe, expect, it } from 'vitest'
import type { Opportunity } from '@/lib/api'
import { durationLabel, formatDaysToSell, shoppingList, sumCopper } from '@/lib/opportunities'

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
    const rows = [opp({}), opp({ name: 'Bracers', suffix_name: 'of the Bear', qty: 1, max_buy_price: 123_456 })]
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
