// The session, the gates and logging out, with the real `App` (code review, area i).
import { QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from '@/App'
import { PasswordRequiredPage } from '@/components/onboarding/PasswordRequired'
import { client, json, mockApi, SETTINGS, type Answer } from '@/lib/testing'
import { LoginPage } from '@/pages/Login'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const USER = { user_id: 1, username: 'anna', is_admin: false, must_change_password: false }
const ONBOARDING = { state: SETTINGS.settings.onboarding, steps: [], open: 0, show_wizard: false, show_card: false }
const HEALTH = { ok: true, database: true, collector_stale: false, stale_after_minutes: 100, snapshot_ts: null, streams: [], now: new Date().toISOString() }
const BAD_GATEWAY = () => new Response('<html>502 Bad Gateway</html>', { status: 502 })
const settle = () => new Promise((r) => setTimeout(r, 50))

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

describe('the gates', () => {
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
  it('without a session the first check leads to the login page', async () => {
    start('/flips', (url) => (url === '/api/session' ? json(401, { error: 'not logged in' }) : undefined))
    await waitFor(() => expect(window.location.pathname).toBe('/login'))
    expect(new URLSearchParams(window.location.search).get('next')).toBe('/flips')
  })
})

// i-9: any failed re-check of the session sent a signed-in user to the login page, not
// only a 401: the API restarting during a deploy (502), a phone waking up without network.
describe('the session check fails for a moment', () => {
  it('keeps the signed-in user on the page, with the cache', async () => {
    let down = false
    const { qc } = start('/help', (url) => (down && url === '/api/session' ? BAD_GATEWAY() : undefined))
    await screen.findByTestId('session-user')
    qc.setQueryData(['plan'], { secret: 'of anna' })
    // The session is asked again when the window gets the focus after a minute.
    down = true
    await qc.refetchQueries({ queryKey: ['session'] })
    await settle()
    expect(qc.getQueryState(['session'])?.status).toBe('error')
    expect({ path: window.location.pathname, cacheKept: qc.getQueryData(['plan']) !== undefined }).toEqual({ path: '/help', cacheKept: true })
    expect(screen.getByTestId('session-user')).toBeTruthy()
  })

  it('keeps the page when the network is gone', async () => {
    let down = false
    const { qc } = start('/help', (url) => {
      if (down && url === '/api/session') throw new TypeError('Failed to fetch')
      return undefined
    })
    await screen.findByTestId('session-user')
    down = true
    await qc.refetchQueries({ queryKey: ['session'] })
    await settle()
    expect(window.location.pathname).toBe('/help')
  })

  it('on the first check: says that the server does not answer, and tries again', async () => {
    let down = true
    start('/flips', (url) => (down && url === '/api/session' ? BAD_GATEWAY() : undefined))
    const again = await screen.findByRole('button', { name: 'Try again' })
    expect(window.location.pathname).toBe('/flips') // not the login page: nobody was signed out
    expect(document.body.textContent).toContain('The server does not answer')
    expect(document.body.textContent).not.toContain('502')
    down = false
    fireEvent.click(again)
    await screen.findByTestId('session-user')
    expect(window.location.pathname).toBe('/flips')
  })
})

describe('the login page', () => {
  function login(answer: () => Answer, qc = client()) {
    const calls = mockApi((url) => (url === '/api/login' ? answer() : {}))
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
    return { calls, qc }
  }

  // i-9, second half: a login on a page that still held the previous user's answers
  // showed them as fresh data to the next user.
  it('starts the next user from an empty cache', async () => {
    const qc = client()
    qc.setQueryData(['ledger', 'positions', undefined], { user_id: 1, owner: 'anna' })
    qc.setQueryData(['settings'], SETTINGS)
    const { calls } = login(() => ({ user: { ...USER, user_id: 2, username: 'bob' } }), qc)
    await waitFor(() => expect(calls.some((c) => c.url === '/api/login' && c.method === 'POST')).toBe(true))
    await waitFor(() => expect(qc.getQueryData(['ledger', 'positions', undefined])).toBeUndefined())
    expect(qc.getQueryData(['settings'])).toBeUndefined()
  })

  it('says "wrong username or password" only when the API said so', async () => {
    login(() => json(401, { error: 'wrong username or password' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Wrong username or password.')
  })

  it('says that the server does not answer on a 502, not that the password is wrong', async () => {
    login(BAD_GATEWAY)
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('The server does not answer')
    expect(alert.textContent).not.toContain('Wrong')
  })

  it('says that the server does not answer when the network is gone', async () => {
    login(() => {
      throw new TypeError('Failed to fetch')
    })
    expect((await screen.findByRole('alert')).textContent).toContain('The server does not answer')
  })
})

// i-10: logging out cleared the cache and showed the login page whether or not the
// request reached the server. The cookie and the server session were then still valid,
// and the next person at that browser was signed in as the user.
describe('logging out', () => {
  it('ends on the login page with an empty cache when the server did it', async () => {
    const { calls, qc } = start('/help')
    await screen.findByTestId('session-user')
    qc.setQueryData(['plan'], { secret: 'of anna' })
    fireEvent.click(screen.getAllByLabelText('Log out')[0])
    await waitFor(() => expect(window.location.pathname).toBe('/login'))
    expect(calls.some((c) => c.url === '/api/logout' && c.method === 'POST')).toBe(true)
    expect(qc.getQueryData(['plan'])).toBeUndefined()
  })

  for (const [name, fail] of [
    ['the request cannot reach the server', () => { throw new TypeError('Failed to fetch') }],
    ['the proxy answers 502', BAD_GATEWAY],
  ] as const) {
    it(`stays signed in on the page and says so when ${name}`, async () => {
      const { calls, qc } = start('/help', (url, method) => (url === '/api/logout' && method === 'POST' ? fail() : undefined))
      await screen.findByTestId('session-user')
      qc.setQueryData(['plan'], { secret: 'of anna' })
      fireEvent.click(screen.getAllByLabelText('Log out')[0])
      await waitFor(() => expect(calls.some((c) => c.url === '/api/logout')).toBe(true))
      expect((await screen.findByRole('alert')).textContent).toContain('You are still signed in')
      expect(window.location.pathname).toBe('/help')
      expect(qc.getQueryData(['plan'])).toBeDefined()
    })
  }

  it('a 401 from the logout (the session had ended already) leads to the login page without a complaint', async () => {
    const { qc } = start('/help', (url, method) => (url === '/api/logout' && method === 'POST' ? json(401, { error: 'not logged in' }) : undefined))
    await screen.findByTestId('session-user')
    qc.setQueryData(['plan'], { secret: 'of anna' })
    fireEvent.click(screen.getAllByLabelText('Log out')[0])
    await waitFor(() => expect(window.location.pathname).toBe('/login'))
    expect(qc.getQueryData(['plan'])).toBeUndefined()
    expect(screen.queryByText(/still signed in/)).toBeNull()
  })

  it('the password page: stays and says so when the logout did not reach the server', async () => {
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    const qc = client()
    qc.setQueryData(['session'], { user: { ...USER, must_change_password: true } })
    const calls = mockApi((url) => {
      if (url === '/api/logout') throw new TypeError('Failed to fetch')
      return {}
    })
    render(
      <QueryClientProvider client={qc}>
        <PasswordRequiredPage username="anna" />
      </QueryClientProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(calls.some((c) => c.url === '/api/logout')).toBe(true))
    expect((await screen.findByRole('alert')).textContent).toContain('You are still signed in')
    expect(assign).not.toHaveBeenCalled()
    expect(qc.getQueryData(['session'])).toBeDefined()
  })
})
