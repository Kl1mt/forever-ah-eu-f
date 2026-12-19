// The logic of the pages, tested with the page rendered: what a form shows and sends,
// what a save marks as out of date (code review, area i).
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { WizardPage } from '@/components/onboarding/Wizard'
import { ruleParams, type RuleForm } from '@/lib/alerts'
import { USE_A_POINT } from '@/lib/format'
import { mockApi, SETTINGS, show } from '@/lib/testing'
import { WalletForm } from '@/pages/Inventory'
import { SettingsPage } from '@/pages/Settings'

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
