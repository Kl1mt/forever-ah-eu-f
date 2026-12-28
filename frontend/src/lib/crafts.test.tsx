// Crafts on the pages: the form behind "I crafted this", what a logged craft makes old, and what
// the plan says about the reagents it keeps.
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DailyPlan } from '@/components/DailyPlan'
import { formatTime } from '@/lib/format'
import { json, mockApi, show } from '@/lib/testing'
import { RecipePage } from '@/pages/Recipe'

vi.mock('@/components/Chart', async (original) => (await import('@/lib/testing')).noCanvas(original))

beforeEach(() => localStorage.clear())
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const FREE = { characters: 2, waiting: 0, ready_at: null, cast_at: null, recipe: null, shared: true }
const LINES = [{ item_id: 10620, name: 'Thorium Ore', quality: 1, icon: null, sku_id: 1, qty: 2, limit: 3_000, cost: 6_000, source: 'ah' }]

/** Craft row of the plan: 2 × Transmute: Arcanite. */
const ARCANITE = {
  opp_id: 77, generated_at: '2026-12-28T10:00:00Z', snapshot_ts: '2026-12-28T10:00:00Z', strategy: 'craft', buy_house: 111, sell_house: 111,
  sku_id: 9, item_id: 12360, recipe_id: 9840, name: 'Arcanite Bar', quality: 2, icon: null, suffix_name: null, qty: 2, max_buy_price: 142_000,
  buy_cost: 290_000, sell_price: 304_999, exp_profit: 60_000, cons_profit: 50_000, roi: 0.2, days_to_sell: 1, confidence: 0.8, score: 1,
  details: { recipe: 'Transmute: Arcanite', recipe_id: 9840, units: 2, cooldown_s: 169_200, cooldown_group: 'transmute', characters: 2, shopping: LINES },
  cooldown: FREE,
}

const plan = (more: object = {}) => ({
  settings: { profile: 'balanced', budget: 1_000_000, home_house: 111 },
  snapshots: [], needs_budget: false, buys: [], crafts: [ARCANITE], cooldowns: [], kept: [], sells: [], skipped: {}, addon_ts: null,
  totals: { budget: 1_000_000, held: 0, used: 290_000, capital: 290_000, exp_profit: 60_000, cons_profit: 50_000 },
  ...more,
})

const part = (item_id: number, qty: number) => ({
  item_id, qty, source: 'ah', cost: 1_000 * qty, unit_cost: 1_000, limit: 1_000, options: { ah: 1_000 * qty }, parts: [],
})
const recipe = (qty: number | null, more: object = {}) => ({
  house: 111,
  recipe: {
    recipe_id: 9840, name: 'Transmute: Arcanite', profession_id: 171, profession: 'Alchemy', tier: null, category: null, crafted_item_id: 12360,
    yield_min: 1, yield_max: 1, cooldown_s: 169_200, source: 'blizzard', status: 'ok', product_by: 'api', flags: [], required_skill: 275,
  },
  reagents: [], product: null, items: { 10620: { item_id: 10620, name: 'Thorium Ore', quality: 1, icon: null, sku_id: 1 } },
  calc: {
    computed_at: '2026-12-28T10:00:00Z', cost_one: 145_000, revenue_one: 180_000, profit_one: 35_000, best_qty: 4, profit_total: 140_000, profit_per_day: 70_000, complete: true,
    details: {
      product: { price: 304_999, fv: 303_000, tier: 'A', sold_per_day: 25 }, flags: [], ahead: 0, sale: null, today: null, stop: 'cooldown',
      reagents: [part(10620, 4)], curve: [[1, 1, 2, 1]], shopping: [{ ...LINES[0], qty: 4, cost: 12_000 }],
    },
  },
  opportunity: qty && { opp_id: 77, qty, buy_cost: 1, sell_price: 1, exp_profit: 1, cons_profit: 1, roi: 0.1, days_to_sell: 1, confidence: 0.8, score: 1, shopping: LINES },
  cooldown: FREE, payback: null, mine: true, able: true, ...more,
})

const RECIPE_PATH = { path: '/crafting/9840?house=111' }
const page = () => (
  <Routes>
    <Route path="/crafting/:recipeId" element={<RecipePage />} />
  </Routes>
)

function server(state: { plan?: object; recipe?: object; craft?: (body: unknown) => unknown }) {
  return mockApi((url, method, body) => {
    if (url === '/api/trades/craft' && method === 'POST') return state.craft?.(body) ?? { trade_ids: [1], batch: 1, made: [] }
    if (url === '/api/plan') return state.plan
    if (url.startsWith('/api/recipes/')) return state.recipe
    if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
    if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
    return {}
  })
}

const crafts = () => (screen.getByLabelText('Crafts') as HTMLInputElement).value

describe('"I crafted this" opens with the number that was advised', () => {
  it('from the tick box and from the opened row of the plan', async () => {
    const calls = server({ plan: plan() })
    show(<DailyPlan />)
    fireEvent.click(await screen.findByRole('checkbox', { name: 'I crafted Transmute: Arcanite' }))
    expect(crafts()).toBe('2')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    fireEvent.click(within(screen.getByTestId('action-row')).getAllByRole('button')[0])
    fireEvent.click(screen.getByRole('button', { name: 'I crafted this' }))
    expect(crafts()).toBe('2')
    fireEvent.submit(screen.getByTestId('craft-form'))
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({ recipe_id: 9840, crafts: 2, opp_id: 77 }))
  })

  it("on the recipe's page, and with 1 where nothing is recommended", async () => {
    for (const [qty, opens] of [[2, '2'], [null, '1']] as const) {
      server({ recipe: recipe(qty) })
      show(page(), RECIPE_PATH)
      fireEvent.click(await screen.findByRole('button', { name: 'I crafted this' }))
      expect(crafts()).toBe(opens)
      cleanup()
    }
  })
})

