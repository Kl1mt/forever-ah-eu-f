// The logic of the pages, tested with the page rendered: what a form shows and sends,
// what a save marks as out of date (code review, area i).
import { QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, renderHook, screen, waitFor, within } from '@testing-library/react'
import { type ReactNode, useState } from 'react'
import { Link, MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { GOLD_AXIS } from '@/components/Chart'
import { postCsv } from '@/components/CsvImport'
import { DailyPlan } from '@/components/DailyPlan'
import { SnapshotAge } from '@/components/SnapshotAge'
import { PageBoundary } from '@/components/ErrorBoundary'
import { SectionBar } from '@/components/Layout'
import { WizardPage } from '@/components/onboarding/Wizard'
import { Dialog } from '@/components/ui/dialog'
import { ruleParams, type RuleForm } from '@/lib/alerts'
import { ApiError, setUnauthorizedHandler } from '@/lib/api'
import { USE_A_POINT } from '@/lib/format'
import { syncClock } from '@/lib/hooks'
import { useAlertWrite, useHealth, useLedgerWrite } from '@/lib/queries'
import { type Answer, chartOption, client, json, mockApi, SETTINGS, show } from '@/lib/testing'
import { realmDay } from '@/lib/done'
import { AlertsPage } from '@/pages/Alerts'
import { CraftingPage } from '@/pages/Crafting'
import { ProfitCard } from '@/pages/Dashboard'
import { FlipsPage } from '@/pages/Flips'
import { InventoryPage, LedgerTable, WalletForm } from '@/pages/Inventory'
import { SettingsPage } from '@/pages/Settings'

vi.mock('@/components/Chart', async (original) => (await import('@/lib/testing')).noCanvas(original))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

type S = typeof SETTINGS

const ONBOARDING = {
  state: { wizard_done: false, dismissed: false, confirmed: [], seen_news: null },
  steps: [],
  open: 0,
  show_wizard: true,
  show_card: false,
}

/** A server that keeps the settings: GET answers them, PUT merges the body into them. */
function server(first: S = SETTINGS) {
  const state = { now: first }
  const calls = mockApi((url, method, body) => {
    if (url === '/api/settings' && method === 'GET') return state.now
    if (url === '/api/settings' && method === 'PUT') {
      state.now = { ...state.now, settings: { ...state.now.settings, ...(body as object) } }
      return { settings: state.now.settings, professions: [], recalculated: false }
    }
    if (url === '/api/onboarding') return ONBOARDING
    return {}
  })
  const writes = () => calls.filter((c) => c.method !== 'GET')
  return { state, calls, writes }
}

const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } })

/** A dip flip of Linen Cloth on house 111, as the plan and Flips get it. */
const buy = (snapshot_ts: string, qty: number, opp_id = qty) => ({
  opp_id,
  generated_at: snapshot_ts,
  snapshot_ts,
  strategy: 'dip',
  buy_house: 111,
  sell_house: 111,
  sku_id: 6,
  item_id: 2589,
  name: 'Linen Cloth',
  quality: 1,
  icon: null,
  suffix_name: null,
  qty,
  max_buy_price: 120,
  buy_cost: 120 * qty,
  sell_price: 200,
  exp_profit: 60 * qty,
  cons_profit: 30 * qty,
  roi: 0.5,
  days_to_sell: 1,
  confidence: 0.8,
  score: 1,
  details: {},
})

