// The Model page: which run it shows, what it hides for want of trades, its words.
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { GOLD_AXIS } from '@/components/Chart'
import type { Backtest, BacktestListRow, BacktestTotals, ModelQuality } from '@/lib/api'
import { certainOnly, chanceRange, daysRange, keyName, newestStandard, runLabel } from '@/lib/model'
import { trackNote, trackText } from '@/lib/opportunities'
import { chartOption, mockApi, show } from '@/lib/testing'
import { ModelPage } from '@/pages/Model'

vi.mock('@/components/Chart', async (original) => (await import('@/lib/testing')).noCanvas(original))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const totals = (over: Partial<BacktestTotals> = {}): BacktestTotals => ({
  trades: 57, closed: 42, open: 15, overdue: 0, capital: 1, profit: 1_451_300, roi: 0.37, hits: 39, hit_rate: 39 / 42, median_days: 0.31,
  orders: 90, fill_share: 0.71, postings: 200, expired: 0.81, worst_loss: -100, open_cost: 865_800, open_value: 1_519_900, unrealized: 654_100, ...over,
})

const row = (over: Partial<BacktestListRow> = {}): BacktestListRow => ({
  run_id: 2, finished_at: '2026-12-23T18:00:00Z', start: '2026-12-15T13:03:00Z', until: '2026-12-23T16:14:00Z', profile: 'balanced', changed: {},
  strategies: ['dip', 'route', 'vendor', 'cycle', 'craft'], home: 111, budget: 1_000_000, certain_only: false, own_recipes: false, blackwater: false, standard: true,
  days: 8.1, preliminary: true, items: 521, seconds: 16, total: totals(), ...over,
})

const run = (over: Partial<BacktestListRow> = {}): Backtest => {
  const all = totals()
  const groups = [
    { strategy: 'route' as const, tier: 'A', ...totals({ closed: 37, hits: 34, hit_rate: 34 / 37 }) },
    { strategy: 'route' as const, tier: 'B', ...totals({ closed: 4, hits: 4, hit_rate: 1, orders: 7, fill_share: 0.86 }) },
    { strategy: 'craft' as const, tier: 'C', ...totals({ closed: 1, hits: 1, open: 50, overdue: 47, hit_rate: 1 / 48 }) },
    { strategy: 'dip' as const, tier: 'C', ...totals({ closed: 1, hits: 1, open: 30, overdue: 28, hit_rate: 1 / 29 }) },
  ]
  const part = { total: all, groups }
  return {
    ...row(over), min_trades: 30, tune_share: 0.6,
    metrics: {
      days: 8.1, preliminary: true, split: '2026-12-20T00:00:00Z', budget: 1_000_000, cash: 1_454_200, stock: 1_519_900, items: 521,
      parts: { all: part, tune: { total: all, groups: [] }, test: part, pause: part, steady: part },
      calibration: {
        q: [{ bucket: 9, n: 39, predicted: 0.96, realized: 0.61 }],
        days: [{ from: 0, to: 0.25, n: 40, open: 15, predicted: 0.06, realized: 0.31 }],
        duration: [{ minutes: 720, n: 4, predicted_q: 0.99, realized_q: 0.25, closed: 4, open: 0, predicted_days: 0.05, realized_days: 0.4 }, { minutes: 1440, n: 39, predicted_q: 0.96, realized_q: 0.61, closed: 40, open: 15, predicted_days: 0.06, realized_days: 0.31 }],
        profit: { n: 42, expected: 1_630_000, conservative: 980_000, realized: 1_451_300 },
      },
      equity: [['2026-12-20T08:00:00Z', 1_000_000, 0], ['2026-12-23T16:14:00Z', 1_454_200, 1_519_900]],
    },
  }
}

const quality = (over: Partial<ModelQuality> = {}): ModelQuality => ({
  home_house: 111, profile: 'balanced', trade_blackwater: false, forecast: { houses: [], min_n: 100, target: 0.8, low: 0.7, high: 0.9 },
  sales_check: { n: 3, needed: 30, enough: false }, track: { applied: {}, min_trades: 30, min_days: 21 },
  parameters: { competition: 1.5, stale_fill: 0.6, market_share: 0.2, hold_rate: 0.005, min_roi: { conservative: 0.25, balanced: 0.15, aggressive: 0.08 } }, ...over,
})

