// The import page (spec 13 section 6) as the user meets it: the server is the example of the API
// (addon-import.example.json), changed for one rule each.
import { focusManager, onlineManager } from '@tanstack/react-query'
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { Link, Route, Routes } from 'react-router'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { GameTrades } from '@/components/addon/GameTrades'
import { type AddonBookRequest, type AddonEntry, type AddonInbox, type AddonReason, type AddonStockRow, api, OWN_ERROR } from '@/lib/api'
import example from '@/lib/addon-import.example.json'
import { shortTime } from '@/lib/addonImport'
import { settingsSaved, useLedgerWrite } from '@/lib/queries'
import { type Answer, type Call, json, mockApi, SETTINGS, show } from '@/lib/testing'
import { DashboardPage } from '@/pages/Dashboard'
import { ImportPage } from '@/pages/Import'
import { InventoryPage } from '@/pages/Inventory'

const EXAMPLE = example.inbox as unknown as AddonInbox
const [CORRECTION, PLAN, SURE, HAND, CRAFT, VENDOR, SHORT, SALE, SWORD, TUNIC] = EXAMPLE.entries
const TS = '2026-12-24T21:14:00Z'

const entry = (key: string, more: Partial<AddonEntry> = {}): AddonEntry => ({
  key, kind: 'purchase', guid: 'Player-1-0000000A', ts: '2026-12-24T19:00:00Z', house_id: 111, sku_id: 1, qty: 10, total: 9_590, ...more,
})
/** The example with other content. */
const inboxOf = (more: Partial<AddonInbox> = {}): AddonInbox => ({
  ...EXAMPLE, entries: [], questions: [], unknown: [], missing: [], stock: [], stock_equal: 0, gold: null, not_booked: [], not_booked_total: 0, bookings: [], ...more,
})
/** Nothing was ever uploaded. */
const NOTHING = inboxOf({ addon_ts: null, characters: [], version: { yours: null, offered: '1.0' } })
const upload = (more: object = {}) => ({ ...example.upload, damaged: 0, skipped: {}, new: 7, ...more })

const NO_POSITIONS = { user_id: 1, items: [], totals: { cost_basis: 0, liquidation: 0, fair: 0, liquidation_at_cost: 0, fair_at_cost: 0 }, snapshots: [], wallet: { set: null, estimated: null }, net_worth: null }
const NO_PLAN = {
  settings: { profile: 'balanced', budget: 1_000_000, home_house: 111 }, snapshots: [], needs_budget: false, buys: [], crafts: [], sells: [],
  totals: { budget: 1_000_000, held: 0, used: 0, capital: 0, exp_profit: 0, cons_profit: 0 }, skipped: {},
}

/** What the server answers; a test may change `inbox` while the page is open. */
interface Server {
  inbox: AddonInbox | (() => Answer)
  /** Answers of single requests, by method and path. */
  on: Record<string, (body: unknown) => Answer>
  trades: object[]
}

function serve(more: Partial<Server> = {}) {
  const server: Server = { inbox: EXAMPLE, on: {}, trades: [], ...more }
  const calls = mockApi((url, method, body) => {
    const path = url.replace('/api', '')
    const answer = server.on[`${method} ${path}`]
    if (answer) return answer(body)
    if (path === '/session') return { authenticated: true, user: { user_id: 1, username: 'anna', is_admin: false } }
    if (path === '/settings') return SETTINGS
    if (path === '/addon/inbox') return typeof server.inbox === 'function' ? server.inbox() : server.inbox
    if (path === '/plan') return { ...NO_PLAN, addon_ts: TS }
    if (path.startsWith('/positions')) return { ...NO_POSITIONS, addon_ts: TS }
    if (path.startsWith('/trades')) return { items: server.trades, total: server.trades.length }
    if (path.startsWith('/pnl')) return { group: 'day', from: '2026-11-19', to: '2026-12-18', rows: [], total: 0 }
    if (path.startsWith('/networth')) return { from: '2026-11-19', to: '2026-12-18', wallet_set: false, points: [] }
    if (path.startsWith('/alerts/events')) return { events: [], active: [], stale: false, unseen: 0 }
    if (path.startsWith('/health')) return { status: 'ok', now: TS, version: 'dev', streams: [] }
    return {}
  })
  return { server, calls, of: (what: string) => calls.filter((c) => `${c.method} ${c.url.replace('/api', '')}` === what) }
}

/** The page, once it knows who looks at it. */
async function open(page: ReactElement = <ImportPage />) {
  const view = show(page, { path: '/inventory/import' })
  await waitFor(() => expect(view.qc.getQueryData(['session'])).toBeDefined())
  return view
}
/** The page with this list on it. */
async function openList(inbox: AddonInbox, more: Partial<Server> = {}) {
  const s = serve({ inbox, ...more })
  const view = await open()
  await screen.findByTestId('addon-list')
  return { ...s, ...view }
}

const button = (name: string | RegExp, inside: HTMLElement = document.body) => within(inside).getByRole('button', { name })
const click = (name: string | RegExp, inside?: HTMLElement) => fireEvent.click(button(name, inside))
const bar = () => screen.getByTestId('addon-bar')
const line = (name: string, kind = 'purchase') =>
  within(screen.getByTestId(`addon-${kind}`)).getAllByTestId('addon-line').find((el) => within(el).queryByRole('button', { name: `Entries of ${name}` }))!
const tick = (name: string, kind?: string) => within(line(name, kind)).getAllByRole<HTMLInputElement>('checkbox')[0]
/** Opens a line and gives its entries. */
const entries = (name: string, kind?: string) => {
  click(`Entries of ${name}`, line(name, kind))
  return within(line(name, kind)).getAllByTestId('addon-entry')
}
const ask = (text: string | RegExp) => screen.getAllByTestId('addon-ask').find((el) => within(el).queryByText(text))!
const bodyOf = (calls: Call[]) => calls.at(-1)!.body as AddonBookRequest
const file = (name = 'ForeverAHTrader.lua', size = 10) => {
  const f = new File(['x'.repeat(10)], name)
  Object.defineProperty(f, 'size', { value: size })
  return f
}
const pick = (...files: File[]) => fireEvent.change(screen.getByLabelText('Saved file of the addon'), { target: { files } })

/** The sign before each sentence, its own colour if it has one, and the colour of the sentence. */
const signs = (inside: HTMLElement) =>
  [...inside.querySelectorAll('p > svg')].map((svg) => {
    const found = `${svg.classList.value} ${svg.parentElement!.className}`.match(/lucide-(check|info|triangle)|text-(pos|faint|neg|warn|muted)/g)
    return [...new Set(found)].join(' ')
  })

/** A request that is under way until the test answers it. */
function underWay() {
  let done = (_: unknown) => {}
  return { route: () => new Promise((resolve) => (done = resolve)), answer: (x: unknown) => done(x) }
}

const confirm = vi.fn(() => true)

beforeEach(() => {
  // jsdom has neither.
  Element.prototype.scrollIntoView = vi.fn()
  vi.stubGlobal('confirm', confirm)
  vi.spyOn(console, 'error')
})
afterEach(() => {
  cleanup()
  const { calls } = vi.mocked(console.error).mock
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  confirm.mockReset().mockReturnValue(true)
  expect(calls).toEqual([]) // React warns there
})

describe('who sees what', () => {
  it('opens the addon for every user, with the CSV import on a tab of its own', async () => {
    await openList(EXAMPLE)
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Addon', 'CSV file'])
    expect(screen.getByTestId('page-help').getAttribute('href')).toBe('/help/addon')
    fireEvent.mouseDown(screen.getByRole('tab', { name: 'CSV file' }))
    expect(await screen.findByText(/^Columns: ts/)).toBeTruthy()
    expect(screen.queryByTestId('addon-import')).toBeNull()
  })

  it.each([
    ['Inventory', <InventoryPage key="i" />],
    ['the Dashboard', <DashboardPage key="d" />],
  ])('says on %s how far the trades from the game go', async (_, page) => {
    serve()
    await open(page)
    const said = await screen.findByTestId('game-trades')
    expect(said.textContent).toBe(`Trades from the game up to ${shortTime(TS)}Import`)
    expect(within(said).getByRole('link', { name: 'Import' }).getAttribute('href')).toBe('/inventory/import')
  })

  it.each([null, undefined])('says nothing about trades from the game while there are none (%s)', (ts) => {
    expect(show(<GameTrades ts={ts} />).container.textContent).toBe('')
  })

  it('leads from Inventory to the import, and says there what goes together with a trade', async () => {
    const trade = { trade_id: 5, ts: TS, sku_id: 1, house_id: 111, qty: 6, unit_price: 25, total: 150, cut: 0, strategy: null, opp_id: null, note: null, batch: null, to_house: null, source: 'addon', name: 'Cloth', quality: 1, icon: null, suffix_name: null, bonus_key: '', profit: null }
    serve({ trades: [{ ...trade, side: 'vendor_sell' }, { ...trade, trade_id: 6, side: 'sell' }, { ...trade, trade_id: 7, side: 'vendor_sell', source: 'form' }, { ...trade, trade_id: 8, side: 'buy', strategy: 'route' }, { ...trade, trade_id: 9, side: 'buy', strategy: 'dip' }] })
    await open(<InventoryPage />)
    expect(within(button('Log trade').parentElement!).getByRole('link', { name: 'Import' }).getAttribute('href')).toBe('/inventory/import')
    const remove = await screen.findAllByRole('button', { name: 'Delete trade' })
    confirm.mockReturnValue(false)
    for (const b of remove) fireEvent.click(b)
    const asked = confirm.mock.calls.map((c) => (c as unknown as string[])[0].split('?')[0])
    expect(asked).toEqual([
      'Delete this sale to a vendor (on every house it was booked for)',
      'Delete this trade',
      'Delete this trade',
      'Delete this purchase (and the move to the other house that was logged with it)',
      'Delete this trade',
    ])
  })

  it('says how many trades went, because the user cannot see that an edited sale has a second half', async () => {
    const trade = { trade_id: 7, ts: TS, sku_id: 1, house_id: 111, side: 'vendor_sell', qty: 6, unit_price: 25, total: 150, cut: 0, strategy: null, opp_id: null, note: null, batch: null, to_house: null, source: 'form', name: 'Cloth', quality: 1, icon: null, suffix_name: null, bonus_key: '', profit: null }
    const deleted = [[7, 8], [7]]
    serve({ trades: [trade], on: { 'DELETE /trades/7': () => ({ deleted: deleted.shift() }) } })
    await open(<InventoryPage />)
    confirm.mockReturnValue(true)
    const success = vi.spyOn(toast, 'success')
    for (const said of ['Deleted 2 trades', 'Deleted']) {
      fireEvent.click(await screen.findByRole('button', { name: 'Delete trade' }))
      await waitFor(() => expect(success).toHaveBeenLastCalledWith(said))
    }
  })
})