// i-1 (= g1-14): a comma typed as the decimal sign was dropped, so 12,5 was saved as 125
// gold. Every form that takes gold now refuses it and says to use a point.
describe('a gold amount typed with a decimal comma', () => {
  it('Settings: the budget shows the message and cannot be saved', async () => {
    const { writes } = server()
    show(<SettingsPage />)
    type(await screen.findByLabelText('Budget'), '12,5')
    expect(screen.getByText(USE_A_POINT)).toBeTruthy()
    const save = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement
    expect(save.disabled).toBe(true)
    fireEvent.submit(save.closest('form')!)
    expect(writes()).toEqual([])
  })

  it('Settings: the digest profit shows the message and cannot be saved', async () => {
    const { writes } = server({ ...SETTINGS, settings: { ...SETTINGS.settings, digest: true } })
    show(<SettingsPage />)
    type(await screen.findByLabelText('Conservative profit at least'), '2,5')
    expect(screen.getByText(`Digest: ${USE_A_POINT}.`)).toBeTruthy()
    const save = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement
    expect(save.disabled).toBe(true)
    fireEvent.submit(save.closest('form')!)
    expect(writes()).toEqual([])
  })

  it('Settings: 1,500 is still 1,500 gold', async () => {
    const { writes } = server()
    show(<SettingsPage />)
    type(await screen.findByLabelText('Budget'), '1,500')
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(writes()).toHaveLength(1))
    expect(writes()[0].body).toMatchObject({ budget: 15_000_000 })
  })

  it('the wizard: the budget shows the message and is not saved', async () => {
    const { writes } = server()
    show(<WizardPage />, { path: '/welcome?step=budget' })
    type(await screen.findByLabelText('Budget'), '12,5')
    expect(screen.getByText(USE_A_POINT)).toBeTruthy()
    const save = screen.getByRole('button', { name: 'Save and continue' }) as HTMLButtonElement
    expect(save.disabled).toBe(true)
    fireEvent.submit(save.closest('form')!)
    expect(writes()).toEqual([])
  })

  it('the wizard: the wallet gold shows the message and is not saved', async () => {
    const { writes } = server()
    show(<WizardPage />, { path: '/welcome?step=extras' })
    type(await screen.findByLabelText('Gold on your characters now'), '250,5')
    expect(screen.getByText(USE_A_POINT)).toBeTruthy()
    const save = screen.getByRole('button', { name: 'Save and continue' }) as HTMLButtonElement
    expect(save.disabled).toBe(true)
    fireEvent.submit(save.closest('form')!)
    expect(writes()).toEqual([])
  })

  it('Inventory: the wallet form shows the message and is not saved', () => {
    const { writes } = server()
    show(<WalletForm current={null} onClose={() => {}} />)
    const field = screen.getByRole('textbox', { name: 'Wallet gold' })
    expect(screen.queryByRole('alert')).toBeNull() // nothing typed yet: no complaint
    type(field, '12,5')
    expect(screen.getByRole('alert').textContent).toBe(USE_A_POINT)
    const save = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement
    expect(save.disabled).toBe(true)
    fireEvent.submit(field.closest('form')!)
    expect(writes()).toEqual([])
    type(field, 'abc')
    expect(screen.getByRole('alert').textContent).toBe('Enter gold, e.g. 1250 or 1250g 30s')
  })

  it('the alert rule dialog: a price and a minimum profit give the message, not a rule', () => {
    const form: RuleForm = {
      kind: 'opportunity',
      house_id: 111,
      sku_id: 7,
      price: '2,5',
      field: 'min',
      z: '',
      min_profit: '2,5',
      min_confidence: '0,6',
      strategy: '',
      gain_pct: '',
      loss_pct: '',
      falling: false,
      note: '',
    }
    expect(ruleParams(form)).toEqual({ error: USE_A_POINT })
    expect(ruleParams({ ...form, kind: 'price_below' })).toEqual({ error: USE_A_POINT })
    // Confidence is a plain number, where the comma was and is read as the decimal sign.
    expect(ruleParams({ ...form, min_profit: '2.5' })).toEqual({ params: { min_profit: 25_000, min_confidence: 0.6 } })
  })
})

// i-7: no error boundary anywhere, so a page that threw while rendering left a blank
// screen. (The amount that showed it, 13 digits of gold in a field with a live preview, is
// refused by parseGold now.)
describe('a very large amount in a gold field', () => {
  it('Settings: 13 digits show the "too much" message and the page stays', async () => {
    server()
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})
    show(<SettingsPage />)
    type(await screen.findByLabelText('Budget'), '1000000000000') // 10^16 copper, above 2^53
    expect(screen.getByText('Too much: 100,000,000,000 gold at most')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement).disabled).toBe(true)
    expect(errors).not.toHaveBeenCalled()
  })
})

describe('a page that throws while it renders', () => {
  function Broken(): never {
    throw new RangeError('not an integer copper amount: 10000000000000000')
  }
  function Sometimes() {
    const [broken, setBroken] = useState(false)
    if (broken) throw new Error('secret detail of the failure')
    return <button onClick={() => setBroken(true)}>Break</button>
  }

  it('shows a message with a way out instead of a blank screen, without the error text', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    show(
      <PageBoundary>
        <Broken />
      </PageBoundary>,
    )
    expect(screen.getByRole('alert').textContent).toContain('Something went wrong on this page')
    expect(screen.getByRole('button', { name: 'Reload' })).toBeTruthy()
    expect(document.body.textContent).not.toContain('copper amount')
  })

  it('shows the next page again after a click in the navigation', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    show(
      <>
        <Link to="/other">Other page</Link>
        <PageBoundary>
          <Routes>
            <Route path="/" element={<Sometimes />} />
            <Route path="/other" element={<p>The other page</p>} />
          </Routes>
        </PageBoundary>
      </>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Break' }))
    expect(screen.getByRole('alert')).toBeTruthy()
    expect(document.body.textContent).not.toContain('secret detail')
    fireEvent.click(screen.getByText('Other page'))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('The other page')).toBeTruthy()
  })
})

