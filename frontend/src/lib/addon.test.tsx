// What the in-game addon brings to the pages: the download on Inventory (spec 12 section 11)
// and "Copy for TSM" (spec 13 section 10). Both are in trial, so only the admin sees them.
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import type { ReactElement } from 'react'
import { Toaster } from 'sonner'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DailyPlan } from '@/components/DailyPlan'
import { CopyForTsm } from '@/components/OpportunityPlan'
import type { Opportunity } from '@/lib/api'
import { mockApi, SETTINGS, show } from '@/lib/testing'
import { FlipsPage } from '@/pages/Flips'
import { InventoryPage } from '@/pages/Inventory'

const T = '2026-12-16T05:02:32Z'
const LINEN = {
  opp_id: 1, generated_at: T, snapshot_ts: T, strategy: 'dip', buy_house: 111, sell_house: 111, sku_id: 6, item_id: 2589, name: 'Linen Cloth', quality: 1,
  icon: null, bonus_key: '', suffix_name: null, qty: 20, max_buy_price: 120, buy_cost: 2_400, sell_price: 200, exp_profit: 1_200, cons_profit: 600, roi: 0.5,
  days_to_sell: 1, confidence: 0.8, score: 1, details: {},
} as unknown as Opportunity
const BRACERS: Opportunity = { ...LINEN, opp_id: 2, sku_id: 51, item_id: 9801, bonus_key: '1182', name: 'Bracers', suffix_name: 'of the Bear', qty: 1 }
const ROUTE: Opportunity = { ...LINEN, opp_id: 3, strategy: 'route', buy_house: 117, qty: 3 }
const LINEN_CRAFT: Opportunity = {
  ...LINEN, opp_id: 4, strategy: 'craft', sku_id: 77, item_id: 2996, name: 'Bolt of Linen Cloth', recipe_id: 9,
  details: { shopping: [{ item_id: 4306, source: 'ah', qty: 5, cost: 1_000, limit: 200, name: 'Silk Cloth' }] },
}

function api(is_admin: boolean, rows: Opportunity[] = [LINEN], crafts: Opportunity[] = []) {
  mockApi((url) => {
    if (url === '/api/session') return { authenticated: true, user: { user_id: 1, username: 'anna', is_admin } }
    if (url === '/api/settings') return SETTINGS
    if (url === '/api/plan') {
      return {
        settings: { profile: 'balanced', budget: 1_000_000, home_house: 111 }, snapshots: [], needs_budget: false, buys: rows, crafts, sells: [],
        totals: { budget: 1_000_000, held: 0, used: 2_400, capital: 2_400, exp_profit: 1_200, cons_profit: 600 }, skipped: {},
      }
    }
    if (url.startsWith('/api/opportunities')) {
      return {
        houses: [111, 117], settings: { profile: 'balanced', budget: 1_000_000, home_house: 111, tiers: ['A'], min_roi: 0.1, min_profit: 1, vendor_min_profit: 1, max_position_pct: 0.2 },
        snapshots: [], counts: {}, rows, truncated: false,
      }
    }
    if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
    if (url.startsWith('/api/positions')) {
      return { user_id: 1, items: [], totals: { cost_basis: 0, liquidation: 0, fair: 0, liquidation_at_cost: 0, fair_at_cost: 0 }, snapshots: [], wallet: { set: null, estimated: null }, net_worth: null }
    }
    if (url.startsWith('/api/trades')) return { items: [], total: 0 }
    if (url.startsWith('/api/pnl')) return { group: 'day', from: '2026-11-19', to: '2026-12-18', rows: [], total: 0 }
    if (url.startsWith('/api/networth')) return { from: '2026-11-19', to: '2026-12-18', wallet_set: false, points: [] }
    if (url.startsWith('/api/advice-scores')) return { items: [], summary: {} }
    return {}
  })
}

/** The page, once it knows who looks at it. */
async function open(page: ReactElement) {
  const { qc } = show(
    <>
      {page}
      <Toaster />
    </>,
  )
  await waitFor(() => expect(qc.getQueryData(['session'])).toBeDefined())
}

const copied: string[] = []
Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (t: string) => void copied.push(t) } })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  copied.length = 0
})

