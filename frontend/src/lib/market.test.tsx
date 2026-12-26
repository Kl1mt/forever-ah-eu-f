import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ChangePct } from '@/components/Change'
import { GOLD_AXIS } from '@/components/Chart'
import { iconUrl, PLACEHOLDER_ICON } from '@/components/ItemLink'
import { HOUSE_NAMES, type Opportunity } from '@/lib/api'
import { formatDays, formatRate, goldAxis } from '@/lib/format'
import { mockApi, SETTINGS, show } from '@/lib/testing'
import { buyLimitOn, depthOption } from '@/pages/Item'
import { historyOption, realmDay, soldPerHour } from '@/pages/ItemChart'
import { MarketPage } from '@/pages/Market'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('market formatting', () => {
  it('formats rates and days of supply', () => {
    expect(formatRate(null)).toBe('–')
    expect(formatRate(4.25)).toBe('4.3')
    expect(formatRate(1234.4)).toBe('1,234')
    expect(formatDays(null, null)).toBe('–')
    expect(formatDays(null, 0)).toBe('∞')
    expect(formatDays(0.25, 40)).toBe('6 h')
    expect(formatDays(3.14, 2)).toBe('3.1 d')
    expect(formatDays(42.6, 1)).toBe('43 d')
  })

  it('colours price changes', () => {
    render(<ChangePct value={0.123} />)
    expect(screen.getByText('+12.3%').className).toContain('text-pos')
    render(<ChangePct value={-0.05} />)
    expect(screen.getByText('-5.0%').className).toContain('text-neg')
    render(<ChangePct value={null} />)
    expect(screen.getByText('–')).toBeTruthy()
  })

  it('builds icon urls from the stored stem', () => {
    expect(iconUrl('133849')).toBe('/icons/133849.jpg')
    expect(iconUrl('inv_sword_19')).toBe('/icons/inv_sword_19.jpg')
    expect(iconUrl(null)).toBe(PLACEHOLDER_ICON)
    expect(iconUrl('x', 'missing')).toBe(PLACEHOLDER_ICON)
  })
})