describe('saving Settings', () => {
  it('Blackwater is off, is switched on with one key, and is not offered at home there', async () => {
    const { state, writes } = server()
    const { qc } = show(<SettingsPage />)
    const box = (await screen.findByLabelText(/^Trade on Blackwater/)) as HTMLInputElement
    expect(box.checked).toBe(false)
    fireEvent.click(box)
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(writes().map((c) => c.body)).toEqual([{ trade_blackwater: true }]))
    state.now = { ...SETTINGS, settings: { ...SETTINGS.settings, home_house: 117 } }
    await qc.invalidateQueries({ queryKey: ['settings'] })
    await waitFor(() => expect(screen.queryByLabelText(/^Trade on Blackwater/)).toBeNull())
  })

  // i-5: only the crafting queries were refreshed, so the Dashboard kept the plan sized
  // for the old budget and Flips the old profile's list.
  it('marks what depends on the settings as out of date', async () => {
    const { writes } = server()
    const qc = client()
    // The Dashboard, Flips and Inventory were open a moment ago: their answers are cached.
    const depends = [['plan'], ['opportunities', ''], ['onboarding'], ['readiness', null], ['ledger', 'positions', undefined], ['crafting', ''], ['recipe', 5, null]]
    for (const key of depends) qc.setQueryData(key, {})
    qc.setQueryData(['onboarding'], ONBOARDING)
    qc.setQueryData(['session'], { authenticated: true, user: { user_id: 1, username: 'a', is_admin: false } })
    show(<SettingsPage />, { qc })
    type(await screen.findByLabelText('Budget'), '100')
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(qc.getQueryData<S>(['settings'])?.settings.budget).toBe(1_000_000))
    expect(writes().map((c) => c.body)).toEqual([{ budget: 1_000_000 }])
    for (const key of depends) expect(qc.getQueryState(key)?.isInvalidated, String(key[0])).toBe(true)
    // The settings are set from the answer and the session did not change.
    expect(qc.getQueryState(['settings'])?.isInvalidated).toBe(false)
    expect(qc.getQueryState(['session'])?.isInvalidated).toBe(false)
  })

  // i-6: the form kept a copy of all settings from the moment the page was opened and
  // Save sent every key of it, so saved views and the onboarding state of that moment
  // were written back over newer ones.
  it('sends only what the user changed, not the keys of other pages', async () => {
    const { state, writes } = server()
    const qc = client()
    show(<SettingsPage />, { qc })
    const budget = (await screen.findByLabelText('Budget')) as HTMLInputElement
    const save = () => screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement

    // Meanwhile, in a second tab or on the phone: a view is saved on Market, the "getting
    // started" card is dismissed and the risk profile is changed. This tab learns of it at
    // its next refetch (window focus).
    state.now = {
      ...SETTINGS,
      settings: {
        ...SETTINGS.settings,
        risk_profile: 'aggressive',
        views: { market: [{ name: 'Cheap cloth', query: 'class=7&max_z=-1.5', hidden: [] }] as never[], flips: [] },
        onboarding: { wizard_done: true, dismissed: true, confirmed: ['plan'] as never[], seen_news: '2026-12-17' as never },
      },
    }
    await qc.invalidateQueries({ queryKey: ['settings'] })
    // The form follows what it did not edit, and is not "changed" by it.
    await waitFor(() => expect(screen.getByLabelText('Risk profile').textContent).toContain('aggressive'))
    expect(save().disabled).toBe(true)

    type(budget, '100')
    fireEvent.click(screen.getByLabelText('New-snapshot digest'))
    fireEvent.click(save())
    await waitFor(() => expect(writes()).toHaveLength(1))
    expect(writes()[0].body).toEqual({ budget: 1_000_000, digest: true })
    await waitFor(() => expect(save().disabled).toBe(true))
    expect(state.now.settings.views.market).toHaveLength(1)
    expect(state.now.settings.onboarding.dismissed).toBe(true)
    expect(state.now.settings.risk_profile).toBe('aggressive')
  })

  it('keeps a field the user edited when the settings are read again, and Reset drops it', async () => {
    const { state } = server()
    const qc = client()
    show(<SettingsPage />, { qc })
    const budget = (await screen.findByLabelText('Budget')) as HTMLInputElement
    type(budget, '100')
    state.now = { ...SETTINGS, settings: { ...SETTINGS.settings, budget: 7_770_000 } }
    await qc.invalidateQueries({ queryKey: ['settings'] })
    expect(budget.value).toBe('100')
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    await waitFor(() => expect(budget.value).toBe('777g 00s 00c'))
    expect((screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement).disabled).toBe(true)
  })
})

// i-11: the "getting started" card ticks "Log your first trade", "Enter the gold you
// have" and "Set your first alert" from the ledger, the wallet and the rules, but a write
// to them did not mark the card's answer as out of date.
describe('after a write', () => {
  it('a logged trade, a wallet entry and a new alert rule mark the onboarding card as out of date', async () => {
    const qc = client()
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    const card = { show_card: true, steps: [{ id: 'trade', kind: 'action', done: false }] }

    qc.setQueryData(['onboarding'], card)
    qc.setQueryData(['plan'], {})
    const ledger = renderHook(() => useLedgerWrite(async () => ({ trade_ids: [1] })), { wrapper })
    ledger.result.current.mutate(undefined)
    await waitFor(() => expect(qc.getQueryState(['plan'])?.isInvalidated).toBe(true)) // as before
    expect(qc.getQueryState(['onboarding'])?.isInvalidated).toBe(true)

    qc.setQueryData(['onboarding'], card) // fresh again
    qc.setQueryData(['alerts', 'rules'], {})
    expect(qc.getQueryState(['onboarding'])?.isInvalidated).toBe(false)
    const alert = renderHook(() => useAlertWrite(async () => ({ rule_id: 1 })), { wrapper })
    alert.result.current.mutate(undefined)
    await waitFor(() => expect(qc.getQueryState(['alerts', 'rules'])?.isInvalidated).toBe(true)) // as before
    expect(qc.getQueryState(['onboarding'])?.isInvalidated).toBe(true)
  })
})