describe('the file', () => {
  it('explains the first steps while nothing was uploaded, and shows no list', async () => {
    serve({ inbox: NOTHING })
    await open()
    expect(await screen.findByRole('heading', { name: 'How to get the addon' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Get the addon' }).getAttribute('href')).toBe('/api/addon/download')
    expect(screen.getByText('ForeverAHTrader.lua').parentElement!.textContent).toBe('World of Warcraft/_forever_/WTF/Account/<account>/SavedVariables/ForeverAHTrader.lua')
    expect(screen.queryByTestId('addon-list')).toBeNull()
    expect(screen.queryByTestId('addon-bar')).toBeNull()
    expect(screen.queryByRole('button', { name: /^Characters/ })).toBeNull()
  })

  it('says that the list is being loaded, and nothing before it is known what is in it', async () => {
    serve({ inbox: () => new Promise(() => {}) })
    await open()
    expect(await screen.findByLabelText('Loading')).toBeTruthy()
    expect(screen.queryByText('How to get the addon')).toBeNull()
    expect(document.activeElement).toBe(document.body) // the focus goes only to what has been done
  })

  it('is the main button until there is something to book', async () => {
    const main = () => screen.getAllByRole('button').filter((b) => b.classList.contains('bg-accent')).map((b) => b.textContent)
    serve({ inbox: NOTHING })
    await open()
    await screen.findByRole('heading', { name: 'How to get the addon' })
    expect(main()).toEqual(['Choose file'])
    cleanup()
    await openList(EXAMPLE)
    expect(main()).toEqual(['Book 5 entries'])
  })

  it('keeps the first steps closed once data has arrived', async () => {
    await openList(EXAMPLE)
    expect(screen.queryByRole('link', { name: 'Get the addon' })).toBeNull()
    click('How to get the addon')
    expect(screen.getByRole('link', { name: 'Get the addon' })).toBeTruthy()
  })

  it('sends the file as it is, says what came of it and loads the list, the lines on Dashboard and Inventory too', async () => {
    const { server, of, qc } = await openList(inboxOf(), {
      on: { 'POST /addon/upload': () => upload({ new: 30_000, left_over: 4_200, damaged: 2, too_old: 3, characters: [{ name: 'Testbert Beispiel', faction: 'Alliance', result: 'ruleset' }] }) },
    })
    const plan = vi.spyOn(qc, 'invalidateQueries')
    server.inbox = inboxOf({ entries: [entry('a')], behind: true })
    const f = file()
    const emptied = vi.spyOn(screen.getByLabelText<HTMLInputElement>('Saved file of the addon'), 'value', 'set')
    pick(f)
    expect(emptied).toHaveBeenCalledWith('') // the game writes the same file again
    const result = await screen.findByTestId('upload-result')
    await waitFor(() => expect(result.textContent).toContain('30,000 new notes from the game.'))
    expect(result.textContent).toContain('4,200 more notes did not fit. Book these, then upload the file again.')
    expect(result.textContent).toContain('2 parts of the file could not be read.')
    expect(result.textContent).toContain('Testbert Beispiel is left out: it does not play on a Normal realm')
    expect(result.textContent).not.toContain(f.name) // there is only this one
    // what arrived has a tick, a warning and a remark their own signs
    expect(signs(result)).toEqual(['lucide-check text-pos text-muted', 'lucide-triangle text-warn', 'lucide-triangle text-warn', 'lucide-triangle text-warn', 'lucide-info text-faint text-muted'])
    expect(screen.getByTestId('upload-error').textContent).toBe('')
    expect(button('Choose file')).toHaveProperty('disabled', false)
    expect(of('POST /addon/upload')[0].body).toBe(f)
    expect(of('GET /addon/inbox')).toHaveLength(2)
    expect(plan.mock.calls.map((c) => c[0]?.queryKey)).toEqual(expect.arrayContaining([['plan'], ['ledger']]))
    // until the rest is here, neither stock nor gold can be compared
    expect(line('Cloth')).toBeTruthy()
    expect(screen.getByText(/The newest notes are still missing, so stock and gold cannot be compared yet/)).toBeTruthy()
    expect(screen.queryByTestId('addon-stock')).toBeNull()
    expect(screen.queryByTestId('addon-gold')).toBeNull()
  })

  it('does not send a file that is too large, and says which one to take', async () => {
    const { of } = await openList(inboxOf(), { on: { 'POST /addon/upload': () => upload() } })
    pick(file('WoWCombatLog.txt', 8_000_001))
    const error = screen.getByTestId('upload-error')
    await waitFor(() => expect(error.textContent).toContain("This file is too large to be the addon's saved file."))
    expect(error.textContent).toContain('WoWCombatLog.txt')
    expect(error.textContent).toContain('Take the file ForeverAHTrader.lua from the folder above.')
    expect(screen.getByTestId('upload-result').textContent).toBe('')
    expect(of('POST /addon/upload')).toHaveLength(0)
    pick(file('ForeverAHTrader.lua', 8_000_000)) // the largest one the server takes
    await waitFor(() => expect(of('POST /addon/upload')).toHaveLength(1))
  })

  it.each([
    ['413 of the proxy, which has no text', () => new Response('', { status: 413 }), 'ForeverAHTrader.lua', "This file is too large to be the addon's saved file.", true],
    ['another addon', () => json(400, { error: 'no data of the addon found in this file' }), 'TradeSkillMaster.lua', 'No data of the addon found in this file.', true],
    ['a newer version', () => json(400, { error: 'this file comes from a newer version of the addon' }), 'ForeverAHTrader.lua', 'This file comes from a newer version of the addon.', false],
    ['another import', () => json(503, { error: 'another import is running; try again in a moment' }), 'Copy of ForeverAHTrader.lua', 'Another import is running; try again in a moment.', false],
    ['the server does not answer', () => new Response('', { status: 502, statusText: 'Bad Gateway' }), 'ForeverAHTrader.lua', 'The file could not be sent. Choose it again.', false],
    ['the game has written the file again', () => Promise.reject(new TypeError('Failed to fetch')), 'ForeverAHTrader.lua', 'The file could not be sent. Choose it again.', false],
  ])('says why a file was refused: %s', async (_, answer, name, text, other) => {
    await openList(inboxOf(), { on: { 'POST /addon/upload': answer } })
    pick(file(name))
    const error = screen.getByTestId('upload-error')
    await waitFor(() => expect(error.textContent).toContain(text))
    expect(error.textContent?.includes('Take the file ForeverAHTrader.lua from the folder above.')).toBe(other)
  })

  it('takes several files one after the other', async () => {
    let running = 0
    let most = 0
    const { of } = await openList(inboxOf(), {
      on: {
        'POST /addon/upload': async () => {
          most = Math.max(most, ++running)
          await new Promise((r) => setTimeout(r, 5))
          running -= 1
          return upload()
        },
      },
    })
    pick(file('a.lua'), file('b.lua'))
    await waitFor(() => expect(within(screen.getByTestId('upload-result')).getAllByText('7 new notes from the game.')).toHaveLength(2))
    expect(screen.getByTestId('upload-result').textContent).toMatch(/^a\.lua.*b\.lua/)
    expect([of('POST /addon/upload').length, most]).toEqual([2, 1])
  })

  it('says of each file what came of it, and once which one to take', async () => {
    let n = 0
    await openList(inboxOf(), { on: { 'POST /addon/upload': () => (n++ ? json(503, { error: 'another import is running; try again in a moment' }) : upload({ characters: [] })) } })
    pick(file('a.lua'), file('b.lua'), file('c.txt', 8_000_001))
    await waitFor(() => expect(button('Choose file')).toHaveProperty('disabled', false))
    expect(screen.getByTestId('upload-result').textContent).toBe('a.lua7 new notes from the game.')
    expect(screen.getByTestId('upload-error').textContent).toBe(
      "b.luaAnother import is running; try again in a moment.c.txtThis file is too large to be the addon's saved file.Take the file ForeverAHTrader.lua from the folder above.",
    )
    expect(signs(screen.getByTestId('upload-error'))).toEqual(['lucide-triangle text-neg', 'lucide-triangle text-neg'])
    pick() // the picker closed without a file: what was said stays
    expect(screen.getByTestId('upload-result').textContent).toContain('a.lua')
  })

  it('says nothing of the steps before while it reads the next file', async () => {
    const { route } = underWay()
    await openList(inboxOf({ entries: [entry('a')] }), { on: { 'POST /addon/book': () => ({ booking: 8, entries: 1 }), 'POST /addon/upload': route } })
    pick(file('ForeverAHTrader.lua', 8_000_001))
    await screen.findByText(/^This file is too large/)
    click('Book 1 entry', bar())
    await waitFor(() => expect(screen.getByTestId('addon-told').textContent).not.toBe(''))
    pick(file())
    await screen.findByRole('button', { name: 'Reading…' })
    for (const id of ['addon-told', 'upload-error']) expect(screen.getByTestId(id).textContent).toBe('')
  })

  it('takes a file that is dropped beside the box, instead of leaving the page', async () => {
    const { of } = await openList(inboxOf(), { on: { 'POST /addon/upload': () => upload() } })
    const over = fireEvent.dragOver(window, { dataTransfer: { types: ['Files'] } })
    expect(over).toBe(false) // the browser does not open it
    expect(screen.getByText('Let go to read the file')).toBeTruthy()
    fireEvent(window, new MouseEvent('dragleave', { relatedTarget: document.body })) // from one part of the page to the next
    expect(screen.getByText('Let go to read the file')).toBeTruthy()
    fireEvent(window, new MouseEvent('dragleave'))
    expect(screen.queryByText('Let go to read the file')).toBeNull()
    // a text that is dragged is none of the page's business
    expect(fireEvent.dragOver(window, { dataTransfer: { types: ['text/plain'] } })).toBe(true)
    expect(fireEvent.drop(window, { dataTransfer: { types: ['text/plain'], files: [] } })).toBe(true)
    expect(screen.queryByText('Let go to read the file')).toBeNull()
    expect(fireEvent.drop(window, { dataTransfer: { types: ['Files'], files: [file()] } })).toBe(false)
    await waitFor(() => expect(of('POST /addon/upload')).toHaveLength(1))
  })

  it('takes no file any more once the page is closed', async () => {
    const listeners = (spy: typeof added | typeof removed) => (spy.mock.calls as unknown[][]).filter(([name]) => /^(drag|drop)/.test(String(name))).map(([name, fn]) => [name, fn])
    const added = vi.spyOn(window, 'addEventListener')
    const removed = vi.spyOn(window, 'removeEventListener')
    await openList(inboxOf())
    expect(listeners(added).map(([name]) => name)).toEqual(['dragover', 'dragleave', 'drop'])
    cleanup()
    expect(listeners(removed)).toEqual(listeners(added))
  })

  it('neither invites nor takes another file while it reads one', async () => {
    const { route, answer } = underWay()
    const { of } = await openList(inboxOf(), { on: { 'POST /addon/upload': route } })
    pick(file())
    expect(await screen.findByRole('button', { name: 'Reading…' })).toHaveProperty('disabled', true)
    fireEvent.dragOver(window, { dataTransfer: { types: ['Files'] } })
    expect(screen.queryByText('Let go to read the file')).toBeNull()
    expect(fireEvent.drop(window, { dataTransfer: { types: ['Files'], files: [file()] } })).toBe(false) // nor does the browser open it
    await waitFor(() => expect(of('POST /addon/upload')).toHaveLength(1))
    answer(upload())
    await waitFor(() => expect(button('Choose file')).toHaveProperty('disabled', false))
    expect(of('POST /addon/upload')).toHaveLength(1)
  })

  it.each<[string, Partial<AddonInbox>]>([
    ['212 notes from 20 to 24 December are missing.', { missing: [{ from: '2026-12-20T12:00:00Z', to: '2026-12-24T12:00:00Z', records: 212 }] as AddonInbox['missing'] }],
    [`Notes from before ${shortTime('2026-11-05T18:00:00Z')} were dropped, because there were too many.`, { complete_from: '2026-11-05T18:00:00Z' }],
    ['Your addon has version 1.9, and 1.10 is there. Get the addon', { version: { yours: '1.9', offered: '1.10' } }],
  ])('warns: %s', async (text, more) => {
    await openList(inboxOf(more))
    expect(screen.getByTestId('addon-gaps').textContent).toBe(text)
  })

  it.each([
    [{ yours: '1.10', offered: '1.9' }], [{ yours: '1.0', offered: null }], [{ yours: null, offered: '1.0' }],
  ])('warns of nothing while no newer version is known (%j)', async (version) => {
    await openList(inboxOf({ version }))
    expect(screen.queryByTestId('addon-gaps')).toBeNull()
  })
})

describe('a list that cannot be loaded', () => {
  it('says why, does not ask again by itself, and still offers to delete the data', async () => {
    const { server, of } = serve({ inbox: () => json(503, { error: 'another import is running; try again in a moment' }) })
    await open()
    const failed = await screen.findByTestId('addon-failed')
    expect(failed.textContent).toContain('Another import is running; try again in a moment.')
    // the first try and two more, as everywhere; the fields that appear here must not start it again
    expect(of('GET /addon/inbox')).toHaveLength(3)
    await act(() => new Promise((r) => setTimeout(r, 50)))
    expect(of('GET /addon/inbox')).toHaveLength(3)
    expect(screen.getByLabelText('Saved file of the addon')).toBeTruthy()

    server.inbox = NOTHING
    click("Delete the addon's data", failed)
    expect(confirm).toHaveBeenCalledWith('Delete all notes of the addon and your characters? Your trades stay. What you left out, or deleted in the ledger, is asked again.')
    await waitFor(() => expect(screen.getByTestId('addon-told').textContent).toContain("The addon's data is deleted. Your trades are still there."))
    expect(of('DELETE /addon/data')).toHaveLength(1)
    expect(await screen.findByRole('heading', { name: 'How to get the addon' })).toBeTruthy()
  })

  it('tries again when the user asks for it', async () => {
    const { server } = serve({ inbox: () => json(500, { error: 'internal server error' }) })
    await open()
    await screen.findByTestId('addon-failed')
    server.inbox = EXAMPLE
    click('Try again')
    expect(await screen.findByTestId('addon-list')).toBeTruthy()
    expect(screen.queryByTestId('addon-failed')).toBeNull()
  })
})

describe('the characters', () => {
  it('shows the time of each last look, what was never read or did not fit, and who does not count', async () => {
    const [c] = EXAMPLE.characters
    const { server, of } = await openList(inboxOf({ characters: [c, { ...c, guid: 'Player-1-0000000B', name: 'Testbert Beispiel', include: false, more: 24 }] }))
    click(`Characters 2 characters, last seen ${shortTime(c.gold_ts!)}`)
    const rows = within(screen.getByTestId('addon-characters')).getAllByRole('row').slice(1).map((row) => within(row).getAllByRole('cell').map((cell) => cell.textContent))
    const [gold, bags, mail] = [c.gold_ts!, c.bags_ts!, c.mail_ts!].map((ts) => shortTime(ts))
    expect(rows).toEqual([
      ['Testalda Beispiel Alliance', '', gold, bags, 'never', mail],
      ['Testbert Beispiel Alliance', 'off', gold, bags, 'never', `${mail}24 letters did not fit into it`],
    ])

    server.inbox = inboxOf({ characters: [c] })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Testbert Beispiel counts' }))
    await waitFor(() => expect(of('PUT /addon/characters/Player-1-0000000B').map((x) => x.body)).toEqual([{ include: true }]))
    await waitFor(() => expect(of('GET /addon/inbox')).toHaveLength(2))
  })

  it('says when any of them was seen last, and nothing when none was', async () => {
    const never = { ...EXAMPLE.characters[0], gold_ts: null, bags_ts: null, bank_ts: null, mail_ts: null }
    await openList(inboxOf({ characters: [never] }))
    expect(button(/^Characters/).textContent.trim()).toBe('Characters Testalda Beispiel')
    cleanup()
    const [first, second, last] = ['2026-12-28T19:00:00Z', '2026-12-28T20:00:00Z', '2026-12-28T21:00:00Z']
    await openList(inboxOf({ characters: [never, { ...never, guid: 'Player-1-0000000B', gold_ts: first, bags_ts: last, mail_ts: second }] }))
    expect(button(/^Characters/).textContent.trim()).toBe(`Characters 2 characters, last seen ${shortTime(last)}`)
  })

  it('says why one could not be switched', async () => {
    const said = 'Another import is running; try again in a moment.'
    await openList(inboxOf(), { on: { 'PUT /addon/characters/Player-1-0000000A': () => json(503, { error: 'another import is running; try again in a moment' }) } })
    click(/^Characters/)
    expect(screen.getByRole('alert').textContent).toBe('') // that of the file
    fireEvent.click(screen.getByRole('checkbox', { name: 'Testalda Beispiel counts' }))
    expect(await screen.findByText(said)).toBeTruthy()
  })

  it('keeps the focus on the tick that is being switched, and takes no second press meanwhile', async () => {
    const { route, answer } = underWay()
    const { of } = await openList(inboxOf(), { on: { 'PUT /addon/characters/Player-1-0000000A': route } })
    click(/^Characters/)
    const box = screen.getByRole('checkbox', { name: 'Testalda Beispiel counts' })
    fireEvent.click(box)
    await waitFor(() => expect(box.getAttribute('aria-disabled')).toBe('true'))
    expect(box).toHaveProperty('disabled', false) // a browser takes the focus from what is disabled
    fireEvent.click(box)
    answer({})
    await waitFor(() => expect(box.getAttribute('aria-disabled')).toBe('false'))
    expect(of('PUT /addon/characters/Player-1-0000000A')).toHaveLength(1)
  })

  it('deletes the data only after a question, and says when it could not', async () => {
    const { of } = await openList(EXAMPLE, { on: { 'DELETE /addon/data': () => json(503, { error: 'another import is running; try again in a moment' }) } })
    click(/^Characters/)
    confirm.mockReturnValueOnce(false)
    click("Delete the addon's data")
    expect(confirm).toHaveBeenCalledOnce()
    expect(of('DELETE /addon/data')).toHaveLength(0)
    click("Delete the addon's data")
    expect(await screen.findByText('Another import is running; try again in a moment.')).toBeTruthy()
    expect(screen.getByTestId('addon-told').textContent).toBe('')
    expect(screen.getByTestId('addon-list')).toBeTruthy()
  })
})

describe('the list', () => {
  it('stands from top to bottom as the user works through it', async () => {
    await openList(EXAMPLE)
    expect(within(screen.getByTestId('addon-import')).getAllByRole('heading').map((h) => h.textContent.trim())).toEqual([
      expect.stringContaining('saved file here'), expect.stringMatching(/^Characters Testalda Beispiel, last seen /), 'How to get the addon',
      '3 questions', 'Purchases', 'Sales', 'Crafts', 'Sold to a vendor', 'Corrections', 'No purchase known',
      'Stock', 'Not in the ledger 1 item', 'With open entries 6 items', 'Gold', 'Not booked 2', expect.stringMatching(/^Last bookings 1 entry, /),
    ])
  })

  it('leaves no room for a text that is not there', async () => {
    await openList(EXAMPLE)
    for (const name of [/^Entries of/, /^(Characters|Not booked|Last bookings|With open entries)/]) for (const b of screen.getAllByRole('button', { name })) fireEvent.click(b)
    const texts = [...screen.getByTestId('addon-import').querySelectorAll('p, :is(h2, h3) span')]
    expect(texts.filter((el) => !el.textContent.trim()).map((el) => el.outerHTML)).toEqual([])
  })

  it('has one line per item, closed: it renders the single entries only when it is opened', async () => {
    const many = Array.from({ length: 100 }, (_, i) => entry(`a${i}`, { qty: 2, total: 100 }))
    await openList(inboxOf({ entries: [...many, entry('b', { sku_id: 2, total: 5 })] }))
    expect(screen.getAllByTestId('addon-line')).toHaveLength(2)
    expect(line('Cloth').textContent).toContain('100 purchases, 200 units')
    expect(line('Cloth').textContent).toContain('1g 00s 00c')
    expect(screen.queryAllByTestId('addon-entry')).toHaveLength(0)
    expect(entries('Cloth')).toHaveLength(50)
    click('Show more (50 left)', line('Cloth'))
    expect(within(line('Cloth')).getAllByTestId('addon-entry')).toHaveLength(100)
    expect(within(line('Cloth')).queryByRole('button', { name: /^Show more/ })).toBeNull()
    click('Entries of Cloth')
    expect(screen.queryAllByTestId('addon-entry')).toHaveLength(0)
  })

  it('one answer for all entries of a line', async () => {
    await openList(inboxOf({ entries: ['a', 'b', 'c'].map((key) => ({ ...SURE, key, hand: undefined })) }))
    click(`Entries of ${EXAMPLE.items[SURE.sku_id!].name}`)
    const all = screen.getByTestId('addon-all')
    const pressed = () => within(screen.getByTestId('addon-purchase')).getAllByRole('button', { pressed: true }).map((b) => b.textContent)
    expect(all.textContent).toContain('All 3 entries')
    expect(pressed()).toEqual(['Book', 'Book', 'Book', 'Book'])
    click('For me', all)
    expect(pressed()).toEqual(['For me', 'For me', 'For me', 'For me'])
    click('Book', screen.getAllByTestId('addon-entry')[1])
    // they no longer have the same answer
    expect(pressed()).toEqual(['For me', 'Book', 'For me'])
  })

  it('ticks everything without a question, and one click books it: a request, a message and the way back', async () => {
    const after = inboxOf({ rev: 'after', bookings: [{ booking: 8, at: '2026-12-28T21:20:00Z', entries: 5 }] })
    const { server, of } = await openList(EXAMPLE, { on: { 'POST /addon/book': () => ({ booking: 8, entries: 5 }) } })
    expect(bar().textContent).toContain('5 of 10 entries ticked')
    expect(bar().textContent).toContain('3 questions')
    // the gold waits for its tick: only the user knows whether a character is missing in it
    expect(button('Book 5 entries', bar())).toHaveProperty('disabled', false)
    fireEvent.click(within(screen.getByTestId('addon-gold')).getByRole('checkbox'))
    server.inbox = after
    click('Book 5 entries and the gold', bar())
    const told = await screen.findByText('Booked: 5 entries and the gold.')
    expect(bodyOf(of('POST /addon/book'))).toEqual({
      rev: EXAMPLE.rev, costs: {}, stock: {}, wallet: true,
      answers: Object.fromEntries([CORRECTION, PLAN, SURE, VENDOR, SALE].map((e) => [e.key, { do: 'book' }])),
    })
    expect(of('POST /addon/book')).toHaveLength(1)
    // the message has the focus: what follows for the keyboard is "Undo"
    expect(document.activeElement).toBe(screen.getByTestId('addon-told'))
    expect(told.closest('[role=status]')).toBeTruthy()
    expect(screen.queryByTestId('addon-bar')).toBeNull()
    expect(screen.getByText(/^No trade is left to book\./)).toBeTruthy()

    server.on['POST /addon/undo'] = () => ({ opened: 5 })
    server.inbox = EXAMPLE
    click(/^Undo/, screen.getByTestId('addon-told'))
    expect(await screen.findByText('Taken back: 5 entries are in the list again.')).toBeTruthy()
    expect(confirm).not.toHaveBeenCalled() // it was booked a moment ago
    expect(of('POST /addon/undo').at(-1)!.body).toEqual({ booking: 8, at: '2026-12-28T21:20:00Z' })
    expect(bar().textContent).toContain('5 of 10 entries ticked')
  })

  it('takes the tick of a line, and three answers for each entry', async () => {
    const { server, of } = await openList(inboxOf({ entries: [entry('a'), entry('b'), entry('c'), entry('d', { sku_id: 2, kind: 'sale' })] }), { on: { 'POST /addon/book': () => ({ booking: 1, entries: 2 }) } })
    const rows = entries('Cloth')
    expect([tick('Cloth').checked, tick('Cloth').indeterminate]).toEqual([true, false])
    click('For me', rows[0])
    click('Later', rows[1])
    expect([tick('Cloth').checked, tick('Cloth').indeterminate]).toEqual([false, true]) // only a part of them
    expect(line('Cloth').textContent).toContain('1 for me')
    expect(line('Cloth').textContent).toContain('1 later')
    expect(button('For me', rows[0]).getAttribute('aria-pressed')).toBe('true')
    expect(button(/^Leave out$/, entries('Leather', 'sale')[0])).toBeTruthy() // only a purchase is "For me"
    server.inbox = inboxOf({ rev: 'after', entries: [entry('b')] })
    click('Book 2 entries, leave out 1', bar())
    await waitFor(() => expect(of('POST /addon/book')).toHaveLength(1))
    expect(bodyOf(of('POST /addon/book')).answers).toEqual({ a: { do: 'leave' }, c: { do: 'book' }, d: { do: 'book' } })
    expect(await screen.findByText('Booked: 2 entries. Left out: 1 entry.')).toBeTruthy()
  })

  it('says what is still in the list after the booking, unless the new list cannot be loaded', async () => {
    const { server } = await openList(EXAMPLE, { on: { 'POST /addon/book': () => ({ booking: 8, entries: 4 }) } })
    server.inbox = { ...EXAMPLE, rev: 'after', gold: null, entries: [VENDOR, HAND] }
    click('Book 5 entries', bar())
    expect(await screen.findByText('Booked: 4 entries. Still in the list: 1 entry, because your ledger does not hold the goods yet.')).toBeTruthy()
    server.inbox = () => json(500, { error: 'boom' })
    click('Book 1 entry', bar())
    expect(await screen.findByText('Booked: 1 entry.')).toBeTruthy()
    expect(screen.getByTestId('addon-failed')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /^Characters/ })).toBeNull() // nor anything else of the old list
    const again = underWay()
    server.inbox = again.route
    click('Try again')
    expect(await screen.findByRole('button', { name: 'Loading…' })).toHaveProperty('disabled', true)
    again.answer(EXAMPLE)
    expect(await screen.findByTestId('addon-list')).toBeTruthy()
  })

  // Not that all is booked: notes can be missing, and a character that does not count is not looked at.
  it('says when nothing is left and the stock is right, and then has no bar', async () => {
    await openList(inboxOf({ stock_equal: 38 }))
    expect(screen.getByTestId('addon-list').textContent).toBe('No trade is left to book. 38 items are the same in the ledger and in the game.')
    expect(screen.getByTestId('addon-list').nextElementSibling).toBeNull() // nothing else, no empty card either
    cleanup()
    await openList(inboxOf())
    expect(screen.getByTestId('addon-list').textContent).toBe('No trade is left to book.')
    cleanup()
    // with a difference the stock has its own card, which says how many are the same
    await openList(inboxOf({ stock: [{ sku_id: 1, ledger: 2, game: 0 }], stock_equal: 38 }))
    expect(screen.getByTestId('addon-list').textContent).toBe('No trade is left to book.')
  })

  it('can book nothing while nothing is ticked, and says so on the button', async () => {
    await openList(inboxOf({ entries: [entry('a')] }))
    fireEvent.click(tick('Cloth'))
    expect(bar().textContent).toContain('0 of 1 entry ticked')
    expect([tick('Cloth').checked, tick('Cloth').indeterminate]).toEqual([false, false])
    expect(button('Book', bar())).toHaveProperty('disabled', true)
    expect(button('Check', bar())).toHaveProperty('disabled', true)
    fireEvent.click(tick('Cloth'))
    expect(button('Book 1 entry', bar())).toHaveProperty('disabled', false)
  })

  const bought = { trade_id: 298, ts: TS, side: 'buy' as const, house_id: 111, sku_id: 1, qty: 10, total: 9_590 }
  it.each<[string, Partial<AddonEntry>, string]>([
    ['of a plain one', {}, ''],
    ['of one without a letter', { letter_units: 0 }, 'No letter seen yet.'],
    ['of one with a letter for a part', { letter_units: 4 }, 'A letter was seen for 4 of 10 units.'],
    ['what the auction house kept', { kind: 'sale', cut: 480 }, 'The auction house kept 4s 80c.'],
    ['what a craft used', { kind: 'craft', total: 0, reagents: [{ sku_id: 1, qty: 1_200 }, { sku_id: 2, qty: 3 }] }, 'From 1,200 Cloth, 3 Leather.'],
    ['how many the ledger holds', { kind: 'merchant', held: 6 }, 'Your ledger holds 6 of them. The rest is loot and is not booked.'],
    ['what a correction of the money changes', { kind: 'correction', qty: 0, total: 10, trade: bought }, 'In your ledger 10 for 95s 90c, now 96s 00c.'],
    ['what a correction of the units changes', { kind: 'correction', qty: -3, total: -2_590, trade: bought }, 'In your ledger 10 for 95s 90c, now 7 for 70s 00c.'],
    ['that a trade goes', { kind: 'correction', qty: -10, total: -9_590, trade: bought }, 'In your ledger 10 for 95s 90c: this trade goes.'],
    ['of a doubtful sale to a vendor', { kind: 'merchant', short: true }, 'The gold does not settle this. Was it really sold, and not bought back?'],
    // "Book" takes units out of a booked sale here, so the question is the other way round
    ['of goods that may have been bought back', { kind: 'correction', short: true }, 'The gold does not settle this. Were these units really bought back?'],
  ])('says what is to be known %s, and no more', async (_, more, text) => {
    await openList(inboxOf({ entries: [entry('a', more)] }))
    expect(entries('Cloth', more.kind)[0].lastElementChild!.textContent).toBe(text)
  })

  it('names the house of an entry, and its character when there are several', async () => {
    const [house, item] = EXAMPLE.questions
    const [c] = EXAMPLE.characters
    const list = inboxOf({
      entries: [entry('a'), entry('b', { kind: 'merchant', house_id: null }), entry('c', { kind: 'sale', sku_id: null, name: 'Tunic of the Owl', house_id: null, questions: [item.id, house.id] })],
      // An item can have the number of a house, and a house may get one that nobody knows yet.
      questions: [{ ...item, choices: [111, 101] }, { ...house, choices: [111, 117, 112] }],
      items: { ...EXAMPLE.items, 111: EXAMPLE.items[102] },
    })
    const place = (e: HTMLElement) => e.querySelector('.tabular')!.textContent
    const at = shortTime(entry('a').ts)
    await openList(list)
    const [merchant] = entries('Cloth', 'merchant')
    const [asked] = entries('Tunic of the Owl', 'sale')
    expect(ask('Which auction house was it?').textContent).toMatch(/^Which auction house was it\?SwordSold .*AllianceBlackwater112$/)
    expect(place(entries('Cloth')[0])).toBe(`${at} · Alliance`)
    click('Tunic of Healing', ask(/^Which item is/))
    expect(place(asked)).toBe(at)
    click('Blackwater', ask('Which auction house was it?'))
    expect(place(asked)).toBe(`${at} · Blackwater`)
    expect(place(merchant)).toBe(at) // the server chooses it from the stock
    cleanup()
    await openList({ ...list, characters: [{ ...c, guid: 'Player-1-0000000B', name: 'Testbert Beispiel' }, c] })
    expect(place(entries('Cloth')[0])).toBe(`${at} · Alliance · Testalda Beispiel`)
  })

  it('leads from an entry to its question, and takes "Later" back on the way', async () => {
    const [house] = EXAMPLE.questions
    await openList(inboxOf({ entries: [entry('a', { questions: [house.id], house_id: null })], questions: [house] }))
    const [e] = entries('Cloth')
    click('Later', e)
    expect(button('Later', e).getAttribute('aria-pressed')).toBe('true')
    expect(line('Cloth').textContent).toContain('later')
    click('Book', e) // it cannot be booked before the answer
    await waitFor(() => expect(document.activeElement).toBe(ask('Which auction house was it?')))
    expect(within(e).queryByRole('button', { pressed: true })).toBeNull()
    act(() => (document.activeElement as HTMLElement).blur())
    click('Answer its question', e)
    await waitFor(() => expect(document.activeElement).toBe(ask('Which auction house was it?')))
    click('Alliance', ask('Which auction house was it?'))
    expect(within(e).queryByRole('button', { name: 'Answer its question' })).toBeNull()
    expect(button('Book', e).getAttribute('aria-pressed')).toBe('true')
  })

  it('does not take "Book" for the user\'s word before the question is answered', async () => {
    const [house] = EXAMPLE.questions
    const [, , , bought] = EXAMPLE.entries
    await openList(inboxOf({ entries: [bought, entry('a', { kind: 'sale', house_id: null, questions: [house.id], after: [bought.key] })], questions: [house] }))
    const [e] = entries('Cloth', 'sale')
    click('Book', e)
    click('Alliance', ask('Which auction house was it?'))
    expect(tick('Cloth', 'sale').checked).toBe(false) // what it waits for was not to be seen before
    expect(line('Cloth', 'sale').textContent).toContain('waiting')
    click('Book', e)
    expect(tick('Cloth', 'sale').checked).toBe(true)
  })

  it('opens a line with a click on it, but not with a click on its tick', async () => {
    await openList(inboxOf({ entries: [entry('a'), entry('b', { sku_id: 2 })] }))
    const closed = () => ['Cloth', 'Leather'].map((name) => {
      const none = within(line(name)).queryByTestId('addon-entry') == null
      expect(button(`Entries of ${name}`).getAttribute('aria-expanded')).toBe(String(!none))
      return none
    })
    fireEvent.click(tick('Cloth'))
    expect(closed()).toEqual([true, true])
    fireEvent.click(screen.getByText('Cloth'))
    fireEvent.click(screen.getByText('Leather'))
    expect(closed()).toEqual([false, false])
    fireEvent.click(within(line('Cloth')).getByText('Cloth'))
    expect(closed()).toEqual([true, false])
    expect(within(line('Leather')).getByRole('link', { name: 'Item page' }).getAttribute('href')).toBe('/item/2')
  })

  it('reads word for word, with and without a sum, a known item and several entries', async () => {
    const [, item] = EXAMPLE.questions
    await openList(
      inboxOf({
        entries: [
          entry('a'), entry('b', { sku_id: 2, qty: 1, total: 410 }), entry('c', { kind: 'craft', sku_id: 3, total: 0, qty: 6, crafts: 2 }), entry('g', { kind: 'craft', sku_id: 5, total: 0, qty: 1 }), entry('d', { kind: 'lost', sku_id: 77, total: 30 }),
          entry('e', { kind: 'sale', sku_id: null, name: 'Tunic of the Owl', questions: [item.id] }), entry('f', { kind: 'sale', sku_id: null, name: 'Tunic of the Owl', questions: [item.id] }),
        ],
        questions: [item],
      }),
    )
    const texts = (kind: string) => [screen.getByTestId(`addon-${kind}`).firstElementChild!, ...within(screen.getByTestId(`addon-${kind}`)).getAllByTestId('addon-line')].map((el) => el.textContent)
    expect(texts('purchase')).toEqual(['Purchases2 entries1g 00s 00c', 'Cloth1 purchase, 10 units1095s 90c', 'Leather1 purchase, 1 unit14s 10c'])
    expect(texts('craft')).toEqual(['Crafts2 entries', 'Bag2 crafts, 6 units6', 'Bolt1 craft, 1 unit1'])
    expect(texts('lost')).toEqual(['Lost deposits1 entry', 'item 771 lost deposit, 10 units1030c'])
    expect(tick('item 77', 'lost').getAttribute('aria-label')).toBe('Book item 77, 1 lost deposit')
    expect(texts('sale')).toEqual(['Sales2 entries', '“Tunic of the Owl”2 sales, 20 unitsquestion201g 91s 80c'])
    fireEvent.click(screen.getByText('“Tunic of the Owl”'))
    expect(screen.queryByRole('link', { name: 'Item page' })).toBeNull() // nobody knows which one
    const at = shortTime(entry('a').ts)
    expect(entries('Leather')[0].textContent).toBe(`${at} · AllianceBookFor meLater11 unit 4s 10c`)
    expect(entries('Bag', 'craft')[0].textContent).toBe(`${at} · AllianceBookLeave outLater66 units `)
  })

  it('has a number at each mark of a line with several entries, but not of one, and the words of its kind', async () => {
    const [house] = EXAMPLE.questions
    const pair = (kind: AddonEntry['kind'], sku_id: number, more: Partial<AddonEntry> = {}) => [1, 2].map((n) => entry(`${kind}${sku_id}${n}`, { kind, sku_id, ...more }))
    await openList(
      inboxOf({
        entries: [...pair('purchase', 1), ...pair('sale', 2), ...pair('merchant', 3, { short: true, house_id: null }), entry('q', { questions: [house.id], house_id: null, sku_id: 4 }), entry('r', { sku_id: 4 }), entry('s', { sku_id: 5 })],
        questions: [house],
      }),
    )
    click('For me', entries('Cloth')[0])
    click('Leave out', entries('Leather', 'sale')[0])
    click('Later', within(line('Leather', 'sale')).getAllByTestId('addon-entry')[1])
    const marks = (name: string, kind?: string) => [...line(name, kind).querySelectorAll('.empty\\:hidden')][0].textContent
    expect([marks('Cloth'), marks('Leather', 'sale'), marks('Bag', 'merchant')]).toEqual(['1 for me', '1 left out1 later', '2 not covered by the gold'])
    fireEvent.click(tick('Bolt'))
    expect(marks('Bolt')).toBe('later')
    // the entry without a question can be ticked beside the one that has it
    expect([marks('Scale'), tick('Scale').disabled, tick('Scale').indeterminate]).toEqual(['question', false, true])
  })

  it('does not tick a sale to a vendor that the gold of the visit does not cover, and says why', async () => {
    await openList(EXAMPLE)
    expect(tick('Scale', 'merchant').checked).toBe(true)
    expect(tick('Potion', 'merchant').checked).toBe(false)
    expect(line('Potion', 'merchant').textContent).toContain('not covered by the gold')
    const [e] = entries('Potion', 'merchant')
    expect(e.dataset.key).toBe(SHORT.key)
    expect(e.textContent).toContain('The gold does not settle this. Was it really sold, and not bought back?')
    fireEvent.click(tick('Potion', 'merchant'))
    expect(bar().textContent).toContain('6 of 10 entries ticked')
  })

  it('leaves alone what waits for an open purchase, and says for which', async () => {
    await openList(EXAMPLE)
    expect(tick('Bag', 'craft').checked).toBe(false)
    expect(line('Bag', 'craft').textContent).toContain('waiting')
    const [e] = entries('Bag', 'craft')
    expect(e.dataset.key).toBe(CRAFT.key)
    expect(e.textContent).toContain(`It waits for an open purchase: Cloth, ${shortTime(HAND.ts)}.`)
    // once the purchase is answered, the craft goes along
    click("The same: take the game's numbers", ask('Is this the purchase you logged yourself?'))
    expect(tick('Bag', 'craft').checked).toBe(true)
    expect(line('Bag', 'craft').textContent).not.toContain('It waits for')
  })

  it('names the craft under "Not booked" that an entry waits for', async () => {
    const craft = { ...EXAMPLE.not_booked[0], key: 'c:1', reason: 'item' as const, kind: 'craft' as const, ts: TS, sku_id: 3, name: null }
    await openList(inboxOf({ entries: [entry('a', { kind: 'sale', sku_id: 3, after: ['c:1'] })], not_booked: [craft], not_booked_total: 1 }))
    expect(tick('Bag', 'sale').checked).toBe(false)
    expect(entries('Bag', 'sale')[0].textContent).toContain(`It waits for a craft under “Not booked”: Bag, ${shortTime(TS)}.`)
  })

  it('shows what a correction changes', async () => {
    await openList(EXAMPLE)
    expect(entries('Cloth', 'correction')[0].textContent).toContain('In your ledger 10 for 95s 90c, now 96s 00c.')
  })

  it('links the purchases of a plan only when the user wants it: all, none or one', async () => {
    const plan = { opp_id: 7, strategy: 'dip' as const }
    const { of } = await openList(inboxOf({ entries: [entry('a', { plan }), entry('b', { plan: { ...plan, opp_id: 8 } }), entry('c')] }), { on: { 'POST /addon/book': () => ({ booking: 1, entries: 3 }) } })
    const head = screen.getByTestId('addon-purchase')
    expect(head.textContent).toContain('2 purchases fit a plan that was active then:')
    click('link all', head)
    expect(head.textContent).toContain('(2 linked)')
    click('none', head)
    expect(head.textContent).not.toContain('linked')
    fireEvent.click(within(entries('Cloth')[1]).getByRole('checkbox', { name: /^Belongs to the plan you had then/ }))
    click('Book 3 entries', bar())
    await waitFor(() => expect(of('POST /addon/book')).toHaveLength(1))
    expect(bodyOf(of('POST /addon/book')).answers).toEqual({ a: { do: 'book' }, b: { do: 'book', opp_id: 8 }, c: { do: 'book' } })
    cleanup()
    await openList(inboxOf({ entries: [entry('a', { kind: 'craft', total: 0, plan: { ...plan, strategy: 'craft' } })] }))
    expect(screen.getByTestId('addon-craft').textContent).toContain('1 craft fits a plan that was active then:')
  })

  it('shows a trade logged by hand that takes the place of an entry, and lets the user say no', async () => {
    await openList(EXAMPLE)
    expect(line('Scale').textContent).toContain('logged by hand')
    const [e] = entries('Scale')
    expect(e.textContent).toContain('You logged6 units for 31s 00c')
    expect(button("The same: take the game's numbers", e).getAttribute('aria-pressed')).toBe('true')
    click('Another trade', e)
    expect(button('Another trade', e).getAttribute('aria-pressed')).toBe('true')
  })
})

describe('the questions', () => {
  it('stand above everything, are counted, and stay where they are once answered', async () => {
    const { of } = await openList(EXAMPLE, { on: { 'POST /addon/book': () => ({ booking: 8, entries: 8 }) } })
    const card = screen.getByTestId('addon-questions')
    const heading = within(card).getByRole('heading', { name: '3 questions' })
    expect(heading.getAttribute('aria-live')).toBe('polite') // a screen reader says it with every answer
    expect(within(ask('Which auction house was it?')).getByRole('link', { name: 'Sword' })).toBeTruthy()
    expect(within(card).getAllByRole('group').map((el) => el.getAttribute('aria-label'))).toEqual(['Is it the same trade?', 'Auction house', 'Item'])
    expect(ask('Which item is “Tunic of the Owl”?').textContent).toMatch(/^Which item is “Tunic of the Owl”\?Sold /)
    // the way out when the right one is not among them; it always was one of the houses
    expect(['Which item is “Tunic of the Owl”?', 'Which auction house was it?'].map((name) => ask(name).textContent.includes('If none fits, leave it out in the list below.'))).toEqual([true, false])
    click('Blackwater', ask('Which auction house was it?'))
    expect(button('Blackwater', card).getAttribute('aria-pressed')).toBe('true')
    expect(button('Alliance', card).getAttribute('aria-pressed')).toBe('false')
    // not by the colour alone
    expect(['Blackwater', 'Alliance'].map((name) => button(name, card).querySelector('.lucide-circle-check') != null)).toEqual([true, false])
    expect(card.textContent).toMatch(/^2 questionsEntries with an open question are not booked\./)
    click('Tunic of Healing', ask('Which item is “Tunic of the Owl”?'))
    click('The same: keep my numbers', ask('Is this the purchase you logged yourself?'))
    expect(card.textContent).toMatch(/^Every question is answeredIs this/)
    expect(within(card).getAllByTestId('addon-ask')).toHaveLength(3)
    expect(bar().textContent).not.toContain('question')
    // the goods are known now
    expect(line('Tunic of Healing', 'sale')).toBeTruthy()
    click(/^Book 9 entries/, bar())
    await waitFor(() => expect(of('POST /addon/book')).toHaveLength(1))
    expect(bodyOf(of('POST /addon/book')).answers).toMatchObject({
      [SWORD.key]: { do: 'book', house_id: 117 }, [TUNIC.key]: { do: 'book', sku_id: 102 }, [HAND.key]: { do: 'book', hand: 'mine', row: 311 },
    })
  })

  it('lead there from the bar and from the line', async () => {
    await openList(EXAMPLE)
    const first = ask('Is this the purchase you logged yourself?')
    click('3 questions', bar())
    await waitFor(() => expect(document.activeElement).toBe(first))
    expect(vi.mocked(first.scrollIntoView)).toHaveBeenLastCalledWith({ block: 'start', behavior: 'smooth' })
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('reduced-motion'), addEventListener: () => {}, removeEventListener: () => {} }))
    click('3 questions', bar())
    await waitFor(() => expect(vi.mocked(first.scrollIntoView)).toHaveBeenLastCalledWith({ block: 'start', behavior: 'auto' }))
    click('question: Sword', line('Sword'))
    await waitFor(() => expect(document.activeElement).toBe(ask('Which auction house was it?')))
    expect(within(line('Sword')).queryByTestId('addon-entry')).toBeNull() // the click opens nothing
    expect(tick('Sword').disabled).toBe(true)
  })

  it('ask for the same cause once, for all its entries', async () => {
    const [house] = EXAMPLE.questions
    const ids = [house.id]
    await openList(inboxOf({ entries: [entry('a', { questions: ids, house_id: null }), entry('b', { questions: ids, house_id: null, qty: 5, total: 410 })], questions: [house] }))
    expect(screen.getAllByTestId('addon-ask')).toHaveLength(1)
    expect(ask('Which auction house was it?').textContent).toContain('2 purchases since')
    expect(ask('Which auction house was it?').textContent).toContain('15 units for 1g 00s 00c')
    expect(button('question: Cloth', line('Cloth'))).toBeTruthy() // the line counts it once as well
    click('Alliance', ask('Which auction house was it?'))
    expect(bar().textContent).toContain('2 of 2 entries ticked')
  })

  it('are counted on a line that has several, and the count leads to the first one', async () => {
    const [house] = EXAMPLE.questions
    const other = { ...house, id: 'house:other' }
    await openList(inboxOf({ entries: [house, other].map((q) => entry(q.id, { questions: [q.id], house_id: null })), questions: [house, other] }))
    click('2 questions: Cloth', line('Cloth'))
    await waitFor(() => expect(document.activeElement?.id).toBe(`ask-${house.id}`))
  })

  it('let the user pick which of several trades is meant', async () => {
    const trades = [1, 2].map((n) => ({ trade_id: n, ts: TS, house_id: 111, sku_id: 1, qty: 10 * n, total: 9_600 * n }))
    const { of } = await openList(inboxOf({ entries: [entry('a', { hand: { trades, answer: null } })] }), { on: { 'POST /addon/book': () => ({ booking: 1, entries: 1 }) } })
    const card = ask('Is this the purchase you logged yourself?')
    fireEvent.click(within(within(card).getByRole('radiogroup', { name: 'Which of your trades' })).getAllByRole('radio')[1])
    expect(bar().textContent).toContain('1 question')
    click("The same: take the game's numbers", card)
    click('Book 1 entry', bar())
    await waitFor(() => expect(of('POST /addon/book')).toHaveLength(1))
    expect(bodyOf(of('POST /addon/book')).answers).toEqual({ a: { do: 'book', hand: 'take', row: 2 } })
  })

  it('are settled by one click each when the same two trades are named twice', async () => {
    const trades = [1, 2].map((n) => ({ trade_id: n, ts: TS, house_id: 111, sku_id: 1, qty: 10 * n, total: 9_600 * n }))
    const hand = { trades, answer: null }
    await openList(inboxOf({ entries: [entry('a', { hand }), entry('b', { hand })] }))
    const [first, second] = screen.getAllByTestId('addon-ask')
    click("The same: take the game's numbers", first)
    // The pick shows it before the click: the first trade is gone.
    expect(within(second).getAllByRole<HTMLInputElement>('radio').map((r) => r.checked)).toEqual([false, true])
    click("The same: take the game's numbers", second)
    expect(screen.getByRole('heading', { name: 'Every question is answered' })).toBeTruthy()
    expect(button('Book 2 entries', bar())).toBeTruthy()
  })

  it('offer a craft logged by hand two answers', async () => {
    const trades = [{ trade_id: 1, ts: TS, house_id: 111, sku_id: 3, qty: 5, total: 0 }]
    await openList(inboxOf({ entries: [entry('a', { kind: 'craft', sku_id: 3, qty: 2, total: 0, crafts: 2, hand: { trades, answer: null } })] }))
    const card = ask('Is this the craft you logged yourself?')
    expect(card.textContent).toBe(`Is this the craft you logged yourself?BagCrafted ${shortTime(entry('a').ts)}, 2 unitsYou logged5 units, ${shortTime(TS)}, AllianceThe same craftAnother craft`)
    expect(within(card).queryByRole('radio')).toBeNull() // there is only this one
    expect(within(card).queryByRole('radiogroup')).toBeNull()
  })

  it.each<[AddonEntry['kind'], string, string]>([
    ['purchase', 'Is this the purchase you logged yourself?', 'Bought'],
    ['sale', 'Is this the sale you logged yourself?', 'Sold'],
    ['merchant', 'Is this what you logged yourself?', 'Sold to a vendor'],
    ['lost', 'Is this what you logged yourself?', 'Came back unsold'],
  ])('ask in the words of a %s, by the name in the letter while the item is not known', async (kind, title, did) => {
    const [, item] = EXAMPLE.questions
    const trades = [{ trade_id: 1, ts: TS, house_id: 112, sku_id: 101, qty: 4, total: 9_600 }]
    await openList(inboxOf({ entries: [entry('a', { kind, sku_id: null, name: 'Tunic of the Owl', questions: [item.id], hand: { trades, answer: null } })], questions: [item] }))
    expect(ask(title).textContent).toBe(
      `${title}Tunic of the Owl${did} ${shortTime(entry('a').ts)}, 10 units for 95s 90cYou logged4 units for 96s 00c, ${shortTime(TS)}, 112The same: take the game's numbersThe same: keep my numbersAnother trade`,
    )
  })

  it('do not ask which trade is meant when all of them together are the entry', async () => {
    const trades = [1, 2].map((n) => ({ trade_id: n, ts: TS, house_id: 111, sku_id: 1, qty: 5, total: 4_800 }))
    await openList(inboxOf({ entries: [entry('a', { hand: { trades, answer: 'take' } })] }))
    expect(screen.queryByTestId('addon-questions')).toBeNull()
    const [e] = entries('Cloth')
    expect(within(e).queryByRole('radio')).toBeNull()
    expect(button("The same: take the game's numbers", e).getAttribute('aria-pressed')).toBe('true')
  })

  it('search the item when nobody knows its name, and then its variant', async () => {
    const q = { ...EXAMPLE.questions[1], id: 'sku:x', name: 'Tunika', choices: [] }
    const hit = { item_id: 9, name: 'Tunic', quality: 2, icon: null, icon_status: 'ok', is_commodity: false, sku_id: 301, n_skus: 2 }
    const { of } = await openList(inboxOf({ entries: [entry('a', { kind: 'sale', sku_id: null, name: 'Tunika', questions: ['sku:x'] })], questions: [q] }), {
      on: {
        'GET /items/search?q=Tunic&limit=12': () => ({ items: [hit] }),
        'GET /sku/301?': () => ({ variants: [{ sku_id: 301, suffix_name: 'of the Owl', bonus_key: '1' }, { sku_id: 302, suffix_name: 'of the Bear', bonus_key: '2' }, { sku_id: 303, suffix_name: null, bonus_key: '3' }] }),
        'POST /addon/book': () => ({ booking: 1, entries: 1 }),
      },
    })
    const card = ask('Which item is “Tunika”?')
    fireEvent.change(within(card).getByPlaceholderText('Find the item…'), { target: { value: 'Tunic' } })
    fireEvent.click(await within(card).findByRole('option'))
    expect(card.textContent).toContain('Loading…Another item')
    await within(card).findByRole('button', { name: 'Tunic of the Bear' })
    expect(within(card).getAllByRole('button').map((b) => b.textContent)).toEqual(['Tunic of the Owl', 'Tunic of the Bear', 'Tunic 3', 'Another item'])
    click('Another item', card)
    fireEvent.change(within(card).getByPlaceholderText('Find the item…'), { target: { value: 'Tunic' } })
    fireEvent.click(await within(card).findByRole('option'))
    click('Tunic of the Bear', card)
    // the field that had the focus is gone: it stays at the question
    expect(card.contains(document.activeElement)).toBe(true)
    expect(button('Change', card)).toBeTruthy()
    expect(line('Tunic of the Bear', 'sale')).toBeTruthy()
    click('Book 1 entry', bar())
    await waitFor(() => expect(of('POST /addon/book')).toHaveLength(1))
    expect(bodyOf(of('POST /addon/book')).answers).toEqual({ a: { do: 'book', sku_id: 302 } })
  })

  it('take an item without variants at once', async () => {
    const q = { ...EXAMPLE.questions[1], id: 'sku:x', name: 'Stoff', choices: [] }
    const hit = { item_id: 9, name: 'Silk', quality: 1, icon: null, icon_status: 'ok', is_commodity: true, sku_id: 301, n_skus: 1 }
    await openList(inboxOf({ entries: [entry('a', { kind: 'sale', sku_id: null, name: 'Stoff', questions: ['sku:x'] })], questions: [q] }), { on: { 'GET /items/search?q=Silk&limit=12': () => ({ items: [hit] }) } })
    const card = ask('Which item is “Stoff”?')
    fireEvent.change(within(card).getByPlaceholderText('Find the item…'), { target: { value: 'Silk' } })
    fireEvent.click(await within(card).findByRole('option'))
    expect(card.textContent).toContain('SilkChange')
    expect(tick('Silk', 'sale').checked).toBe(true)
    click('Change', card)
    expect(within(card).getByPlaceholderText('Find the item…')).toBeTruthy()
    expect(tick('Stoff', 'sale').checked).toBe(false)
  })
})

