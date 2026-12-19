// Review P15 area i: the session, the gates and logging out, with the real `App`.
import { QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from '@/App'
import { client, json, mockApi, SETTINGS, type Answer } from './harness'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const USER = { user_id: 1, username: 'anna', is_admin: false, must_change_password: false }
const ONBOARDING = { state: SETTINGS.settings.onboarding, steps: [], open: 0, show_wizard: false, show_card: false }
const HEALTH = { ok: true, database: true, collector_stale: false, stale_after_minutes: 100, snapshot_ts: null, streams: [], now: '2026-12-18T12:00:00Z' }

function start(path: string, over: (url: string, method: string) => Answer | undefined = () => undefined) {
  window.history.pushState({}, '', path)
  const calls = mockApi((url, method) => {
    const special = over(url, method)
    if (special !== undefined) return special
    if (url === '/api/session') return { user: USER }
    if (url === '/api/onboarding') return ONBOARDING
    if (url === '/api/health') return HEALTH
    if (url === '/api/settings') return SETTINGS
    return {}
  })
  const qc = client()
  render(
    <QueryClientProvider client={qc}>
      <App />
    </QueryClientProvider>,
  )
  return { calls, qc }
}

describe('checked and right: the gates', () => {
  it('an account that must change its password sees only the password page, whatever the address', async () => {
    const { calls } = start('/flips', (url) => (url === '/api/session' ? { user: { ...USER, must_change_password: true } } : undefined))
    await screen.findByTestId('password-required')
    expect(calls.some((c) => c.url.startsWith('/api/opportunities'))).toBe(false)
  })
  it('until the wizard is done every address leads to /welcome', async () => {
    start('/inventory', (url) => (url === '/api/onboarding' ? { ...ONBOARDING, show_wizard: true } : undefined))
    await waitFor(() => expect(window.location.pathname).toBe('/welcome'))
  })
  it('a 401 in the middle of a session clears the cache and goes to /login with the page as `next`', async () => {
    let expired = false
    const { qc } = start('/help?x=1', (url) => (expired && url === '/api/settings' ? json(401, { error: 'not logged in' }) : undefined))
    await screen.findByTestId('session-user')
    qc.setQueryData(['plan'], { secret: 'of anna' })
    expired = true
    await qc.refetchQueries({ queryKey: ['settings'] })
    await waitFor(() => expect(window.location.pathname).toBe('/login'))
    expect(new URLSearchParams(window.location.search).get('next')).toBe('/help?x=1')
    expect(qc.getQueryData(['plan'])).toBeUndefined()
  })
})

describe('i-9: the session check fails for a moment (a deploy, a phone waking up without network)', () => {
  it('keeps the signed-in user on the page', async () => {
    let down = false
    const { qc } = start('/help', (url) => (down && url === '/api/session' ? new Response('<html>502 Bad Gateway</html>', { status: 502 }) : undefined))
    await screen.findByTestId('session-user')
    qc.setQueryData(['plan'], { secret: 'of anna' })
    // The session is asked again when the window gets the focus after a minute
    // (`staleTime: 60_000`, `refetchOnWindowFocus`); here the API is restarting.
    down = true
    await qc.refetchQueries({ queryKey: ['session'] })
    await new Promise((r) => setTimeout(r, 50))
    expect({ path: window.location.pathname, cacheKept: qc.getQueryData(['plan']) !== undefined }).toEqual({ path: '/help', cacheKept: true })
  })
})

describe('i-10: logging out while the request cannot reach the server', () => {
  it('does not show the login page as if the session had ended', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const { calls } = start('/help', (url, method) => {
      if (url === '/api/logout' && method === 'POST') throw new TypeError('Failed to fetch')
      return undefined
    })
    await screen.findByTestId('session-user')
    fireEvent.click(screen.getAllByLabelText('Log out')[0])
    await waitFor(() => expect(calls.some((c) => c.url === '/api/logout')).toBe(true))
    await new Promise((r) => setTimeout(r, 50))
    // The cookie was not cleared (the request never arrived): the session is still valid.
    expect(window.location.pathname).not.toBe('/login')
  })
})

describe('i-9 (second half): a login on a page that still holds the previous user\'s answers', () => {
  it('starts from an empty cache', async () => {
    const { LoginPage } = await import('@/pages/Login')
    const { MemoryRouter } = await import('react-router')
    const calls = mockApi((url) => (url === '/api/login' ? { user: { ...USER, user_id: 2, username: 'bob' } } : url === '/api/session' ? { user: { ...USER, user_id: 2, username: 'bob' } } : {}))
    const qc = client()
    // what i-9 leaves behind: anna's answers, fetched a few seconds ago
    qc.setQueryData(['ledger', 'positions', undefined], { user_id: 1, owner: 'anna' })
    qc.setQueryData(['settings'], SETTINGS)
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/login']}>
          <LoginPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'bob' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'a-long-password' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(calls.some((c) => c.url === '/api/login' && c.method === 'POST')).toBe(true))
    await new Promise((r) => setTimeout(r, 100)) // the mutation's onSuccess has run
    // bob is signed in; anna's positions are still served from the cache as fresh data
    expect(qc.getQueryData(['ledger', 'positions', undefined])).toBeUndefined()
  })
})