// The user's answer Q12: a tick on the Dashboard clears when the plan later offers a new
// buy of the same item on the same day. Before, the tick was kept per house and item for
// the realm day, so the new offer was shown as done.
describe('the ticks of the daily plan', () => {
  const plan = (rows: unknown[]) => ({
    settings: { profile: 'balanced', budget: 1_000_000, home_house: 111 },
    snapshots: [],
    needs_budget: false,
    buys: rows,
    crafts: [],
    sells: [],
    totals: { budget: 1_000_000, held: 0, used: 2_400, capital: 2_400, exp_profit: 1_200, cons_profit: 600 },
    skipped: {},
  })

  it('a tick stays on the row it was set on and is not shown on a new offer of the same item', async () => {
    const FIVE = '2026-12-16T05:02:32Z'
    const SIX = '2026-12-16T06:02:31Z'
    const state = { plan: plan([buy(FIVE, 20)]) }
    mockApi((url) => {
      if (url === '/api/plan') return state.plan
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
      return {}
    })
    // The buy of the 05:02 plan was logged with "I bought this": its tick is stored.
    localStorage.setItem('fah.done.v1', JSON.stringify({ user: 1, day: realmDay(), keys: [`buy:111:6@${FIVE}`] }))
    const { qc } = show(<DailyPlan />)
    const row = () => screen.getByTestId('action-row')
    await waitFor(() => expect(row().getAttribute('data-done')).toBe('true'))
    expect(screen.getByTestId('plan-todo').textContent).toBe('1 of 1 done')

    // The next snapshot: the plan offers the item again (new cheap units were listed).
    state.plan = plan([buy(SIX, 12)])
    await qc.invalidateQueries({ queryKey: ['plan'] })
    await waitFor(() => expect(row().getAttribute('data-done')).toBe('false'))
    expect((screen.getByRole('checkbox', { name: 'I bought Linen Cloth' }) as HTMLInputElement).checked).toBe(false)
    // What was done stays counted; the new offer is one more thing to do.
    expect(screen.getByTestId('plan-todo').textContent).toBe('1 of 2 done')
    localStorage.clear()
  })

  // In a narrow window and on a phone the row itself has no room for them.
  it('an opened row says the cost and the confidence, a sale its average cost', async () => {
    mockApi((url) => {
      if (url === '/api/plan')
        return {
          ...plan([buy('2026-12-16T05:02:32Z', 20)]),
          sells: [{ house_id: 111, sku_id: 9, qty: 5, avg_cost: 12_345, cost_basis: 61_725, name: 'Good 9', quality: 1, icon: null, suffix_name: null, advice: null }],
        }
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
      return {}
    })
    show(<DailyPlan />)
    const [bought, sold] = await screen.findAllByTestId('action-row')
    expect(screen.queryAllByTestId('row-figures')).toHaveLength(0)
    for (const row of [bought, sold]) fireEvent.click(within(row).getAllByRole('button')[0])
    const said = (row: HTMLElement) => within(row).getByTestId('row-figures').textContent
    expect(said(bought)).toBe('24s 00ccost80%confidence')
    expect(said(sold)).toBe('1g 23s 45cavg cost')
  })

  it('says why deals were left out, for one and for several', async () => {
    mockApi((url) => {
      if (url === '/api/plan') return { ...plan([]), skipped: { 'does not fit': 3, 'sku already in the plan': 1, 'something new': 0 } }
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
      return {}
    })
    show(<DailyPlan />)
    expect(await screen.findByText('Left out: 3 without room in the budget, 1 of an item already in the plan.')).toBeTruthy()
  })

  it('says which transmutes are on cooldown', async () => {
    const waits = { characters: 1, waiting: 1, ready_at: '2026-12-28T10:00:00Z', cast_at: '2026-12-26T11:00:00Z', recipe: 'Transmute: Arcanite', shared: true }
    mockApi((url) => {
      if (url === '/api/plan') return { ...plan([]), cooldowns: [waits] }
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
      return {}
    })
    show(<DailyPlan />)
    expect(await screen.findByText(/^The big transmutes are on cooldown until 28\/12\/2026/)).toBeTruthy()
  })

  // After the import of a whole stock: "To do 1 of 90 done", and a page of rows to scroll.
  it('a long sell list shows its best ten rows, and "To do" counts ten sales', async () => {
    const position = (sku_id: number) => ({
      house_id: 111, sku_id, qty: 5, avg_cost: 100, cost_basis: 500, name: `Good ${sku_id}`, quality: 1, icon: null, suffix_name: null,
      advice: { option: { name: 'now', price: 200, duration: 24, value: 900, q: 1, expected_days: 1 }, options: [], reason: '', flags: [], profit: 400 },
    })
    const sparks: string[] = []
    mockApi((url) => {
      if (url === '/api/plan') return { ...plan([]), sells: Array.from({ length: 12 }, (_, n) => position(n + 1)) }
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/sparks')) {
        sparks.push(new URL(url, 'http://localhost').searchParams.get('skus') ?? '')
        return { days: 7, bucket_hours: 4, series: {} }
      }
      return {}
    })
    localStorage.setItem('fah.done.v1', JSON.stringify({ user: 1, day: realmDay(), keys: ['sell:111:3'] }))
    show(<DailyPlan />)
    const list = await screen.findByTestId('plan-sells')
    const names = () => within(list).getAllByTestId('action-row').map((row) => row.dataset.key)
    await waitFor(() => expect(names()).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => `sell:111:${n}`)))
    expect(within(list).getByText('12 positions')).toBeTruthy()
    expect(screen.getByTestId('plan-todo').textContent).toBe('1 of 10 done')
    expect(sparks).toEqual(['1,2,3,4,5,6,7,8,9,10'])

    fireEvent.click(within(list).getByRole('button', { name: 'Show all 12', expanded: false }))
    expect(names()).toHaveLength(12)
    expect(screen.getByTestId('plan-todo').textContent).toBe('1 of 10 done') // the same ten
    fireEvent.click(within(list).getByRole('button', { name: 'Show the best 10 only', expanded: true }))
    expect(names()).toHaveLength(10)
    localStorage.clear()
  })
})