describe('an answer that is sent is always seen', () => {
  it('also when the question has no choices any more', async () => {
    const [, item] = EXAMPLE.questions
    const inbox = (choices: number[]) => inboxOf({ entries: [entry('a', { kind: 'sale', sku_id: null, name: 'Tunic of the Owl', questions: [item.id] })], questions: [{ ...item, choices }] })
    const { server, of } = await openList(inbox(item.choices), { on: { 'POST /addon/book': () => json(409, { error: 'the list has changed; load it again' }) } })
    const name = 'Which item is “Tunic of the Owl”?'
    click('Tunic of Healing', ask(name))
    server.inbox = { ...inbox([]), rev: 'new' }
    click('Book 1 entry', bar())
    await within(bar()).findByRole('alert')
    expect(ask(name).textContent).toContain('Tunic of HealingChange')
    click('Book 1 entry', bar())
    await waitFor(() => expect(of('POST /addon/book')).toHaveLength(2))
    expect(bodyOf(of('POST /addon/book')).answers).toEqual({ a: { do: 'book', sku_id: 102 } })
    // nor when the list does not name the item any more
    server.inbox = { ...inbox([]), rev: 'newer', items: {} }
    click('Book 1 entry', bar())
    await waitFor(() => expect(ask(name).textContent).toContain('item 102Change'))
  })
})