describe('picking runs', () => {
  const tuned = row({ run_id: 9, standard: false, changed: { competition: 2 } })
  const certain = row({ run_id: 8, standard: false, certain_only: true })
  const rows = [tuned, certain, row({ run_id: 7, profile: 'aggressive' }), row({ run_id: 6, home: 114 }), row({ run_id: 4, blackwater: true }), row({ run_id: 5 }), row({ run_id: 2 })]

  it('takes the newest run that stands for the advice', () => {
    expect(newestStandard(rows, 'balanced', 111, false)?.run_id).toBe(5)
    expect(newestStandard(rows, 'balanced', 111, true)?.run_id).toBe(4)
    expect(newestStandard(rows, 'conservative', 111, false)).toBeUndefined()
  })

  it('finds the certain-sales run of the same window only', () => {
    expect(certainOnly(rows, run())?.run_id).toBe(8)
    expect(certainOnly(rows, { ...run(), until: '2027-01-06T00:00:00Z' })).toBeUndefined()
    expect(certainOnly(rows, { ...run(), budget: 5 })).toBeUndefined()
    expect(certainOnly(rows, { ...run(), blackwater: true })).toBeUndefined()
  })

  it('names what is special about a run', () => {
    expect(runLabel(row())).toBe('#2 · Balanced · 100g')
    expect(runLabel(tuned)).toContain('competition 2')
    expect(runLabel(certain)).toContain('certain sales only')
    expect(runLabel(row({ blackwater: true }))).toBe('#2 · Balanced · 100g · with Blackwater')
    expect(runLabel(row({ standard: false, strategies: ['dip', 'route'] }))).toContain('Dip buy, Cross-house')
  })

  it('puts buckets and keys in words', () => {
    expect([chanceRange(0), chanceRange(9)]).toEqual(['0–10%', '90–100%'])
    const b = { n: 1, open: 0, predicted: 0, realized: 0 }
    expect([daysRange({ from: 0, to: 0.25, ...b }), daysRange({ from: 1, to: 2, ...b }), daysRange({ from: 4, to: null, ...b })]).toEqual(['under 0.25', '1–2', 'over 4'])
    expect([keyName('route:A'), keyName('vendor:-')]).toEqual(['Cross-house, tier A', 'Vendor flip'])
  })
})

describe('the track record of a plan', () => {
  const t = { closed: 212, hits: 136, open: 9, overdue: 0, enough: true, days: 22.4, preliminary: false }
  it('gives a share only for 30 or more finished trades', () => {
    expect(trackText(t)).toBe('In the backtest: 64% of 212 such trades made money')
    expect(trackText({ ...t, preliminary: true, days: 8.1 })).toBe('In the backtest: 64% of 212 such trades made money (preliminary, 8 days)')
    expect(trackText({ ...t, closed: 4, hits: 4, enough: false })).toBe('In the backtest: only 4 such trades finished, too few to judge')
    expect(trackText({ ...t, closed: 100, hits: 30, overdue: 200 })).toBe('In the backtest: 10% of 300 such trades made money, 200 never sold in time')
    expect(trackText({ ...t, closed: 0, hits: 0, enough: false })).toBe('In the backtest: no such trade finished yet')
    expect(trackText({ ...t, closed: 1, hits: 1, open: 28, overdue: 28, enough: false })).toBe('In the backtest: only 29 such trades finished or never sold in time, too few to judge')
    expect(trackText(null)).toBeNull()
  })
  it('names the unsold trades once: the late ones are counted in the sentence', () => {
    expect(trackNote(t)).toContain(' 9 more were still unsold at the end.')
    expect(trackNote({ ...t, closed: 100, hits: 30, open: 209, overdue: 200 })).toContain(' 9 more were still unsold at the end.')
  })
})