// A follow-up of h2-7: the API answers with the 1,000 best rows at most and says
// `truncated` when more matched; the page did not show it.
describe('the Flips page', () => {
  const answer = (truncated: boolean, over: object = {}) => ({
    houses: [111],
    settings: { profile: 'balanced', budget: 1_000_000, home_house: 111, tiers: ['A', 'B'], min_roi: 0.1, min_profit: 5_000, vendor_min_profit: 100, max_position_pct: 0.2 },
    snapshots: [],
    counts: { dip: 1_500 },
    rows: [1, 2, 3].map((id) => buy('2026-12-16T05:02:32Z', 20, id)),
    truncated,
    ...over,
  })
  const open = (truncated: boolean, over: object = {}, path = '/flips') => {
    mockApi((url) => {
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/opportunities')) return answer(truncated, over)
      if (url.startsWith('/api/sparks')) return { days: 7, bucket_hours: 4, series: {} }
      return url === '/api/settings' ? SETTINGS : {}
    })
    show(<FlipsPage />, { path })
  }
  const chips = () => screen.getAllByRole('tab').map((t) => t.textContent?.replace(/[\d,\s]+$/, ''))

  it('offers no cross-house trades and no second house while Blackwater is switched off', async () => {
    open(false)
    await screen.findByText(/balanced profile/)
    expect(chips()).toEqual(['All', 'Dip buy', 'Vendor flip', 'Cycle trade', 'Crafting'])
    expect(screen.queryByLabelText('House')).toBeNull()
    expect(screen.queryByTestId('blackwater-off')).toBeNull() // the list has rows
  })

  it('offers both once it is switched on', async () => {
    open(false, { houses: [111, 117] })
    await screen.findByText(/balanced profile/)
    expect(chips()).toContain('Cross-house')
    expect(screen.getByLabelText('House').textContent).toBe('All')
  })

  it('an empty list names the switch, and a saved view can still be cleared', async () => {
    open(false, { rows: [], counts: {} }, '/flips?strategy=route&house=117')
    expect((await screen.findByTestId('blackwater-off')).querySelector('a')?.getAttribute('href')).toBe('/settings')
    expect(chips()).toContain('Cross-house')
    expect(screen.getByLabelText('House').textContent).toBe('Blackwater')
  })

  it('says that only the best rows are shown when the answer was cut', async () => {
    open(true)
    await screen.findByText(/balanced profile · 1,500 opportunities/)
    // The number is the rows of the answer (1,000 from the API; three here).
    expect(screen.getByTestId('flips-truncated').textContent).toBe('The best 3 are shown.')
  })

  it('says nothing when the answer holds every row', async () => {
    open(false)
    await screen.findByText(/balanced profile · 1,500 opportunities/)
    expect(screen.queryByTestId('flips-truncated')).toBeNull()
  })
})

// A follow-up of l-2: positions without a market price count at what was paid. The
// Inventory tiles say how much of the net worth that is; the Dashboard's tile did not.
describe("the Dashboard's net worth", () => {
  const positions = (liquidation_at_cost: number) => ({
    user_id: 1,
    items: [{}, {}],
    totals: { cost_basis: 900_000, liquidation: 1_100_000, fair: 1_200_000, liquidation_at_cost, fair_at_cost: 0 },
    snapshots: [],
    wallet: { set: { copper: 5_000_000, ts: '2026-12-18T10:00:00Z' }, estimated: 5_000_000 },
    net_worth: 6_100_000,
  })
  const open = (liquidation_at_cost: number) => {
    mockApi((url) => {
      if (url.startsWith('/api/positions')) return positions(liquidation_at_cost)
      if (url.startsWith('/api/pnl')) return { group: 'day', from: '2026-11-19', to: '2026-12-18', rows: [], total: 0 }
      if (url.startsWith('/api/networth')) return { from: '2026-11-19', to: '2026-12-18', wallet_set: true, points: [] }
      return {}
    })
    show(<ProfitCard />)
  }

  it('says how much of it is positions counted at cost', async () => {
    open(250_000)
    const note = await screen.findByTestId('networth-at-cost')
    expect(note.textContent).toBe('of which 25g 00s 00c at cost: not listed now')
  })

  it('says nothing when every position has a price', async () => {
    open(0)
    await screen.findByText('Net worth · 2 positions')
    await waitFor(() => expect(screen.getByTestId('dashboard-profit').textContent).toContain('610g'))
    expect(screen.queryByTestId('networth-at-cost')).toBeNull()
  })
})