describe('no purchase known', () => {
  it('has one line per item with the cost of one, and an empty field is left out', async () => {
    const unknown = [{ house_id: 111, sku_id: 2, qty: 12 }, { house_id: 111, sku_id: 3, qty: 2 }]
    const { of } = await openList(inboxOf({ entries: [entry('a')], unknown }), { on: { 'POST /addon/book': () => ({ booking: 1, entries: 1 }) } })
    const part = screen.getByTestId('addon-unknown')
    expect(within(part).getAllByRole('listitem').map((l) => l.textContent)).toEqual(['Leather12 units · Alliance', 'Bag2 units · Alliance'])
    expect(part.textContent).toContain('Type what one has cost you, e.g. 20s or 1g 50s.') // a number alone is gold
    const field = within(part).getByRole('textbox', { name: 'Cost of one Leather' })
    fireEvent.change(field, { target: { value: '12x' } })
    expect(field.getAttribute('aria-invalid')).toBe('true')
    expect(document.getElementById(field.getAttribute('aria-describedby')!)!.textContent).toBe('Enter an amount, e.g. 20s or 1g 50s')
    expect(within(bar()).getByRole('alert').textContent).toBe('“12x”: Enter an amount, e.g. 20s or 1g 50s.')
    expect(button('Book 1 entry', bar())).toHaveProperty('disabled', true)
    fireEvent.change(field, { target: { value: '20s' } })
    expect([field.getAttribute('aria-invalid'), field.getAttribute('aria-describedby')]).toEqual(['false', null])
    click('Book 1 entry', bar())
    await waitFor(() => expect(of('POST /addon/book')).toHaveLength(1))
    expect(bodyOf(of('POST /addon/book')).costs).toEqual({ '111:2': 2_000 })
  })

  it('lists what a check found, with the same fields, unless the ledger refused it', async () => {
    const found = { refused: null as object | null, rows: [], changed: [], deleted: [], unknown: [{ house_id: 112, sku_id: 77, qty: 1 }, { house_id: 111, sku_id: 78, qty: 4 }], items: { 77: { ...EXAMPLE.items[1], name: 'Thread' } } }
    await openList(inboxOf({ entries: [entry('a')], unknown: EXAMPLE.unknown }), { on: { 'POST /addon/book?dry_run=true': () => found } })
    const units = () => within(screen.getByTestId('addon-unknown')).getAllByRole('listitem').map((l) => l.textContent)
    expect(units()).toEqual(['Leather12 units · Alliance'])
    click('Check', bar())
    await screen.findByTestId('addon-preview')
    expect(units()).toEqual(['Thread1 unit · 112', 'item 784 units · Alliance'])
    expect(screen.getByRole('textbox', { name: 'Cost of one item 78' })).toBeTruthy()
    found.refused = example.refusal
    click('Check', bar())
    await within(bar()).findByRole('alert')
    expect(units()).toEqual(['Leather12 units · Alliance'])
  })

  it('keeps the line of a cost that was typed when nothing is missing any more: it is sent all the same', async () => {
    const { of } = await openList(inboxOf({ entries: [entry('a')], unknown: [{ house_id: 111, sku_id: 2, qty: 12 }] }), {
      on: { 'POST /addon/book?dry_run=true': () => ({ refused: null, rows: [], changed: [], deleted: [], unknown: [], items: {} }) },
    })
    const part = () => screen.getByTestId('addon-unknown')
    fireEvent.change(within(part()).getByRole('textbox'), { target: { value: '20s' } })
    click('Check', bar())
    await screen.findByTestId('addon-preview')
    expect(bodyOf(of('POST /addon/book?dry_run=true')).costs).toEqual({ '111:2': 2_000 })
    expect(part().textContent).toContain('Leathernone missing now · Alliance')
    fireEvent.change(within(part()).getByRole('textbox'), { target: { value: '' } })
    expect(screen.queryByTestId('addon-unknown')).toBeNull()
  })
})