describe('item charts', () => {
  it('puts sold and listed in their own strip under the price, on a shared time axis', () => {
    const opt = historyOption(
      [
        { ts: '2026-12-15T13:03:00Z', min_price: 90, mkt_price: 100, median_price: 100, qty: 5, sold_qty: null, expired_qty: null, cancelled_qty: null, new_qty: null },
        { ts: '2026-12-15T14:03:00Z', min_price: 95, mkt_price: 110, median_price: 110, qty: 4, sold_qty: 2, expired_qty: 0, cancelled_qty: 0, new_qty: 1 },
      ],
      'hour',
    )
    const series = opt.series as { name: string; xAxisIndex?: number; yAxisIndex?: number; data: [string, number | null][] }[]
    expect(series.map((s) => s.name)).toEqual(['Market price', 'Lowest', 'Sold', 'Listed'])
    expect(series[0].data[1]).toEqual(['2026-12-15T14:03:00Z', 110])
    expect(series[0].xAxisIndex ?? 0).toBe(0)
    // the strip: its own grid (x axis 1) and a scale each for sold and listed
    expect([series[2].xAxisIndex, series[2].yAxisIndex]).toEqual([1, 1])
    expect([series[3].xAxisIndex, series[3].yAxisIndex]).toEqual([1, 2])
    expect(series[2].data[0][1]).toBeNull()
    expect((opt.grid as unknown[]).length).toBe(2)
    expect((opt.yAxis as { position?: string }[])[0].position).toBe('right')
  })

  it('draws the sold bar as units per hour over the minutes its flows cover (P15)', () => {
    const p = (ts: string, sold: number | null, gap: number | null) => ({
      ts, min_price: 90, mkt_price: 100, median_price: 100, qty: 5, sold_qty: sold, expired_qty: null, cancelled_qty: null, new_qty: null, gap_minutes: gap,
    })
    const pts = [
      p('2026-12-16T00:03:00Z', null, null), // a first row: no flows, no minutes
      p('2026-12-16T01:03:00Z', 2, 60),
      p('2026-12-16T04:02:00Z', 6, 179), // across the weekly maintenance: three hours of sales
      p('2026-12-16T05:02:00Z', 0, 60),
      p('2026-12-16T06:02:00Z', 3, 0), // never a division by zero
      p('2026-12-16T07:02:00Z', null, 60), // the stream's minutes without flows of the item
    ]
    const opt = historyOption(pts, 'hour')
    const sold = (opt.series as { name: string; data: (string | number | null)[][] }[]).find((s) => s.name === 'Sold')!.data
    // the bar after maintenance is as high as an ordinary hour's, not three times
    expect(sold.map((d) => d[1])).toEqual([null, 2, 360 / 179, 0, null, null])
    expect(sold[2].slice(2)).toEqual([6, 179])
    expect(soldPerHour({ sold_qty: 6, gap_minutes: 179 })).toBeCloseTo(2.011, 3)
    expect(soldPerHour({ sold_qty: 6 })).toBeNull()
    // the tooltip keeps the count and the minutes
    const tip = (opt.tooltip as { formatter: (raw: unknown) => string }).formatter
    const text = tip([{ seriesName: 'Sold', value: sold[2], marker: '' }])
    expect(text).toContain('6 in 179 min')
    expect(text).toContain('2.0')
    expect(tip([{ seriesName: 'Sold', value: sold[0], marker: '' }])).not.toContain(' min')
    // a bucket of several hours: its sales over the minutes of its rows
    const bucket = historyOption([p('2026-12-16T00:00:00Z', 24, 240)], 'hour')
    expect((bucket.series as { name: string; data: unknown[][] }[]).find((s) => s.name === 'Sold')!.data[0][1]).toBe(6)
    // daily rows carry no minutes: the bar is the day's units
    const day = historyOption([{ ...p('2026-12-15T23:00:00Z', 48, null), day: '2026-12-16', gap_minutes: undefined }], 'day')
    const dayBar = (day.series as { name: string; data: unknown[][] }[]).find((s) => s.name === 'Sold')!.data
    expect(dayBar).toEqual([['2026-12-15T23:00:00Z', 48]])
    expect((day.tooltip as { formatter: (raw: unknown) => string }).formatter([{ seriesName: 'Sold', value: dayBar[0], marker: '' }])).toContain('Sold that day')
  })

  it('names a daily value by its realm day, with no hour (P15)', () => {
    const p = (ts: string, day: string) => ({
      ts, day, min_price: 90, mkt_price: 100, median_price: 100, qty: 5, sold_qty: 48, expired_qty: null, cancelled_qty: null, new_qty: null,
    })
    // a daily row's time is the realm's midnight: 23:00 the evening before in London, 22:00 UTC in summer
    const winter = p('2026-12-15T23:00:00Z', '2026-12-16')
    const summer = p('2026-06-30T22:00:00Z', '2026-07-01')
    const tip = (historyOption([winter, summer], 'day').tooltip as { formatter: (raw: unknown) => string }).formatter
    const head = (row: { ts: string }) => tip([{ seriesName: 'Market price', value: [row.ts, 100], marker: '' }]).split('</div>')[0]
    expect(head(winter)).toContain('16/12/2026')
    expect(head(winter)).not.toMatch(/\d\d:\d\d/)
    expect(head(summer)).toContain('01/07/2026')
    expect(realmDay('2026-12-15T23:00:00Z')).toBe('16/12/2026')
    expect(realmDay('2026-12-16T22:59:59Z')).toBe('16/12/2026')
    expect(realmDay('not a time')).toBe('–')
    // an hourly value keeps its time of day, in the browser's zone
    const hourly = (historyOption([winter], 'hour').tooltip as { formatter: (raw: unknown) => string }).formatter
    expect(hourly([{ seriesName: 'Market price', value: [winter.ts, 100], marker: '' }])).toMatch(/\d\d:\d\d/)
  })

  it('marks fair value and, with a position, your average cost (P10)', () => {
    const pts = [{ ts: '2026-12-15T13:03:00Z', min_price: 90, mkt_price: 100, median_price: 100, qty: 5, sold_qty: null, expired_qty: null, cancelled_qty: null, new_qty: null }]
    const lines = (o: ReturnType<typeof historyOption>) =>
      ((o.series as { markLine?: { data: { yAxis: number }[] } }[])[0].markLine?.data ?? []).map((d) => d.yAxis)
    expect(lines(historyOption(pts, 'hour', { fv: 100, fvCons: 90 }))).toEqual([100])
    expect(lines(historyOption(pts, 'hour', { fv: 100, fvCons: 90, avgCost: 85 }))).toEqual([100, 85])
    expect(lines(historyOption(pts, 'hour', { avgCost: 85 }))).toEqual([85])
  })

  describe('beside the price chart', () => {
    const at = (price: number) => ({ ts: '2026-12-15T13:03:00Z', min_price: price, mkt_price: price, median_price: price, qty: 5, sold_qty: null, expired_qty: null, cancelled_qty: null, new_qty: null })

    it('stand the steps only: the ends of the axis are odd amounts between two steps', () => {
      const [axis] = historyOption([at(107_500), at(109_000)], 'hour').yAxis as { min: number; max: number; axisLabel: object }[]
      expect([axis.min, axis.max]).toEqual([106_410, 110_090])
      expect(axis.axisLabel).toMatchObject({ formatter: goldAxis, showMinLabel: false, showMaxLabel: false })
    })

    it('stands the last price in two units at most', () => {
      const pill = (price: number) => (historyOption([at(price)], 'hour').series as { markPoint?: { label: { formatter: string } } }[])[0].markPoint?.label.formatter
      expect([84, 504, 54_321, 437_216, 9_999_950, 12_345_678].map(pill)).toEqual(['84c', '5s 04c', '5g 43s', '43g 72s', '1,000g', '1,235g'])
    })
  })

  it('cuts the depth chart at three times the lowest price', () => {
    const lv = (p: number, c: number) => ({ unit_price: p, qty: 1, n_auctions: 1, cum_qty: c, cum_cost: 0 })
    const opt = depthOption([lv(100, 1), lv(250, 2), lv(300, 3), lv(301, 4)])
    const data = (opt.series as { data: number[][] }[])[0].data
    expect(data.map((d) => d[0])).toEqual([100, 250, 300])
  })

  it("does not mark a craft plan's reagent limit as a buy limit in the product's order book", () => {
    const plan = (strategy: Opportunity['strategy'], house: number, limit: number) =>
      ({ strategy, buy_house: house, sell_house: house, max_buy_price: limit }) as Opportunity
    // a craft plan is stored under its product and carries the limit of its dearest reagent
    expect(buyLimitOn([plan('craft', 111, 600_000)], 111)).toBeNull()
    expect(buyLimitOn([plan('craft', 111, 600_000), plan('dip', 111, 450_000)], 111)).toBe(450_000)
    expect(buyLimitOn([plan('dip', 114, 450_000)], 111)).toBeNull()
    expect(buyLimitOn(undefined, 111)).toBeNull()
  })

  it('draws the marks that fall inside the chart', () => {
    const lv = (p: number, c: number) => ({ unit_price: p, qty: 1, n_auctions: 1, cum_qty: c, cum_cost: 0 })
    const opt = depthOption([lv(100, 1), lv(200, 2)], [
      { price: 106, label: 'break-even', colour: 'a' },
      { price: 90, label: 'buy at or below', colour: 'b' },
      { price: 400, label: 'far', colour: 'c' },
    ])
    const ml = (opt.series as { markLine?: { data: { xAxis: number }[] } }[])[0].markLine
    expect(ml?.data.map((m) => m.xAxis)).toEqual([106])
    // room for a mark makes an odd end of the axis, which is no step
    expect(opt.xAxis).toMatchObject({ max: 206, axisLabel: { formatter: goldAxis, showMaxLabel: false } })
    expect(depthOption([lv(100, 1), lv(200, 2)]).xAxis).toEqual({ ...GOLD_AXIS, scale: true })
  })
})

