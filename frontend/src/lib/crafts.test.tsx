// Crafts on the pages: the form behind "I crafted this", what a logged craft makes old, and what
// the plan says about the reagents it keeps.
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DailyPlan } from '@/components/DailyPlan'
import { realmDay } from '@/lib/done'
import { formatTime } from '@/lib/format'
import { json, mockApi, show } from '@/lib/testing'
import { FlipsPage } from '@/pages/Flips'
import { RecipePage } from '@/pages/Recipe'

vi.mock('@/components/Chart', async (original) => (await import('@/lib/testing')).noCanvas(original))

beforeEach(() => localStorage.clear())
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const FREE = { characters: 2, waiting: 0, ready_at: null, cast_at: null, recipe: null, shared: true, by: null, made: 0, full_until: null }
const LATER = '2026-12-30T09:00:00Z'
/** Everybody waits after an Arcanite. */
const WAITS = { ...FREE, characters: 1, waiting: 1, ready_at: LATER, cast_at: '2026-12-28T10:00:00Z', recipe: 'Transmute: Arcanite', by: 'ledger', made: 1 }
const FULL = { recipe_id: 9840, recipe: 'Transmute: Arcanite', made: 1, until: LATER }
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
  snapshots: [], needs_budget: false, buys: [], crafts: [ARCANITE], cooldowns: [], full: [], kept: [], sells: [], skipped: {}, addon_ts: null,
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