// "To check" of the review: the Search box of Crafting wrote `q` to the URL on every key
// press and `q` is a parameter of the request, so typing "mooncloth" sent nine requests,
// each answered with the whole recipe list.
describe('the Crafting page', () => {
  it('asks the API once the typing pauses, not on every key press', async () => {
    const calls = mockApi((url) => {
      if (url.startsWith('/api/crafting')) return { house: 111, computed_at: null, professions: [], mine: [], snapshot: null, rows: [] }
      return url === '/api/settings' ? SETTINGS : {}
    })
    const asked = () => calls.filter((c) => c.url.startsWith('/api/crafting')).map((c) => new URLSearchParams(c.url.split('?')[1]).get('q'))
    show(<CraftingPage />, { path: '/crafting' })
    const box = (await screen.findByLabelText('Search')) as HTMLInputElement
    await waitFor(() => expect(asked()).toEqual([null]))
    const word = 'mooncloth'
    for (let i = 1; i <= word.length; i++) type(box, word.slice(0, i))
    expect(box.value).toBe(word) // the field follows the keys at once
    await waitFor(() => expect(asked()).toContain(word))
    expect(asked()).toEqual([null, word])
  })

  it('marks a product that vendors sell, because the list has it at any price', async () => {
    const row = { recipe_id: 7, recipe: 'Spinefin Soup', flags: ['vendor_sold'] }
    mockApi((url) => {
      if (url.startsWith('/api/crafting')) return { house: 111, computed_at: null, professions: [], mine: [], snapshot: null, rows: [row] }
      return url === '/api/settings' ? SETTINGS : {}
    })
    show(<CraftingPage />, { path: '/crafting' })
    const badge = await screen.findByText('vendors sell it')
    expect(badge.getAttribute('title')).toContain('recommended only at a price below theirs')
  })
})

// "To check" of the review: the CSV import called `fetch` itself, so a 401 did not lead
// to the login page and a proxy's 502 page showed as a JSON syntax error.
describe('the CSV import request', () => {
  const RESULT = { dry_run: true, rows: 2, valid: 1, imported: 0, errors: [{ line: 3, message: 'qty must be a whole number' }] }

  it('sends the text as CSV with the header the API requires', async () => {
    const seen: RequestInit[] = []
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init: RequestInit) => (seen.push(init), json(200, { ...RESULT, errors: [] }))))
    await postCsv('ts,house\n', true)
    expect(seen[0].method).toBe('POST')
    expect(seen[0].body).toBe('ts,house\n')
    expect(seen[0].headers).toMatchObject({ 'Content-Type': 'text/csv', 'X-Requested-With': 'fah' })
  })

  it('a 400 with per-line errors is a result to show', async () => {
    mockApi(() => json(400, RESULT))
    expect(await postCsv('x', true)).toEqual(RESULT)
  })

  it('a 400 without them is an error with the message of the API', async () => {
    mockApi(() => json(400, { error: 'CSV must be UTF-8' }))
    await expect(postCsv('x', true)).rejects.toThrow('CSV must be UTF-8')
  })

  it('a 401 leads to the login page like every other request', async () => {
    const toLogin = vi.fn()
    setUnauthorizedHandler(toLogin)
    mockApi(() => json(401, { error: 'not logged in' }))
    await expect(postCsv('x', false)).rejects.toBeInstanceOf(ApiError)
    expect(toLogin).toHaveBeenCalledTimes(1)
    setUnauthorizedHandler(null)
  })

  it('a 502 page of the proxy is "502 Bad Gateway", not a JSON syntax error', async () => {
    mockApi(() => new Response('<html>502 Bad Gateway</html>', { status: 502, statusText: 'Bad Gateway' }))
    await expect(postCsv('x', false)).rejects.toThrow('502 Bad Gateway')
  })
})

// "To check" of the review: ages were computed with the browser's clock against the
// server's timestamps. A clock that runs behind showed "in 3 min old" in green; one that
// is half an hour ahead or behind moved the 75-minute limit by half an hour.
describe('the age of the data on a browser whose clock is wrong', () => {
  const SERVER_NOW = '2026-12-18T12:00:00Z'
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client()}>{children}</QueryClientProvider>
  /** The browser's clock is `behind` minutes behind the server's; the health was read. */
  async function withClock(behindMinutes: number) {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(Date.parse(SERVER_NOW) - behindMinutes * 60_000)
    mockApi((url) => (url === '/api/health' ? { ok: true, database: true, collector_stale: false, stale_after_minutes: 100, snapshot_ts: null, streams: [], now: SERVER_NOW } : {}))
    const health = renderHook(() => useHealth(), { wrapper })
    await waitFor(() => expect(health.result.current.isSuccess).toBe(true))
  }
  afterEach(() => {
    vi.useRealTimers()
    syncClock(new Date().toISOString())
  })

  it('a clock 3 minutes behind: a snapshot of 2 minutes ago is "2 min old", not "in 1 min old"', async () => {
    await withClock(3)
    show(<SnapshotAge ts="2026-12-18T11:58:00Z" />)
    expect(screen.getByText(/old$/).textContent).toBe('data 2 min old')
  })

  it('a clock 30 minutes behind: data of 80 minutes ago is past the 75-minute limit', async () => {
    await withClock(30)
    show(<SnapshotAge ts="2026-12-18T10:40:00Z" />)
    const badge = screen.getByText(/old$/)
    expect(badge.textContent).toBe('data 1 h 20 min old')
    expect(badge.className).toContain('warn')
  })

  it('a clock 30 minutes ahead: data of 50 minutes ago is still fresh', async () => {
    await withClock(-30)
    show(<SnapshotAge ts="2026-12-18T11:10:00Z" />)
    const badge = screen.getByText(/old$/)
    expect(badge.textContent).toBe('data 50 min old')
    expect(badge.className).not.toContain('warn')
  })
})