// The Market page, rendered (code review: a page the review of area i had not read).
describe('the Market page', () => {
  const ROW = {
    sku_id: 7, item_id: 14047, name: 'Runecloth', suffix_name: null, bonus_key: '', quality: 1, icon: null, icon_status: null, item_level: 50,
    class_name: 'Trade Goods', subclass_name: 'Cloth', min_price: 900, mkt_price: 1000, median_price: 1000, qty: 500, n_auctions: 40,
    chg_24h: 0.01, chg_7d: -0.02, sold_per_day: 120, days_supply: 4.2, fv: 1050, fv_cons: 1000, z: -0.4, tier: 'A', regime: 'flat',
    tradable: true, seas_kind: 'weekly', seas_amp: 0.2, seas_consistency: 0.8, watched: false,
  }
  function market() {
    const calls = mockApi((url) => {
      if (url === '/api/settings') return SETTINGS
      if (url.startsWith('/api/market/classes')) return { items: [] }
      if (url.startsWith('/api/market')) return { items: [ROW], total: 1, limit: 50, offset: 0, house_id: 111, snapshot_ts: '2026-12-19T10:02:00Z' }
      if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
      return {}
    })
    const asked = () =>
      calls.filter((c) => c.url.startsWith('/api/market?')).map((c) => new URLSearchParams(c.url.split('?')[1]).get('q'))
    show(<MarketPage />, { path: '/market' })
    return { calls, asked }
  }

  it('gives the swing of a tradable cycle as the same figure as the Cycle column and the Item page', async () => {
    market()
    // exp(0.2) - 1 = 22.1%: the share the price swings by, not the logarithm behind it
    const mark = await screen.findByText('∿')
    expect(mark.title).toContain('swing 22.1%')
    expect(mark.title).not.toContain('log')
  })

  it('keeps a key typed while the name filter is being written to the address', async () => {
    const { asked } = market()
    const box = (await screen.findByLabelText('Name')) as HTMLInputElement
    await waitFor(() => expect(asked()).toEqual([null]))
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    fireEvent.change(box, { target: { value: 'rune' } })
    // the pause is over and "rune" goes to the address; the next key arrives before the page has drawn that
    act(() => {
      vi.advanceTimersByTime(300)
      fireEvent.change(box, { target: { value: 'runec' } })
    })
    expect(box.value).toBe('runec')
    act(() => {
      vi.advanceTimersByTime(300)
    })
    vi.useRealTimers()
    await waitFor(() => expect(asked()).toContain('runec'))
    expect(box.value).toBe('runec')
  })

  it('asks with "Min sold / day" only once it is a number', async () => {
    const { calls } = market()
    const minSold = () => calls.filter((c) => c.url.startsWith('/api/market?')).map((c) => new URLSearchParams(c.url.split('?')[1]).get('min_sold'))
    const box = (await screen.findByLabelText('Min sold / day')) as HTMLInputElement
    await waitFor(() => expect(minSold()).toEqual([null]))
    // ".5" starts with a lone point: the API refuses "." and the table gave way to an error message
    fireEvent.change(box, { target: { value: '.' } })
    expect(box.value).toBe('.')
    fireEvent.change(box, { target: { value: '.5' } })
    await waitFor(() => expect(minSold()).toContain('.5'))
    expect(minSold().filter((v) => v != null)).toEqual(['.5'])
  })

  it('gives no number of items before the first answer is there', async () => {
    let answer: (v: unknown) => void = () => {}
    mockApi((url) => {
      if (url === '/api/settings') return SETTINGS
      if (url.startsWith('/api/market/classes')) return { items: [] }
      if (url.startsWith('/api/market')) return new Promise((r) => (answer = r))
      if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
      return {}
    })
    show(<MarketPage />, { path: '/market' })
    await screen.findByText('Loading…')
    await waitFor(() => expect(document.body.textContent).toContain(HOUSE_NAMES[111]))
    expect(document.body.textContent).not.toMatch(/\d items/)
    answer({ items: [ROW], total: 1234, limit: 50, offset: 0, house_id: 111, snapshot_ts: '2026-12-19T10:02:00Z' })
    await waitFor(() => expect(document.body.textContent).toContain('1,234 items'))
  })

  it('takes the name from the address when a preset or Reset changes it', async () => {
    const { asked } = market()
    const box = (await screen.findByLabelText('Name')) as HTMLInputElement
    fireEvent.change(box, { target: { value: 'rune' } })
    await waitFor(() => expect(asked()).toContain('rune'))
    fireEvent.click(screen.getByRole('button', { name: /Reset/ }))
    await waitFor(() => expect(box.value).toBe(''))
    // typing the same word again after Reset is written again
    fireEvent.change(box, { target: { value: 'rune' } })
    await waitFor(() => expect(asked().filter((q) => q === 'rune').length).toBe(1))
    await waitFor(() => expect(screen.getByRole('button', { name: /Reset/ })).toBeTruthy())
    expect(box.value).toBe('rune')
  })
})