function server(state: { flips?: object; plan?: object; recipe?: object; craft?: (body: unknown) => unknown }) {
  return mockApi((url, method, body) => {
    if (url === '/api/trades/craft' && method === 'POST') return state.craft?.(body) ?? { trade_ids: [1], batch: 1, made: [] }
    if (url === '/api/plan') return state.plan
    if (url.startsWith('/api/recipes/')) return state.recipe
    if (url.startsWith('/api/opportunities')) return state.flips
    if (url === '/api/settings') return { settings: { views: { market: [], flips: [] } } }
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
        state.recipe = recipe(null, { cooldown: WAITS })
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

describe('the reagents of a craft of the plan', () => {
  const crystals = { ...LINES[0], item_id: 12363, name: 'Arcane Crystal', sku_id: 4, limit: 142_000, cost: 284_000 }
  /** The opened row and the two buttons that copy what is to be bought. */
  const opened = async (to_buy: number | undefined, missing: [number, number] | null, more: object = {}) => {
    const shopping = [LINES[0], crystals].map((line, i) => (missing ? { ...line, missing: missing[i] } : line))
    server({ plan: plan({ crafts: [{ ...ARCANITE, to_buy, details: { ...ARCANITE.details, shopping } }], ...more }) })
    show(<DailyPlan />)
    fireEvent.click(within(await screen.findByTestId('action-row')).getAllByRole('button')[0])
    const row = screen.getByTestId('opportunity-plan')
    const lines = [...within(row).getByTestId('shopping-list').querySelectorAll('tr')].map((tr) => [...tr.children].map((c) => c.textContent))
    return { say: row.querySelector('p')?.textContent, lines, copy: screen.getByRole('button', { name: 'Copy shopping list' }) as HTMLButtonElement }
  }

  it('are all on the list while none is held', async () => {
    const { say, lines, copy } = await opened(290_000, null)
    expect(say).toMatch(/^Buy the reagents below on Alliance \(about 29g 00s 00c now\), craft 2 × Transmute: Arcanite, then list/)
    expect(lines.map((l) => l[2])).toEqual(['Qty', '2', '2'])
    expect(copy.disabled).toBe(false)
  })

  it('are not to be bought again when they are held', async () => {
    const some = await opened(6_000, [2, 0])
    expect(some.say).toMatch(/^Buy what you still need on Alliance \(about 60s 00c now\), craft 2 × Transmute: Arcanite, then list/)
    expect(some.lines.map((l) => l.slice(2))).toEqual([['Still to buy', 'Buy at or below', 'Cost now'], ['2', '30s 00c', '60s 00c'], ['0 of 2', '–', '–']])
    cleanup()
    const part = await opened(3_000, [1, 0])
    expect(part.lines[1].slice(2)).toEqual(['1 of 2', '30s 00c', '30s 00c'])
    cleanup()
    const all = await opened(0, [0, 0])
    expect(all.say).toMatch(/^You hold all the reagents on Alliance: craft 2 × Transmute: Arcanite, then list/)
    expect(all.copy.disabled).toBe(true)
  })

  it('are still to be bought when the budget is used up: a craft that is begun may be finished', async () => {
    await opened(6_000, [2, 0], { totals: { ...plan().totals, held: 1_020_000, used: 1_026_000 } })
    expect(screen.getByText(/^Nothing to buy right now/).textContent).toBe(
      'Nothing to buy right now: your stock already ties up the whole budget. Only what the crafts below still need is to be bought.',
    )
  })

  it('are no reason to sell when they tie up the whole budget', async () => {
    const totals = { ...plan().totals, held: 1_200_000, used: 1_200_000 }
    const kept = [{ item_id: 12363, name: 'Arcane Crystal', quality: 2, icon: null, suffix_name: null, house_id: 111, sku_id: 4, qty: 2, held: 2, crafts: [{ recipe_id: 9840, recipe: 'Transmute: Arcanite', crafts: 2, qty: 2, ready_at: null }] }]
    await opened(0, [0, 0], { totals, kept })
    expect(screen.getByText(/^Nothing to buy right now/).textContent).toBe(
      'Nothing to buy right now: your stock already ties up the whole budget, and it is kept for your crafts. Raise the budget in Settings to buy more.',
    )
    expect(screen.getByText(/^Nothing to sell/)).toBeTruthy()
    cleanup()
    // goods without a price: not for sale, and kept for nothing
    await opened(0, [0, 0], { totals })
    expect(screen.getByText(/^Nothing to buy right now/).textContent).toBe('Nothing to buy right now: your stock already ties up the whole budget. Raise the budget in Settings to buy more.')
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
      `Kept for 2 × Transmute: Arcanite (possible from ${when}): 2 Thorium Bar.`,
      `Kept for 2 × Transmute: Arcanite (possible from ${when}): 1 Thorium Bar on Horde.`,
    ])
    expect(list.textContent).toContain('Nothing to sell: what you hold is kept for your crafts.')
    expect(list.textContent).not.toContain('No open positions')
  })
})

describe('a craft that has to wait', () => {
  const when = formatTime(LATER)
  const onCooldown = `The big transmutes are on cooldown until ${when}.`
  const full = `The market takes no more Transmute: Arcanite for now: 1 made in the last two days, the next one from ${when}.`

  it('is the reason why the plan has no craft', async () => {
    for (const [more, text] of [
      [{ cooldowns: [WAITS] }, `${onCooldown} Read from the logged crafts.`],
      [{ cooldowns: [{ ...WAITS, by: 'addon' }] }, `${onCooldown} Read from the casts the addon recorded.`],
      [{ cooldowns: [{ ...WAITS, by: 'both' }] }, `${onCooldown} Read from the logged crafts and the casts the addon recorded.`],
      [{ full: [FULL] }, full],
    ] as const) {
      server({ plan: plan({ crafts: [], ...more }) })
      show(<DailyPlan />)
      const list = await screen.findByTestId('plan-crafts')
      expect(within(list).getByTestId('plan-waits').textContent).toBe(text)
      expect(list.textContent).toContain('Nothing to craft right now: a craft that passes the rules has to wait')
      expect(list.textContent).not.toContain('no craft is left')
      cleanup()
    }
  })

  it('is not the reason when one of two could craft, or nobody waits', async () => {
    const one = { ...WAITS, characters: 2 }
    for (const [cooldowns, text] of [[[one], 'the next one is ready at'], [[], null]] as const) {
      server({ plan: plan({ crafts: [], cooldowns }) })
      show(<DailyPlan />)
      const list = await screen.findByTestId('plan-crafts')
      expect(list.textContent).toContain('Nothing to craft right now: no craft is left that passes the rules and fits the budget.')
      expect(within(list).queryByTestId('plan-waits')?.textContent ?? null).toEqual(text && expect.stringContaining(text))
      cleanup()
    }
  })

  it('is the reason why Flips is empty', async () => {
    const flips = (more: object) => ({
      settings: { profile: 'balanced', budget: 1_000_000, home_house: 111, tiers: ['A'], min_roi: 0.1, min_profit: 10_000, vendor_min_profit: 5_000, max_position_pct: 0.2 },
      houses: [111], snapshots: [], counts: {}, rows: [], truncated: false, cooldowns: [], full: [], ...more,
    })
    for (const [more, text] of [
      [{ cooldowns: [WAITS] }, `A craft that passes the rules has to wait, and nothing else passes them. ${onCooldown} Read from the logged crafts.`],
      [{}, 'No opportunity passes the rules right now.'],
    ] as const) {
      server({ flips: flips(more) })
      show(<FlipsPage />)
      expect(await screen.findByText(text)).toBeTruthy()
      cleanup()
    }
  })

  it("is named on the recipe's page with its reason", async () => {
    const market = { ...FREE, made: 1, full_until: LATER }
    for (const [cooldown, text] of [
      [{ ...WAITS, by: 'addon' }, `Not in today’s recommendations. ${onCooldown} Read from the casts the addon recorded.`],
      [market, `Not in today’s recommendations. ${full}`],
      [{ ...WAITS, full_until: LATER }, `Not in today’s recommendations. ${onCooldown} Read from the logged crafts. ${full}`],
    ] as const) {
      server({ recipe: recipe(null, { cooldown }) })
      show(page(), RECIPE_PATH)
      expect(await screen.findByText(text)).toBeTruthy()
      cleanup()
    }
    // nobody waits and the market takes more: a rule of the profile is the reason
    server({ recipe: recipe(null) })
    show(page(), RECIPE_PATH)
    expect(await screen.findByText(/it misses a rule of your risk profile/)).toBeTruthy()
  })
})

describe("the shopping list on a recipe's page", () => {
  it('is for the crafts that are recommended, else for the best quantity, and says so', async () => {
    const copied = vi.fn(() => Promise.resolve())
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: copied } })
    for (const [advised, title, ore] of [[2, 'Shopping list for 2 crafts', 2], [1, 'Shopping list for 1 craft', 2], [null, 'Shopping list for 4 crafts', 4]] as const) {
      server({ recipe: recipe(advised) })
      show(page(), RECIPE_PATH)
      expect(await screen.findByText(title)).toBeTruthy()
      fireEvent.click(screen.getByRole('button', { name: 'Copy shopping list' }))
      expect(copied).toHaveBeenLastCalledWith(`Thorium Ore; ${ore}; 30s 00c`)
      cleanup()
    }
  })
})