// "To check" of the review: the ledger table built its columns anew on every render (they
// depended on the delete mutation's result object, which is new each time), so React took
// every cell out and put a new one in: the pencil and the bin a user was about to click,
// or had the keyboard focus on, were replaced.
describe('the positions table of Inventory', () => {
  const POSITION = {
    house_id: 111, sku_id: 1, qty: 5, avg_cost: 12_000, cost_basis: 60_000, first_ts: '2026-12-18T14:05:37Z', strategies: [], min_price: 15_000, fv: null,
    liquidation: 70_000, fair: null, unrealized: 10_000, name: 'Linen Cloth', quality: 1, icon: null, suffix_name: null,
    advice: { option: { name: 'now', price: 14_999, duration: 12, value: 70_000, q: 1, expected_days: 1 }, options: [], reason: 'sells today', flags: [] },
  }

  it('keeps its buttons in place when the page draws again', async () => {
    mockApi((url) => {
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/positions')) {
        return { user_id: 1, items: [POSITION], totals: { cost_basis: 60_000, liquidation: 70_000, fair: 0, liquidation_at_cost: 0, fair_at_cost: 0 }, snapshots: [], wallet: { set: null, estimated: null }, net_worth: null }
      }
      if (url.startsWith('/api/trades')) return { items: [], total: 0 }
      if (url.startsWith('/api/pnl')) return { group: 'day', from: '2026-11-19', to: '2026-12-18', rows: [], total: 0 }
      if (url.startsWith('/api/networth')) return { from: '2026-11-19', to: '2026-12-18', wallet_set: false, points: [] }
      if (url.startsWith('/api/advice-scores')) return { items: [], summary: {} }
      return {}
    })
    const qc = client()
    const tree = () => (
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <InventoryPage />
        </MemoryRouter>
      </QueryClientProvider>
    )
    const view = show(<InventoryPage />, { qc })
    const sold = await within(screen.getByTestId('positions')).findByRole('button', { name: 'Sold' })
    sold.focus()
    view.rerender(tree())
    view.rerender(tree())
    expect(sold.isConnected).toBe(true)
    expect(document.activeElement).toBe(sold)
  })
})

describe('realized profit on Inventory', () => {
  // a unit held at 560 and sold at 504, and the deposit of another listing of the item
  const NUMBERS = { qty: 1, proceeds: 479, cost: 563, deposits_lost: 3, profit: -84, trades: 2 }
  const FIELDS = { name: 'Linen Cloth', quality: 1, icon: null, suffix_name: null }

  const POINTS = [
    { day: '2026-12-17', wallet: 70_572, positions: 560, at_cost: 0, cost_basis: 560, total: 71_132 },
    { day: '2026-12-18', wallet: 70_569, positions: 0, at_cost: 0, cost_basis: 0, total: 70_569 },
  ]
  const serve = () =>
    mockApi((url) => {
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      if (url.startsWith('/api/positions')) {
        return { user_id: 1, items: [], totals: { cost_basis: 0, liquidation: 0, fair: 0, liquidation_at_cost: 0, fair_at_cost: 0 }, snapshots: [], wallet: { set: null, estimated: null }, net_worth: null }
      }
      if (url.startsWith('/api/trades')) return { items: [], total: 0 }
      if (url.startsWith('/api/pnl')) {
        const group = new URL(url, 'http://x').searchParams.get('group')
        const days = [{ key: '2026-12-17', ...NUMBERS, profit: 1_234_567 }, { key: '2026-12-18', ...NUMBERS }]
        const rows = { item: [{ key: 1, ...FIELDS, ...NUMBERS }], strategy: [{ key: null, ...NUMBERS }], day: days }[group as 'item' | 'strategy' | 'day']
        return { group, from: '2026-11-19', to: '2026-12-18', rows, total: -84 }
      }
      if (url.startsWith('/api/networth')) return { from: '2026-11-19', to: '2026-12-18', wallet_set: true, points: POINTS }
      if (url.startsWith('/api/advice-scores')) return { items: [], summary: {} }
      return {}
    })

  it('names the lost deposits in both tables, so that the rows add up', async () => {
    serve()
    show(<InventoryPage />)
    for (const [group, first, name] of [['item', 'Item', 'Linen Cloth'], ['strategy', 'Strategy', 'None']]) {
      const table = within(await screen.findByTestId(`pnl-${group}`))
      await table.findByText(name)
      const heads = [first, 'Units', 'Proceeds', 'Lost deposits', 'Profit']
      expect(table.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(heads)
      const [, row, total] = table.getAllByRole('row').map((r) => [...r.children] as HTMLTableCellElement[])
      expect(row.map((c) => c.textContent)).toEqual([name, '1', '4s 79c', '3c', '-84c'])
      expect(row.slice(1).map((c) => c.dataset.label)).toEqual(heads.slice(1)) // on a phone
      expect(total.map((c) => c.textContent)).toEqual(['Total', '-84c'])
      expect(total.reduce((n, c) => n + c.colSpan, 0)).toBe(heads.length)
    }
  })

  it('draws the profit of a day and the net worth in copper, as they come', async () => {
    serve()
    show(<InventoryPage />)
    const profit = chartOption(await within(screen.getByTestId('profit')).findByTestId('chart'))
    expect(profit.series.map((s) => s.data)).toMatchObject([[{ value: 1_234_567 }, { value: -84 }]])
    const worth = chartOption(await within(document.getElementById('inv-networth')!).findByTestId('chart'))
    expect(worth.series.map((s) => s.data)).toEqual([[71_132, 70_569], [70_572, 70_569], [560, 0]])
    expect([profit.yAxis, worth.yAxis]).toEqual([GOLD_AXIS, GOLD_AXIS])
  })
})

describe('the ledger table', () => {
  const TRADE = {
    trade_id: 41, ts: '2026-12-18T14:05:37Z', house_id: 111, sku_id: 1, side: 'buy', qty: 5, unit_price: 12_000, total: 60_000, cut: 0,
    cut_computed: false, strategy: null, opp_id: null, batch: null, to_house: null, note: '', source: 'form', realized: null, craft_cost: null, name: 'Linen Cloth',
  }

  it('keeps its buttons in place when the page draws again', async () => {
    mockApi((url) => (url.startsWith('/api/trades') ? { items: [TRADE], total: 1 } : {}))
    const qc = client()
    const onEdit = () => {}
    const tree = () => (
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <LedgerTable onEdit={onEdit} />
        </MemoryRouter>
      </QueryClientProvider>
    )
    const view = show(<LedgerTable onEdit={onEdit} />, { qc })
    const pencil = await screen.findByRole('button', { name: 'Edit trade' })
    pencil.focus()
    view.rerender(tree())
    view.rerender(tree())
    expect(pencil.isConnected).toBe(true)
    expect(document.activeElement).toBe(pencil)
  })
})

describe('the keyboard on a long page', () => {
  it.each([false, true])('is back where it was when a dialog closes (a field of it takes the focus at once: %s)', async (atOnce) => {
    function Page() {
      const [open, setOpen] = useState(false)
      return (
        <>
          <button onClick={() => setOpen(true)}>Edit</button>
          {open && (
            <Dialog title="A form" onClose={() => setOpen(false)}>
              <input aria-label="Quantity" autoFocus={atOnce} />
            </Dialog>
          )}
        </>
      )
    }
    show(<Page />)
    const edit = screen.getByRole('button', { name: 'Edit' })
    edit.focus()
    fireEvent.click(edit)
    await waitFor(() => expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true))
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    await waitFor(() => expect(document.activeElement).toBe(edit))
  })

  it('goes along when the section bar jumps to a section', () => {
    Element.prototype.scrollIntoView = vi.fn()
    show(
      <>
        <SectionBar sections={[{ id: 'totals', label: 'Totals' }, { id: 'ledger', label: 'Ledger' }]} />
        <section id="ledger" />
      </>,
    )
    fireEvent.click(screen.getByRole('link', { name: 'Ledger' }))
    expect(document.activeElement?.id).toBe('ledger')
  })
})