describe('the page', () => {
  const serve = (list: BacktestListRow[], q = quality(), outdated = 0) =>
    mockApi((url) => {
      if (url === '/api/backtests') return { rows: list, outdated }
      if (url.startsWith('/api/backtests/')) return run(list.find((r) => url.endsWith(`/${r.run_id}`)))
      return url === '/api/model-quality' ? q : {}
    })

  it('says preliminary, hides shares of few trades and names the lower bound', async () => {
    serve([row({ run_id: 8, standard: false, certain_only: true, total: totals({ closed: 2, profit: -20_000 }) }), row()])
    show(<ModelPage />, { path: '/model' })
    expect((await screen.findByTestId('preliminary')).textContent).toContain('8 days of prices')
    expect(screen.getByTestId('certain-only').textContent).toContain('on 2 finished trades')
    const groups = within(screen.getByTestId('model-groups'))
    const b = groups.getAllByText('Cross-house, tier B')[0].closest('tr')!
    expect(b.textContent).toContain('too few')
    expect(b.textContent).not.toContain('100%')
    expect(groups.getAllByText('Cross-house, tier A')[0].closest('tr')!.textContent).toContain('92%')
    // one of 48 judged made money, and one finished trade is too few for a return or days
    const unsold = groups.getAllByText('Crafting, tier C')[0].closest('tr')!.textContent!
    expect(unsold).toContain('50 (47 late)2%')
    expect(unsold.match(/too few/g)).toHaveLength(2)
    const few = within(groups.getAllByText('Dip buy, tier C')[0].closest('tr')!)
    expect(few.getByTitle('Needs 30 finished or late trades; this has 29').textContent).toBe('too few')
    expect(few.getAllByTitle('Needs 30 finished trades; this has 1')).toHaveLength(2) // return, days to sell
    const lengths = within(screen.getByTestId('model-calibration'))
    expect(lengths.getByText('12 h').closest('tr')!.textContent).toBe('12 h4too few')
    expect(lengths.getByText('24 h').closest('tr')!.textContent).toContain('61%')
    expect(screen.getByTestId('model-sales').textContent).toContain('3 of the 30 logged sales')
    expect(screen.getByTestId('model-track').textContent).toContain('Not used yet')
  })

  it('draws gold and stock against the budget in copper, as they come', async () => {
    serve([row()])
    show(<ModelPage />, { path: '/model' })
    const { series, yAxis } = chartOption(within(await screen.findByTestId('model-result')).getByTestId('chart'))
    const [first, last] = run().metrics.equity.map((p) => p[0])
    expect(series.map((s) => s.data)).toEqual([[[first, 1_000_000], [last, 2_974_100]], [[first, 1_000_000], [last, 1_454_200]]])
    expect(series[0].markLine?.data).toEqual([{ yAxis: 1_000_000 }])
    expect(yAxis).toEqual({ ...GOLD_AXIS, scale: true })
  })

  it('asks for the run of the profile chosen, and says when there is none', async () => {
    const calls = serve([row({ run_id: 7, profile: 'aggressive' }), row()])
    show(<ModelPage />, { path: '/model' })
    await screen.findByTestId('model-result')
    expect(calls.some((c) => c.url === '/api/backtests/2')).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Aggressive' }))
    await waitFor(() => expect(calls.some((c) => c.url === '/api/backtests/7')).toBe(true))
    fireEvent.click(screen.getByRole('button', { name: 'Conservative' }))
    const empty = (await screen.findByTestId('model-empty')).textContent
    expect(empty).toContain('No backtest for the conservative profile on Alliance yet')
    expect(empty).not.toContain('hidden')
  })

  it('says that runs of an older simulation are hidden', async () => {
    serve([], quality(), 6)
    show(<ModelPage />, { path: '/model' })
    expect((await screen.findByTestId('model-empty')).textContent).toContain('Older ones are hidden, because the simulation has changed')
  })

  it('shows the factors in use and the check against logged sales', async () => {
    const factors = { 'dip:A': { closed: 40, overdue: 0, hits: 12, roi: -0.02, factor: 0.5, off: true }, 'route:A': { closed: 60, overdue: 0, hits: 45, roi: 0.3, factor: 1.2, off: false }, 'route:B': { closed: 9, overdue: 0, hits: 9, roi: 1, factor: 1, off: false }, 'dip:C': { closed: 1, overdue: 28, hits: 1, roi: 0.1, factor: 1, off: false } }
    serve([], quality({
      track: { applied: { balanced: { run_id: 3, days: 22.1, applied_at: '2027-01-06T10:00:00Z', factors } }, min_trades: 30, min_days: 21 },
      sales_check: { n: 40, needed: 30, enough: true, matched: 0.7, low: 0.25, verdicts: { match: 28, too_dear: 4, too_cheap: 1, not_sold: 5, nothing: 2 } },
    }))
    show(<ModelPage />, { path: '/model' })
    const track = await screen.findByTestId('model-track')
    expect(track.textContent).toContain('Dip buy, tier Aswitched off: lost money')
    expect(track.textContent).toContain('confidence × 1.20, 75% of 60 made money')
    expect(track.textContent).toContain('unchanged: 9 finished trades')
    expect(track.textContent).toContain('unchanged: 29 finished or late trades')
    expect(screen.getByTestId('model-sales').textContent).toContain('70% of 40 logged sales')
  })
})
