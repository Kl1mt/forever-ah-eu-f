// Review P15 area i: the Settings page (budget, risk profile, home house).
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SettingsPage } from '@/pages/Settings'
import { client, mockApi, SETTINGS, show } from './harness'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

type S = typeof SETTINGS

function server(first: S) {
  const state = { now: first }
  const calls = mockApi((url, method, body) => {
    if (url === '/api/settings' && method === 'GET') return state.now
    if (url === '/api/settings' && method === 'PUT') {
      state.now = { ...state.now, settings: { ...state.now.settings, ...(body as object) } }
      return { settings: state.now.settings, professions: [], recalculated: false }
    }
    return {}
  })
  return { state, calls }
}

describe('i-5: saving Settings', () => {
  it('marks the plan and the opportunities as out of date (they depend on budget, profile and home house)', async () => {
    const { calls } = server(SETTINGS)
    const qc = client()
    // The Dashboard and Flips were open a few seconds ago: their answers are in the cache.
    qc.setQueryData(['plan'], { settings: { budget: 5_000_000 } })
    qc.setQueryData(['opportunities', ''], { rows: [] })
    show(<SettingsPage />, { qc })
    const budget = (await screen.findByLabelText('Budget')) as HTMLInputElement
    fireEvent.change(budget, { target: { value: '100' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    await waitFor(() => expect(qc.getQueryData<S>(['settings'])?.settings.budget).toBe(1_000_000))
    expect(qc.getQueryState(['plan'])?.isInvalidated).toBe(true)
    expect(qc.getQueryState(['opportunities', ''])?.isInvalidated).toBe(true)
  })
})

describe('i-6: saving Settings', () => {
  it('does not write back keys the form does not edit (saved views, the onboarding state) from the moment the page was opened', async () => {
    const { state, calls } = server(SETTINGS)
    const qc = client()
    show(<SettingsPage />, { qc })
    const budget = (await screen.findByLabelText('Budget')) as HTMLInputElement

    // Meanwhile, on the phone or in a second tab: a view is saved on Market and the
    // "getting started" card is dismissed. This tab learns of it at its next refetch
    // (window focus), as TanStack Query does for the `settings` query.
    const newer = {
      ...SETTINGS,
      settings: {
        ...SETTINGS.settings,
        views: { market: [{ name: 'Cheap cloth', query: 'class=7&max_z=-1.5', hidden: [] }], flips: [] },
        onboarding: { wizard_done: true, dismissed: true, confirmed: ['plan'], seen_news: '2026-12-17' },
      },
    }
    state.now = newer
    await qc.invalidateQueries({ queryKey: ['settings'] })
    expect(qc.getQueryData<S>(['settings'])?.settings.views.market).toHaveLength(1)

    fireEvent.change(budget, { target: { value: '100' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    const put = calls.find((c) => c.method === 'PUT')!.body as Partial<S['settings']>
    // Right: the body leaves `views` and `onboarding` alone, or sends the current ones.
    expect(put.views === undefined || put.views.market.length === 1).toBe(true)
    expect(put.onboarding === undefined || put.onboarding.dismissed === true).toBe(true)
  })
})

describe('i-7: a very large amount in a gold field', () => {
  it('shows the "enter gold" hint (or the amount) instead of taking the page down', async () => {
    server(SETTINGS)
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})
    show(<SettingsPage />)
    const budget = (await screen.findByLabelText('Budget')) as HTMLInputElement
    let thrown: unknown = null
    try {
      // 13 digits of gold (a pasted copper amount, a cat on the keyboard): 10^16 copper
      fireEvent.change(budget, { target: { value: '1000000000000' } })
    } catch (e) {
      thrown = e
    }
    const stillThere = screen.queryByLabelText('Budget') != null
    expect({ thrown: thrown ? String(thrown) : null, stillThere, logged: errors.mock.calls.length > 0 }).toEqual({ thrown: null, stillThere: true, logged: false })
  })
})