const tsm = (name: string | RegExp = /^Copy for TSM/) => screen.findByRole('button', { name })

describe('while the addon is in trial', () => {
  it('only the admin is offered the addon, as a plain link beside the CSV export', async () => {
    api(true)
    await open(<InventoryPage />)
    const link = await screen.findByRole('link', { name: 'Get the addon' })
    expect(link.getAttribute('href')).toBe('/api/addon/download')
    expect(link.hasAttribute('download')).toBe(true)
    expect(link.previousElementSibling).toBe(screen.getByRole('link', { name: 'Export' }))
    cleanup()

    api(false)
    await open(<InventoryPage />)
    expect(screen.getByRole('link', { name: 'Export' })).toBeTruthy()
    expect(screen.queryByText('Get the addon')).toBeNull()
  })

  it("is not offered in the admin's view of another user", async () => {
    api(true)
    await open(<InventoryPage user={2} owner="bob" />)
    expect(screen.queryByText('Get the addon')).toBeNull()
  })

  it.each([
    ['the daily plan', <DailyPlan />],
    ['Flips', <FlipsPage />],
  ])('only the admin can copy for TSM on %s, beside the shopping list', async (_, page) => {
    api(true)
    await open(page)
    expect((await tsm()).previousElementSibling).toBe(screen.getByRole('button', { name: 'Copy shopping list' }))
    fireEvent.click(await tsm())
    await waitFor(() => expect(copied).toEqual(['i:2589/1s20c/x20']))
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeTruthy()
    cleanup()

    api(false)
    await open(page)
    await waitFor(() => expect((screen.getByRole('button', { name: 'Copy shopping list' }) as HTMLButtonElement).disabled).toBe(false))
    expect(screen.queryByText(/TSM/)).toBeNull()
  })
})

describe('Copy for TSM', () => {
  const WHY = 'the text names items by number, which is the same for every suffix.'

  it("takes the reagents of the plan's crafts along", async () => {
    api(true, [LINEN], [LINEN_CRAFT])
    await open(<DailyPlan />)
    fireEvent.click(await tsm())
    await waitFor(() => expect(copied).toEqual(['i:2589/1s20c/x20;i:4306/2s/x5']))
  })

  it('has a button for each house the rows buy on', async () => {
    api(true)
    await open(<CopyForTsm rows={[ROUTE, LINEN]} />)
    fireEvent.click(await tsm('Copy for TSM: Blackwater'))
    await waitFor(() => expect(copied).toEqual(['i:2589/1s20c/x3']))
    // Only the button that was pressed says so.
    fireEvent.click(await tsm('Copy for TSM: Alliance'))
    await waitFor(() => expect(copied).toEqual(['i:2589/1s20c/x3', 'i:2589/1s20c/x20']))
  })

  it('says how many items with a suffix it left out, and why', async () => {
    api(true)
    await open(<CopyForTsm rows={[LINEN, BRACERS, { ...BRACERS, sku_id: 52, bonus_key: '1185' }, ROUTE]} />)
    fireEvent.click(await tsm('Copy for TSM: Blackwater')) // nothing is left out there
    fireEvent.click(await tsm('Copy for TSM: Alliance'))
    expect(await screen.findByText(`Copied. 2 items with a suffix are left out: ${WHY}`)).toBeTruthy()
    expect(screen.getAllByText(/left out/)).toHaveLength(1)
    expect(copied).toEqual(['i:2589/1s20c/x3', 'i:2589/1s20c/x20'])
  })

  it('leaves the clipboard alone when only such an item is to be bought', async () => {
    api(true)
    await open(<CopyForTsm rows={[BRACERS]} />)
    fireEvent.click(await tsm())
    expect(await screen.findByText(`Nothing copied. 1 item with a suffix is left out: ${WHY}`)).toBeTruthy()
    expect(copied).toEqual([])
    expect(screen.queryByText('Copied')).toBeNull()
  })

  it('cannot be pressed when there is nothing to buy', async () => {
    api(true)
    await open(<CopyForTsm rows={[]} />)
    expect(((await tsm('Copy for TSM')) as HTMLButtonElement).disabled).toBe(true)
  })
})