describe('a logged craft', () => {
  it("is taken off the recommendation of the recipe's page at once", async () => {
    const state: { recipe: object; craft: () => unknown } = {
      recipe: recipe(1),
      craft: () => {
        state.recipe = recipe(null, { cooldown: { ...FREE, characters: 1, waiting: 1, ready_at: '2026-12-30T09:00:00Z', recipe: 'Transmute: Arcanite' } })
        return { trade_ids: [1, 2, 3], batch: 1, made: [] }
      },
    }
    server(state)
    show(page(), RECIPE_PATH)
    expect(await screen.findByText(/In today’s recommendations: craft 1/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'I crafted this' }))
    fireEvent.submit(screen.getByTestId('craft-form'))
    expect(await screen.findByText(/Not in today’s recommendations/)).toBeTruthy()
    expect(screen.queryByText(/In today’s recommendations: craft 1/)).toBeNull()
  })

  it('names the crafts that were logged along with it', async () => {
    const said = vi.spyOn(toast, 'success')
    const smelt = { recipe_id: 8796, recipe: 'Smelt Thorium', crafts: 2, batch: 1, item_id: 12359, name: 'Thorium Bar', qty: 2, used: [{ item_id: 10620, name: 'Thorium Ore', qty: 2 }] }
    server({ plan: plan(), craft: () => ({ trade_ids: [1], batch: 2, made: [smelt] }) })
    show(<DailyPlan />)
    fireEvent.click(await screen.findByRole('checkbox', { name: 'I crafted Transmute: Arcanite' }))
    fireEvent.submit(screen.getByTestId('craft-form'))
    await waitFor(() => expect(said).toHaveBeenCalled())
    expect(said.mock.calls[0][0]).toBe('Logged with it: Smelt Thorium × 2 (2 Thorium Ore into 2 Thorium Bar).')
  })

  it('is not hidden when it is refused', async () => {
    server({ plan: plan(), craft: () => json(400, { error: 'not enough reagents held: Thorium Bar: need 2, hold 0.' }) })
    show(<DailyPlan />)
    fireEvent.click(await screen.findByRole('checkbox', { name: 'I crafted Transmute: Arcanite' }))
    fireEvent.submit(screen.getByTestId('craft-form'))
    expect((await screen.findByRole('alert')).textContent).toContain('need 2, hold 0')
  })
})

describe('the units the plan keeps', () => {
  const use = { recipe_id: 9840, recipe: 'Transmute: Arcanite', crafts: 2, qty: 2, ready_at: null }
  const bar = { item_id: 12359, name: 'Thorium Bar', quality: 1, icon: null, suffix_name: null, house_id: 111, sku_id: 3, qty: 2, held: 5, crafts: [use] }
  const crystal = { ...bar, item_id: 12363, sku_id: 4, name: 'Arcane Crystal', held: 2 }
  const sale = {
    house_id: 111, sku_id: 3, qty: 3, avg_cost: 9_400, cost_basis: 28_200, name: 'Thorium Bar', quality: 1, icon: null, suffix_name: null,
    advice: { option: { name: 'now', price: 9_399, duration: 12, value: 26_000, q: 1, expected_days: 1 }, options: [], reason: 'sells today', flags: [], profit: -2_200 },
  }

  it('are named with their craft under the sell list', async () => {
    server({ plan: plan({ kept: [bar, crystal], sells: [sale] }) })
    show(<DailyPlan />)
    const list = await screen.findByTestId('plan-sells')
    expect(within(list).getByTestId('plan-kept').textContent).toBe('Kept for 2 × Transmute: Arcanite: 2 Thorium Bar, 2 Arcane Crystal.')
    expect(within(list).getByTestId('action-row').textContent).toContain('3 of 5 held')
  })

  it('say when a craft waits for its cooldown, and that nothing else is held', async () => {
    const waits = { ...use, ready_at: '2026-12-30T09:00:00Z' }
    server({ plan: plan({ crafts: [], kept: [{ ...bar, held: 2, crafts: [waits] }, { ...bar, house_id: 114, qty: 1, crafts: [{ ...waits, qty: 1 }] }] }) })
    show(<DailyPlan />)
    const list = await screen.findByTestId('plan-sells')
    const when = formatTime('2026-12-30T09:00:00Z')
    expect(within(list).getAllByTestId('plan-kept').map((e) => e.textContent)).toEqual([
      `Kept for 2 × Transmute: Arcanite (cooldown ready at ${when}): 2 Thorium Bar.`,
      `Kept for 2 × Transmute: Arcanite (cooldown ready at ${when}): 1 Thorium Bar on Horde.`,
    ])
    expect(list.textContent).toContain('Nothing to sell: what you hold is kept for your crafts.')
    expect(list.textContent).not.toContain('No open positions')
  })
})