// "To check" of the review, on the Alerts page (two small edits in `pages/Alerts.tsx`).
describe('the Alerts page', () => {
  const RULE = { rule_id: 7, kind: 'price_below', params: { house_id: 111, sku_id: 1, price: 5_000, field: 'min' }, enabled: true, builtin: false, last_fired: null, item: { sku_id: 1, name: 'Linen Cloth', quality: 1, icon: null, suffix_name: null } }
  const ALERTS = { rules: [RULE], discord: false, options: { kinds: ['price_below'], fields: ['min', 'market'], strategies: [], houses: [111] }, defaults: { min_profit: 10_000, min_confidence: 0.6 } }

  function open(events: (before: string | null) => Answer) {
    return mockApi((url) => {
      if (url.startsWith('/api/alerts/events')) return events(new URLSearchParams(url.split('?')[1]).get('before'))
      if (url === '/api/alerts') return ALERTS
      if (url === '/api/session') return { user: { user_id: 1, username: 'anna', is_admin: false } }
      return url === '/api/settings' ? SETTINGS : {}
    })
  }

  // "Older" read the cursor of the page that is still shown while the next one loads, so
  // two quick clicks put the same page into the history twice.
  it('History: a second quick click on "Older" does not page twice', async () => {
    let release = () => {}
    const second = new Promise<unknown>((resolve) => (release = () => resolve({ events: [], next_before: 50 })))
    open((before) => (before == null ? { events: [], next_before: 100 } : second))
    show(<AlertsPage />, { path: '/alerts' })
    const older = (await screen.findByRole('button', { name: 'Older' })) as HTMLButtonElement
    const newer = screen.getByRole('button', { name: 'Newer' }) as HTMLButtonElement
    await waitFor(() => expect(older.disabled).toBe(false))
    fireEvent.click(older)
    fireEvent.click(older) // the next page has not arrived yet
    release()
    await waitFor(() => expect(older.disabled).toBe(false))
    fireEvent.click(newer) // one step back is the first page again
    await waitFor(() => expect(newer.disabled).toBe(true))
  })

  // The rules table had the same fault as the ledger: its columns depended on the result
  // objects of two mutations, so every cell was replaced on every render.
  it('the rules table keeps its buttons in place when the page draws again', async () => {
    open(() => ({ events: [], next_before: null }))
    const qc = client()
    const tree = () => (
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <AlertsPage />
        </MemoryRouter>
      </QueryClientProvider>
    )
    const view = show(<AlertsPage />, { qc })
    const pencil = await screen.findByRole('button', { name: 'Edit alert' })
    pencil.focus()
    view.rerender(tree())
    view.rerender(tree())
    expect(pencil.isConnected).toBe(true)
    expect(document.activeElement).toBe(pencil)
  })
})