describe('the tick of a craft with a cooldown', () => {
  const tickOf = (waiting: number) => `craft:111:9840@${waiting ? '2026-12-28T10:00:00Z' : ''}:${waiting}`
  const tick = (...keys: string[]) => localStorage.setItem('fah.done.v1', JSON.stringify({ user: 1, day: realmDay(), keys }))
  const box = () => screen.findByRole('checkbox', { name: 'I crafted Transmute: Arcanite' })

  it('is not set on a craft that is in the plan: it was logged by mistake and deleted', async () => {
    tick(tickOf(0))
    server({ plan: plan() })
    show(<DailyPlan />)
    expect(await box()).toHaveProperty('checked', false)
    expect(screen.getByTestId('plan-todo').textContent).toBe('0 of 1 done')
    fireEvent.click(await box()) // opens the form instead of taking a tick away
    expect(screen.getByTestId('craft-form')).toBeTruthy()
  })

  it('counts once the craft has left the plan, also beside the next one', async () => {
    tick(tickOf(0))
    server({ plan: plan({ crafts: [{ ...ARCANITE, qty: 1, cooldown: { ...FREE, waiting: 1, cast_at: '2026-12-28T10:00:00Z' } }] }) })
    show(<DailyPlan />)
    expect(await box()).toHaveProperty('checked', false)
    expect(screen.getByTestId('plan-todo').textContent).toBe('1 of 2 done')
  })

  it('is set on a craft without a cooldown when all of its row was logged', async () => {
    const kits = (qty: number) => plan({ crafts: qty ? [{ ...ARCANITE, qty, cooldown: undefined }] : [] })
    const state = { plan: kits(24), craft: () => ({ trade_ids: [1], batch: 1, made: [] }) }
    server(state)
    show(<DailyPlan />)
    const logged = async (crafts: string, left: number) => {
      state.plan = kits(left)
      fireEvent.click(await box())
      if (crafts) fireEvent.change(screen.getByLabelText('Crafts'), { target: { value: crafts } })
      fireEvent.submit(screen.getByTestId('craft-form'))
      await waitFor(() => expect(screen.queryByTestId('craft-form')).toBeNull())
    }
    await logged('10', 14)
    expect(await screen.findByText('14')).toBeTruthy()
    expect(await box()).toHaveProperty('checked', false)
    expect(screen.getByTestId('plan-todo').textContent).toBe('0 of 1 done')
    await logged('', 0) // the rest, as the form offers it
    expect(await screen.findByText(/no craft is left/)).toBeTruthy()
    expect(screen.getByTestId('plan-todo').textContent).toBe('1 of 1 done')
  })

  it('stays on a craft without a cooldown, which the plan offers all day', async () => {
    tick('craft:111:9840')
    server({ plan: plan({ crafts: [{ ...ARCANITE, cooldown: undefined }] }) })
    show(<DailyPlan />)
    expect(await box()).toHaveProperty('checked', true)
    expect(screen.getByTestId('plan-todo').textContent).toBe('1 of 1 done')
  })
})