describe('stock and gold', () => {
  const STOCK: AddonStockRow[] = [{ sku_id: 1, ledger: 40, game: 27 }, { sku_id: 3, ledger: 2, game: 10 }, { sku_id: 4, ledger: 6, game: 0, open: true }]

  it('ticks no difference by itself, and says what else could be the reason', async () => {
    const { of } = await openList(inboxOf({ stock: STOCK, stock_equal: 38, bookings: EXAMPLE.bookings }), { on: { 'POST /addon/book': () => ({ booking: null, entries: 0 }) } })
    expect(screen.getByTestId('addon-stock').textContent).toContain('38 items are the same in the ledger and in the game')
    const many = screen.getByTestId('stock-too-many')
    expect(many.textContent).toContain('Sent to another of your characters? Open the mailbox there first.')
    expect(many.textContent).toContain('Put into the bank right before you closed it? Open it once more.')
    const numbers = (inside: HTMLElement) => within(within(inside).getAllByRole('row')[1]).getAllByRole('cell').slice(1, 4).map((el) => el.textContent)
    expect(many.textContent).toContain('Played on another computer? Upload its file first.')
    expect(numbers(many)).toEqual(['40', '27', '13'])
    expect(button('Book', bar())).toHaveProperty('disabled', true)
    expect(bar().textContent).toBe('Nothing is tickedCheckBook')

    click('Lost', many)
    expect(button('Book 1 stock correction', bar())).toHaveProperty('disabled', false)
    expect(bar().textContent).toBe('CheckBook 1 stock correction')
    click('Lost', many) // a second click takes it back
    expect(button('Book', bar())).toHaveProperty('disabled', true)
    click('Lost', many)
    click('Used by me', many)
    expect(button('Lost', many).getAttribute('aria-pressed')).toBe('false')
    click(/^Not in the ledger/)
    const extra = screen.getByTestId('stock-unknown')
    expect(extra.textContent).toContain('Taken out right before you closed the mailbox or the bank? Open it once more.')
    expect(extra.textContent).toContain('Played on another computer? Upload its file first.')
    expect(within(extra).getAllByPlaceholderText('e.g. 1g 50s')).toHaveLength(1)
    expect(numbers(extra)).toEqual(['2', '10', '8'])
    const add = within(extra).getByRole<HTMLInputElement>('checkbox', { name: 'Add Bag' })
    fireEvent.click(add)
    expect([add.checked, button(/^Not in the ledger/).textContent.trim()]).toEqual([true, 'Not in the ledger 1 item, 1 to add'])
    fireEvent.click(add)
    expect([add.checked, button(/^Not in the ledger/).textContent.trim()]).toEqual([false, 'Not in the ledger 1 item'])
    fireEvent.change(within(extra).getByRole('textbox', { name: 'Cost of one Bag' }), { target: { value: '1s 50c' } })
    expect(add.checked).toBe(true) // whoever types a cost wants them added
    click('Book 2 stock corrections', bar())
    expect(await screen.findByText('Booked: 2 stock corrections.', { exact: false })).toBeTruthy()
    expect(bodyOf(of('POST /addon/book'))).toMatchObject({ answers: {}, stock: { 1: { do: 'used' }, 3: { do: 'add', cost: 150 } } })
    expect(screen.getByTestId('addon-told').textContent).toBe('Booked: 2 stock corrections. Delete them in the ledger on Inventory if they are wrong.')
    // the answers are used up: a difference in the next list is another one
    expect(button('Used by me', many).getAttribute('aria-pressed')).toBe('false')
    expect(button('Book', bar())).toHaveProperty('disabled', true)
  })

  it('adds everything that the ledger does not know with one click, and keeps the costs that were typed', async () => {
    const stock = [1, 2, 3].map((sku_id) => ({ sku_id, ledger: 0, game: 10 * sku_id }))
    await openList(inboxOf({ stock }))
    const extra = screen.getByTestId('stock-unknown')
    const ticks = () => within(extra).getAllByRole<HTMLInputElement>('checkbox').map((el) => el.checked)
    const cost = () => within(extra).getAllByRole<HTMLInputElement>('textbox').map((el) => el.value)
    fireEvent.change(within(extra).getAllByRole('textbox')[1], { target: { value: '2s' } })
    expect(ticks()).toEqual([false, true, false])
    click('Add all 3', extra)
    expect([ticks(), cost()]).toEqual([[true, true, true], ['', '2s', '']])
    expect(button('Book 3 stock corrections', bar())).toHaveProperty('disabled', false)
    click('Add none', extra)
    expect([ticks(), cost()]).toEqual([[false, false, false], ['', '', '']])
    expect(button('Add all 3', extra)).toBeTruthy()
  })

  it('says that "Undo" does not take stock corrections back', async () => {
    const { server } = await openList(inboxOf({ entries: [entry('a')], stock: STOCK }), { on: { 'POST /addon/book': () => ({ booking: 8, entries: 1 }) } })
    click('Lost', screen.getByTestId('stock-too-many'))
    server.inbox = inboxOf({ rev: 'after', bookings: [{ booking: 8, at: TS, entries: 1 }] })
    click('Book 1 entry and 1 stock correction', bar())
    const told = await screen.findByTestId('addon-told')
    await waitFor(() => expect(told.textContent).toBe('Booked: 1 entry and 1 stock correction. Stock corrections stay when you undo: delete them in the ledger on Inventory if they are wrong.Undo'))
  })

  it('has no list and no sentence without content, and names an item the tool does not know', async () => {
    await openList(inboxOf({ stock: [{ sku_id: 77, ledger: 0, game: 2 }] }))
    const part = screen.getByTestId('addon-stock')
    expect(within(part).getAllByRole('heading').map((h) => h.textContent.trim())).toEqual(['Stock', 'Not in the ledger 1 item'])
    expect(part.textContent).toMatch(/^StockNot/)
    expect(screen.queryByTestId('stock-too-many')).toBeNull()
    expect(within(part).getByRole('checkbox', { name: 'Add item 77' })).toBeTruthy()
    cleanup()
    await openList(inboxOf({ stock: [{ sku_id: 1, ledger: 2, game: 0 }] }))
    expect(within(screen.getByTestId('addon-stock')).getAllByRole('heading').map((h) => h.textContent)).toEqual(['Stock', 'Too many in the ledger'])
    cleanup()
    await openList(inboxOf({ gold: EXAMPLE.gold }))
    expect(screen.queryByTestId('addon-stock')).toBeNull()
  })

  it('shows an item with open entries without a difference, in a list of its own', async () => {
    await openList(inboxOf({ stock: STOCK, bookings: EXAMPLE.bookings }))
    expect(screen.getByTestId('stock-too-many').textContent).not.toContain('Scale')
    click(/^With open entries/)
    const open = screen.getByTestId('stock-open')
    expect(open.textContent).toContain('Scale')
    expect(within(open).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Item', 'In the ledger', 'In the game'])
  })

  it.each([
    ['open at the first import', [], true],
    ['closed after it', EXAMPLE.bookings, false],
  ])('has the goods the ledger does not know %s', async (_, bookings, open) => {
    await openList(inboxOf({ stock: STOCK, bookings }))
    expect(screen.queryByTestId('stock-unknown') != null).toBe(open)
    expect(button(/^Not in the ledger/).getAttribute('aria-expanded')).toBe(String(open))
  })

  it('proposes the gold of all characters, named one by one with the time, and says who is missing', async () => {
    const [c] = EXAMPLE.gold!.characters
    const characters = [EXAMPLE.characters[0], { ...EXAMPLE.characters[0], guid: 'Player-1-0000000B', name: 'Testbert Beispiel' }]
    const gold = { ...EXAMPLE.gold!, characters: [c, { ...c, guid: 'Player-1-0000000B', gold: 84_200, letters: 0, deposits: 0, ts: null }] }
    await openList(inboxOf({ gold, characters }), { on: { 'POST /addon/book': () => ({ booking: null, entries: 0 }) } })
    const part = screen.getByTestId('addon-gold')
    expect(part.textContent).toContain('Enter 166g 92s 80c as the gold you have')
    const [, one, two] = within(part).getAllByRole('row')
    expect(one.textContent).toBe(`Testalda Beispiel155g 00s 00c11g 62s 80c30s 00c${shortTime(c.ts!)}`)
    expect(two.textContent).toBe('Testbert Beispiel8g 42s 00c0c0cnever')
    expect(part.textContent).toContain('Characters not played since the addon was installed are missing, and their gold with them')
    // not ticked beforehand: without its tick nothing is there to send
    expect(within(part).getByRole('checkbox')).toHaveProperty('checked', false)
    expect(button('Book', bar())).toHaveProperty('disabled', true)
    fireEvent.click(within(part).getByRole('checkbox'))
    expect(button('Book the gold', bar())).toHaveProperty('disabled', false)
  })
})

describe('the gold', () => {
  it('can be booked alone, or left as it is', async () => {
    const { of } = await openList(inboxOf({ gold: EXAMPLE.gold }), { on: { 'POST /addon/book': () => ({ booking: null, entries: 0 }) } })
    const box = within(screen.getByTestId('addon-gold')).getByRole('checkbox')
    expect(button('Book', bar())).toHaveProperty('disabled', true)
    fireEvent.click(box)
    expect(bar().textContent).toBe('CheckBook the gold') // no count of entries: there are none
    click('Book the gold', bar())
    expect(await screen.findByText('Booked: the gold.')).toBeTruthy()
    expect(bodyOf(of('POST /addon/book'))).toEqual({ rev: EXAMPLE.rev, answers: {}, costs: {}, stock: {}, wallet: true })
  })
})

describe('check, refusal and change', () => {
  it('shows all that a booking would write, also the trades that change, and turns old with the next change', async () => {
    const { of } = await openList(EXAMPLE, { on: { 'POST /addon/book?dry_run=true': () => example.preview } })
    click('Check', bar())
    const preview = await screen.findByTestId('addon-preview')
    // nothing is written, so there is no new list to wait for
    expect(of('POST /addon/book')).toHaveLength(0)
    expect(of('GET /addon/inbox')).toHaveLength(1)
    expect(preview.textContent).toContain('11 new trades, 3 trades change')
    expect(preview.textContent).toContain('no purchase known')
    expect(screen.getByTestId('preview-changed').textContent).toContain('10 for 95s 90c, now 10 for 96s 00c')
    expect(document.activeElement?.textContent).toBe('What goes into your ledger')
    fireEvent.click(tick('Bolt'))
    expect(preview.textContent).toContain('You have changed something since. Check again.')
    expect(button('Check again', bar())).toBeTruthy()
    // back as it was is a change too: only a new check says what holds
    fireEvent.click(tick('Bolt'))
    expect(button('Check again', bar())).toBeTruthy()
  })

  it('says why a check failed, in one place only, and no longer once the next one went well', async () => {
    const { server, qc } = await openList(EXAMPLE, { on: { 'POST /addon/book?dry_run=true': () => json(503, { error: 'another import is running; try again in a moment' }) } })
    click('Check', bar())
    expect((await within(bar()).findByRole('alert')).textContent).toBe('Another import is running; try again in a moment.')
    expect(qc.getMutationCache().getAll().map((m) => m.meta)).toEqual([OWN_ERROR])
    server.on['POST /addon/book?dry_run=true'] = () => example.preview
    click('Check', bar())
    await screen.findByTestId('addon-preview')
    expect(within(bar()).queryByRole('alert')).toBeNull()
  })

  it('reads word for word: the counts, a move, why there is a trade that no entry names, and one that goes', async () => {
    const [{ before: old, after: now }] = example.preview.changed
    const row = { ts: TS, side: 'adjust', house_id: 111, sku_id: 1, qty: 1, total: 0, why: 'unknown' }
    const answer = { ...example.preview, unknown: [], rows: [] as object[], changed: [] as object[], deleted: [] as object[] }
    await openList(EXAMPLE, { on: { 'POST /addon/book?dry_run=true': () => answer } })
    const preview = async () => {
      click(/^Check/, bar())
      await waitFor(() => expect(button(/^Check/, bar()).textContent).toBe('Check'))
      return screen.getByTestId('addon-preview')
    }
    const title = 'What goes into your ledger'
    const none = await preview()
    expect(none.textContent).toBe(`${title}No trade.`)
    expect(within(none).queryByRole('list')).toBeNull()

    const at = shortTime(TS)
    const mine = `ClothBuy, Alliance, ${shortTime(old.ts)}10 for 95s 90c`
    answer.rows = [row]
    answer.changed = [{ before: old, after: now }]
    answer.deleted = [{ ...old, trade_id: 5 }]
    fireEvent.click(tick('Bolt'))
    const one = await preview()
    expect(one.textContent).toBe(
      `${title}1 new trade, 1 trade changes, 1 trade goesClothAdjustment, Alliance, ${at}no purchase known1 unit0cTrades you have already${mine}, now 10 for 96s 00c${mine}, it goes`,
    )

    answer.rows = [{ ...row, side: 'move', house_id: 112, to_house: 117, qty: 5, why: 'move' }, { ...row, side: 'buy', qty: 2, total: 50, why: 'vendor' }, { ...row, why: undefined }]
    answer.changed = [6, 7].map((trade_id) => ({ before: { ...old, trade_id }, after: now }))
    answer.deleted = [8, 9].map((trade_id) => ({ ...old, trade_id }))
    fireEvent.click(tick('Bolt'))
    const two = await preview()
    expect(two.textContent).toContain(
      `${title}3 new trades, 2 trades change, 2 trades goClothMove, 112 to Blackwater, ${at}moved to where it is needed5 units0cClothBuy, Alliance, ${at}bought at a vendor2 units50cClothAdjustment, Alliance, ${at}1 unit0cTrades you have already`,
    )
    expect([...two.querySelectorAll('span')].filter((el) => !el.textContent)).toEqual([]) // no empty mark
  })

  it('says what changes on a trade that keeps its numbers: mostly its time', async () => {
    const old = example.preview.changed[0].before
    const ts = '2026-12-23T02:24:00Z'
    const changed = [
      { before: old, after: { ...old, ts } },
      { before: { ...old, trade_id: 6 }, after: { ...old, trade_id: 6 } }, // only the cut, or the link to its plan
      { before: { ...old, trade_id: 7, side: 'move', total: 0 }, after: { ...old, trade_id: 7, side: 'move', total: 0, ts } },
    ]
    await openList(EXAMPLE, { on: { 'POST /addon/book?dry_run=true': () => ({ ...example.preview, rows: [], changed, unknown: [] }) } })
    click('Check', bar())
    const rows = within(await screen.findByTestId('preview-changed')).getAllByRole('listitem').map((l) => l.textContent.split(shortTime(old.ts))[1])
    expect(rows).toEqual([`10 for 95s 90c, now ${shortTime(ts)}`, '10 for 95s 90c, the numbers stay', `10 units, now ${shortTime(ts)}`])
  })

  const SENTENCE = 'Your ledger refuses this: the sale of 8 Cloth for 90s 00c'
  const refused = () => {
    const alert = within(bar()).getByRole('alert')
    expect(alert.textContent).toContain(SENTENCE)
    expect(within(alert).getByRole('link', { name: 'Go to this trade' }).getAttribute('href')).toBe('/item/1#position')
    expect(button('Check', bar())).toHaveProperty('disabled', false)
  }

  it('names the trade the ledger refuses, already with the list', async () => {
    await openList({ ...EXAMPLE, refused: example.refusal } as AddonInbox)
    refused()
  })

  it('names it after a check, which then shows nothing to book', async () => {
    await openList(EXAMPLE, { on: { 'POST /addon/book?dry_run=true': () => ({ ...example.preview, rows: [], changed: [], refused: example.refusal }) } })
    click('Check', bar())
    await within(bar()).findByRole('alert')
    refused()
    expect(screen.queryByTestId('addon-preview')).toBeNull()
  })

  it('takes no second click while it checks or books', async () => {
    const { route, answer } = underWay()
    const { of } = await openList(EXAMPLE, { on: { 'POST /addon/book?dry_run=true': route, 'POST /addon/book': route } })
    const buttons = () => within(bar()).getAllByRole<HTMLButtonElement>('button').slice(-2).map((b) => [b.textContent, b.disabled])
    click('Check', bar())
    await waitFor(() => expect(buttons()).toEqual([['Checking…', true], ['Book 5 entries', true]]))
    answer(example.preview)
    await waitFor(() => expect(buttons()).toEqual([['Check', false], ['Book 5 entries', false]]))
    click('Book 5 entries', bar())
    await waitFor(() => expect(buttons()).toEqual([['Check', true], ['Booking…', true]]))
    answer({ booking: 8, entries: 5 })
    await screen.findByText(/^Still in the list: 5 entries/) // the server here always has the same list
    expect(of('POST /addon/book')).toHaveLength(1)
  })

  it('takes the second of two quick clicks for none: it would be refused right below "Booked"', async () => {
    const { of } = await openList(EXAMPLE, { on: { 'POST /addon/book?dry_run=true': () => example.preview, 'POST /addon/book': () => ({ booking: 8, entries: 5 }) } })
    const twice = (name: string) => {
      const b = button(name, bar())
      fireEvent.click(b)
      fireEvent.click(b)
    }
    twice('Check')
    await screen.findByTestId('addon-preview')
    twice('Book 5 entries')
    await screen.findByText(/^Still in the list: 5 entries/) // the server here always has the same list
    expect([of('POST /addon/book?dry_run=true').length, of('POST /addon/book').length]).toEqual([1, 1])
    // the next one is not held back
    click('Check', bar())
    await waitFor(() => expect(of('POST /addon/book?dry_run=true')).toHaveLength(2))
  })

  it('books only when the file before it has been read, because the server does one thing at a time', async () => {
    const reading = underWay()
    const { server, of } = await openList(EXAMPLE, { on: { 'POST /addon/upload': reading.route, 'POST /addon/book': () => json(409, { error: 'the list has changed; load it again' }) } })
    pick(file())
    click('Book 5 entries', bar())
    await screen.findByText('Booking…')
    await waitFor(() => expect(of('POST /addon/upload')).toHaveLength(1))
    expect(of('POST /addon/book')).toHaveLength(0)
    server.inbox = { ...EXAMPLE, rev: 'with the new file' }
    reading.answer(upload())
    // It was meant for the list before the file.
    expect((await within(bar()).findByRole('alert')).textContent).toBe('The list has changed. Look at it again.')
    expect(bodyOf(of('POST /addon/book')).rev).toBe(EXAMPLE.rev)
  })

  it('names it when the booking fails, and nothing the user chose is lost', async () => {
    const { server } = await openList(EXAMPLE, { on: { 'POST /addon/book': () => json(400, example.refusal) } })
    fireEvent.click(tick('Bolt'))
    click('Book 4 entries', bar())
    await within(bar()).findByRole('alert')
    refused()
    expect(tick('Bolt').checked).toBe(false)
    // the next try starts without the old sentence
    server.on['POST /addon/book'] = () => ({ booking: 8, entries: 4 })
    server.inbox = { ...EXAMPLE, rev: 'after', entries: [PLAN, HAND] }
    click('Book 4 entries', bar())
    await screen.findByText('Booked: 4 entries.')
    expect(within(bar()).queryByRole('alert')).toBeNull()
  })

  it('says at once when there is no network, instead of booking by itself when it is back', async () => {
    const { of } = await openList(EXAMPLE, { on: { 'POST /addon/book': () => Promise.reject(new TypeError('Failed to fetch')) } })
    onlineManager.setOnline(false)
    try {
      click('Book 5 entries', bar())
      expect((await within(bar()).findByRole('alert')).textContent).toBe('The server does not answer. Try again in a moment.')
      expect(button('Book 5 entries', bar())).toHaveProperty('disabled', false)
    } finally {
      onlineManager.setOnline(true)
    }
    expect(of('POST /addon/book')).toHaveLength(1)
  })

  it('says no word about a list that is gone: neither the refusal nor what "Check" had found', async () => {
    const other = { ...EXAMPLE, rev: 'other' }
    const { server } = await openList(EXAMPLE, {
      on: { 'POST /addon/book?dry_run=true': () => example.preview, 'POST /addon/book': () => json(400, example.refusal), 'POST /addon/undo': () => ({ opened: 1 }) },
    })
    click('Check', bar())
    await screen.findByTestId('addon-preview')
    click('Book 5 entries', bar())
    await within(bar()).findByRole('alert')
    server.inbox = other
    click(/^Last bookings/)
    click(/^Undo 1 entry/)
    await screen.findByText('Taken back: 1 entry is in the list again.')
    expect(within(bar()).queryByRole('alert')).toBeNull()
    expect(screen.queryByTestId('addon-preview')).toBeNull()

    // A booking and its "Undo" bring the same list back, but not what was found before.
    click('Check', bar())
    await screen.findByTestId('addon-preview')
    server.on['POST /addon/book'] = () => ({ booking: 8, entries: 5 })
    server.inbox = inboxOf({ rev: 'after', bookings: [{ booking: 8, at: TS, entries: 5 }] })
    click('Book 5 entries', bar())
    await screen.findByText('Booked: 5 entries.')
    server.inbox = other
    click(/^Undo/, screen.getByTestId('addon-told'))
    await screen.findByText('Taken back: 5 entries are in the list again.')
    expect(screen.queryByTestId('addon-preview')).toBeNull()
    expect(button('Check', bar())).toBeTruthy()
  })

  it('loads the list again when it has changed, keeps the answers, marks what lost one, and does not send by itself', async () => {
    const { server, of } = await openList(EXAMPLE, {
      on: { 'POST /addon/book': () => json(409, { error: 'the list has changed; load it again' }) },
    })
    fireEvent.click(tick('Scale'))
    expect(line('Scale', 'merchant').textContent).toContain('waiting') // its purchase is put off
    click('Blackwater', ask('Which auction house was it?'))
    click('Tunic of Healing', ask('Which item is “Tunic of the Owl”?'))
    // what sold under this name is another item now
    server.inbox = { ...EXAMPLE, rev: 'new', questions: [EXAMPLE.questions[0], { ...EXAMPLE.questions[1], id: 'sku:other', choices: [101, 103] }], entries: EXAMPLE.entries.map((e) => (e === TUNIC ? { ...e, questions: ['sku:other'] } : e)) }
    click(/^Book 5 entries/, bar())
    expect((await within(bar()).findByRole('alert')).textContent).toBe('The list has changed. Look at it again.')
    expect(of('POST /addon/book')).toHaveLength(1)
    expect(tick('Scale').checked).toBe(false)
    expect(tick('Sword').checked).toBe(true)
    expect(ask('Which item is “Tunic of the Owl”?')).toBeTruthy()
    expect(bar().textContent).toContain('2 questions')
  })

  it('marks an entry whose answer the new list does not offer any more, until the user has looked at it', async () => {
    const plan = { opp_id: 7, strategy: 'dip' as const }
    const { server } = await openList(inboxOf({ entries: [entry('a', { plan })] }), { on: { 'POST /addon/book': () => json(409, { error: 'the list has changed; load it again' }) } })
    click('link all')
    server.inbox = inboxOf({ rev: 'new', entries: [entry('a')] })
    click('Book 1 entry', bar())
    await within(bar()).findByRole('alert')
    expect(line('Cloth').textContent).toContain('changed')
    expect(tick('Cloth').checked).toBe(false)
    const [e] = entries('Cloth')
    expect(e.textContent).toContain('This is not what you answered before. Look at it again.')
    click('Book', e)
    expect(line('Cloth').textContent).not.toContain('changed')
    expect(tick('Cloth').checked).toBe(true)
  })

  it('keeps what the user chose while another page is open, and the list as it was', async () => {
    const { of } = serve({ inbox: EXAMPLE })
    await open(
      <Routes>
        <Route path="/inventory/import" element={<ImportPage />} />
        <Route path="/inventory" element={<Link to="/inventory/import">back</Link>} />
      </Routes>,
    )
    await screen.findByTestId('addon-list')
    vi.useFakeTimers()
    try {
      fireEvent.click(tick('Bolt'))
      fireEvent.click(screen.getByRole('link', { name: 'Inventory' }))
      act(() => vi.advanceTimersByTime(3 * 3_600_000)) // a whole evening
    } finally {
      vi.useRealTimers()
    }
    fireEvent.click(screen.getByRole('link', { name: 'back' }))
    await screen.findByTestId('addon-list')
    expect(tick('Bolt').checked).toBe(false)
    expect(of('GET /addon/inbox')).toHaveLength(1)
  })

  it('loads the list again when a trade or the settings were changed on another page', async () => {
    const { server, of } = serve({ inbox: EXAMPLE })
    /** Any page that writes to the ledger. */
    const Other = () => {
      const log = useLedgerWrite(() => api('/trades', { method: 'POST', json: {} }))
      return <button onClick={() => log.mutate()}>{log.isSuccess ? 'Logged' : 'Log'}</button>
    }
    const { qc } = await open(
      <>
        <Link to="/inventory/import">to the import</Link>
        <Link to="/other">to another page</Link>
        <Routes>
          <Route path="/inventory/import" element={<ImportPage />} />
          <Route path="/other" element={<Other />} />
        </Routes>
      </>,
    )
    await screen.findByTestId('addon-list')
    fireEvent.click(tick('Bolt'))
    const elsewhere = async (change: () => unknown) => {
      fireEvent.click(screen.getByRole('link', { name: 'to another page' }))
      await change()
      fireEvent.click(screen.getByRole('link', { name: 'to the import' }))
      await screen.findByTestId('addon-list')
    }
    server.inbox = { ...EXAMPLE, rev: 'after', entries: EXAMPLE.entries.filter((e) => e !== HAND) }
    await elsewhere(async () => {
      click('Log')
      await screen.findByText('Logged')
    })
    expect(of('GET /addon/inbox')).toHaveLength(2)
    expect(screen.queryByText('Is this the purchase you logged yourself?')).toBeNull()
    expect(tick('Bolt').checked).toBe(false) // what the user chose is still there
    await elsewhere(() => settingsSaved(qc))
    expect(of('GET /addon/inbox')).toHaveLength(3)
  })

  it('shows the list as it is after the last upload, though an older one is still on its way', async () => {
    const old = underWay()
    const { server, of } = serve({ inbox: old.route, on: { 'POST /addon/upload': () => upload() } })
    await open()
    await waitFor(() => expect(of('GET /addon/inbox')).toHaveLength(1))
    server.inbox = inboxOf({ entries: [entry('a')] })
    pick(file())
    expect(await screen.findByTestId('addon-purchase')).toBeTruthy()
    await act(async () => old.answer(inboxOf()))
    expect(screen.getByTestId('addon-purchase')).toBeTruthy()
    expect(of('GET /addon/inbox')).toHaveLength(2)
  })

  it('does not change the list under the hands of the user when the window gets the focus or new prices come in', async () => {
    const { of, qc } = await openList(EXAMPLE)
    await act(async () => {
      await qc.invalidateQueries() // what a new snapshot does
      focusManager.setFocused(false)
      focusManager.setFocused(true)
    })
    focusManager.setFocused(undefined)
    expect(of('GET /addon/inbox')).toHaveLength(1)
    expect(of('GET /session').length).toBeGreaterThan(1) // everything else is renewed
  })
})

describe('not booked and last bookings', () => {
  const REASONS: [AddonReason, string][] = [
    ['item', 'The tool does not know this item yet.'], ['deposit', 'Its deposit is not known.'], ['unpaid', 'Not paid out yet.'],
    ['no_quote', 'Its price was not seen.'], ['no_answer', 'The game did not confirm it.'], ['no_product', 'It made no item.'],
    ['no_reagents', 'What it used is not known.'], ['hidden', 'The game does not show one of its reagents.'], ['other_product', 'It made another item than its recipe says.'],
    ['no_price', 'It left the bags at a vendor, and nobody paid for it.'], ['not_loaded', 'Its letter was taken before the game had loaded it.'],
    ['left', 'You left it out.'], ['deleted', 'You deleted its trade.'],
  ]

  it('says the reason of each, and offers "Put back" only for what the user decided', async () => {
    const [n] = EXAMPLE.not_booked
    const { server, of } = await openList(inboxOf({ not_booked: REASONS.map(([reason], i) => ({ ...n, key: `n${i}`, reason })), not_booked_total: 312 }), { on: { 'POST /addon/undo': () => ({ opened: 1 }) } })
    expect(screen.queryByTestId('addon-not-booked')).toBeNull() // closed at first
    click('Not booked 312')
    const part = screen.getByTestId('addon-not-booked')
    const rows = within(part).getAllByRole('listitem')
    REASONS.forEach(([reason, text], i) => {
      expect(within(rows[i]).getByRole('link', { name: 'Bag' }).getAttribute('href')).toBe('/item/3')
      expect(rows[i].textContent).toContain(text)
      expect(within(rows[i]).queryByRole('button') != null).toBe(reason === 'left' || reason === 'deleted')
    })
    expect(part.textContent).toMatch(/These are the newest 13\.$/)
    server.inbox = inboxOf({ entries: [entry('n11')] })
    click('Put back Bag', rows[11])
    expect(await screen.findByText('Bag is in the list again.')).toBeTruthy()
    expect(of('POST /addon/undo')[0].body).toEqual({ keys: ['n11'] })
    expect(line('Cloth')).toBeTruthy()
  })

  it('names what has no item in the tool, and says why it cannot be put back', async () => {
    const [n] = EXAMPLE.not_booked
    const not_booked = [{ ...n, sku_id: null, name: 'Letter', reason: 'left' as const }, { ...n, key: 'x', sku_id: null, name: null, kind: 'craft' as const, qty: 1 }]
    await openList(inboxOf({ not_booked, not_booked_total: 2 }), { on: { 'POST /addon/undo': () => json(503, { error: 'another import is running; try again in a moment' }) } })
    click('Not booked 2')
    const part = screen.getByTestId('addon-not-booked')
    const at = shortTime(n.ts)
    expect(part.textContent).toBe(`Letter5 units, lost deposit, ${at}You left it out.Put backAn item without a name1 unit, craft, ${at}Its deposit is not known.`)
    click('Put back Letter')
    expect((await within(part).findByRole('alert')).textContent).toBe('Another import is running; try again in a moment.')
  })

  it('takes an older booking back after a question', async () => {
    const { of } = await openList(inboxOf({ bookings: EXAMPLE.bookings }), { on: { 'POST /addon/undo': () => ({ opened: 1 }) } })
    expect(screen.queryByRole('button', { name: /^Not booked/ })).toBeNull()
    click(/^Last bookings/)
    confirm.mockReturnValueOnce(false)
    click(/^Undo 1 entry/)
    click(/^Undo 1 entry/)
    expect(await screen.findByText('Taken back: 1 entry is in the list again.')).toBeTruthy()
    expect(confirm.mock.calls).toEqual(Array(2).fill([expect.stringMatching(/^Take back 1 entry, .* What you changed on these trades since is undone too\.$/)]))
    expect(of('POST /addon/undo').map((x) => x.body)).toEqual([example.undo1])
  })

  it('takes a booking back once, however often the user clicks', async () => {
    const { route, answer } = underWay()
    const { of } = await openList(inboxOf({ bookings: EXAMPLE.bookings }), { on: { 'POST /addon/undo': route } })
    click(/^Last bookings/)
    click(/^Undo 1 entry/)
    expect((await screen.findByText('Undoing…')).closest('button')).toHaveProperty('disabled', true)
    answer({ opened: 1 })
    await screen.findByText('Taken back: 1 entry is in the list again.')
    expect(of('POST /addon/undo')).toHaveLength(1)
  })

  it('says why it cannot be taken back', async () => {
    const { of } = await openList(inboxOf({ bookings: EXAMPLE.bookings }), { on: { 'POST /addon/undo': () => json(400, example.refusal) } })
    click(/^Last bookings/)
    click(/^Undo 1 entry/)
    const alert = await within(screen.getByTestId('addon-bookings')).findByRole('alert')
    expect(alert.textContent).toContain('Your ledger refuses this: the sale of 8 Cloth')
    expect(of('GET /addon/inbox')).toHaveLength(1) // the list is still right
  })

  it.each([404, 409])('loads the list again when the booking is not there any more (%i)', async (status) => {
    const { server, of } = await openList(inboxOf({ bookings: EXAMPLE.bookings }), { on: { 'POST /addon/undo': () => json(status, { error: 'no such booking' }) } })
    click(/^Last bookings/)
    server.inbox = inboxOf({ entries: [entry('a')] })
    click(/^Undo 1 entry/)
    await waitFor(() => expect(line('Cloth')).toBeTruthy())
    expect(of('GET /addon/inbox')).toHaveLength(2)
    expect(screen.queryByRole('button', { name: /^Last bookings/ })).toBeNull()
  })
})

describe('the CSV import', () => {
  const openCsv = async () => {
    await open()
    fireEvent.mouseDown(screen.getByRole('tab', { name: 'CSV file' }))
  }

  it('starts anew after an import, and says how many trades came in', async () => {
    const { of } = serve({
      on: {
        'POST /trades/import?dry_run=true': () => ({ dry_run: true, rows: 2, valid: 2, duplicates: 1, imported: 0, errors: [] }),
        'POST /trades/import?dry_run=false': () => ({ dry_run: false, rows: 2, valid: 2, duplicates: 1, imported: 2, errors: [] }),
      },
    })
    await openCsv()
    const input = screen.getByLabelText<HTMLInputElement>('CSV file')
    const csv = new File(['ts,house_id'], 'trades.csv')
    const emptied = vi.spyOn(input, 'value', 'set')
    fireEvent.change(input, { target: { files: [csv] } })
    await screen.findByText('trades.csv')
    expect(emptied).toHaveBeenCalledWith('') // so that the same file can be picked again
    expect(button('Import')).toHaveProperty('disabled', true) // not before a check
    click('Check')
    expect((await screen.findByTestId('import-result')).textContent).toContain('2 rows are fine; nothing written yet.')
    expect(screen.getByTestId('import-duplicates')).toBeTruthy()
    click('Import')
    await waitFor(() => expect(screen.getByTestId('import-done').textContent).toBe('Imported 2 trades.'))
    // a second click would add every row once more
    expect(screen.queryByTestId('import-result')).toBeNull()
    expect(screen.queryByText('trades.csv')).toBeNull()
    for (const name of ['Check', 'Import']) expect(button(name)).toHaveProperty('disabled', true)
    fireEvent.change(input, { target: { files: [csv] } })
    await screen.findByText('trades.csv')
    expect(screen.getByTestId('import-done').textContent).toBe('')
    expect(of('POST /trades/import?dry_run=false')).toHaveLength(1)
  })

  it('counts a single row as one, and names the line of each error', async () => {
    const { server } = serve({ on: { 'POST /trades/import?dry_run=true': () => ({ dry_run: true, rows: 1, valid: 1, imported: 0, errors: [] }) } })
    await openCsv()
    fireEvent.change(screen.getByLabelText('CSV file'), { target: { files: [new File(['ts,house_id'], 'trades.csv')] } })
    await screen.findByText('trades.csv')
    click('Check')
    expect((await screen.findByTestId('import-result')).textContent).toBe('1 row is fine; nothing written yet.')
    expect(screen.queryByTestId('import-duplicates')).toBeNull()
    server.on['POST /trades/import?dry_run=true'] = () => json(400, { dry_run: true, rows: 1, valid: 0, imported: 0, errors: [{ line: 2, message: 'unknown side' }, { line: null, message: 'no column "ts"' }] })
    click('Check')
    await waitFor(() => expect([...screen.getByTestId('import-result').querySelectorAll('li')].map((li) => li.textContent)).toEqual(['Line 2: unknown side', 'no column "ts"']))
    expect(button('Import')).toHaveProperty('disabled', true)
    // a rejected import writes nothing, so nothing is said to be imported
    fireEvent.change(screen.getByLabelText('CSV file'), { target: { files: [] } })
    expect(await screen.findByText('No file chosen')).toBeTruthy()
    expect(screen.queryByTestId('import-result')).toBeNull()
    expect(button('Check')).toHaveProperty('disabled', true)
  })

  it('takes one click only, and shows the errors when the import is refused after a good check', async () => {
    const fine = { rows: 1, valid: 1, imported: 0, errors: [] }
    const { route, answer } = underWay()
    const { server, of } = serve({ on: { 'POST /trades/import?dry_run=true': route, 'POST /trades/import?dry_run=false': route } })
    await openCsv()
    fireEvent.change(screen.getByLabelText('CSV file'), { target: { files: [new File(['ts,house_id'], 'trades.csv')] } })
    await screen.findByText('trades.csv')
    const offered = () => ['Choose file', 'Check', 'Import'].filter((name) => !(button(name) as HTMLButtonElement).disabled)
    expect(offered()).toEqual(['Choose file', 'Check'])
    click('Check')
    await waitFor(() => expect(offered()).toEqual([])) // another file would get the answer that is for this one
    answer({ ...fine, dry_run: true })
    await waitFor(() => expect(offered()).toEqual(['Choose file', 'Check', 'Import']))
    click('Import')
    await waitFor(() => expect(offered()).toEqual([]))
    answer({ ...fine, dry_run: false, imported: 1 })
    expect(await screen.findByText('Imported 1 trade.')).toBeTruthy()
    expect(offered()).toEqual(['Choose file'])
    expect(of('POST /trades/import?dry_run=false')).toHaveLength(1)

    fireEvent.change(screen.getByLabelText('CSV file'), { target: { files: [new File(['ts,house_id'], 'trades.csv')] } })
    await screen.findByText('trades.csv')
    server.on = {
      'POST /trades/import?dry_run=true': () => ({ ...fine, dry_run: true }),
      'POST /trades/import?dry_run=false': () => json(400, { ...fine, dry_run: false, valid: 0, errors: [{ line: 2, message: 'more sold than held' }] }),
    }
    click('Check')
    await screen.findByTestId('import-result')
    click('Import')
    expect(await screen.findByText('Line 2: more sold than held')).toBeTruthy()
    expect(screen.getByTestId('import-done').textContent).toBe('')
    expect(screen.getByText('trades.csv')).toBeTruthy()
  })
})
