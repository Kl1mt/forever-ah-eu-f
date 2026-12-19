// The Help pages, rendered (code review: the pages the review of area i had not read).
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { newestNews } from '@/help'
import { json, mockApi, show } from '@/lib/testing'
import { HelpArticlePage, HelpReportPage } from '@/pages/Help'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const pause = (ms: number) => new Promise((r) => setTimeout(r, ms))

describe('opening "What\'s new"', () => {
  const state = { wizard_done: true, dismissed: true, confirmed: [], seen_news: null as string | null }
  const onboarding = (s: typeof state) => ({ state: s, steps: [], open: 0, show_wizard: false, show_card: false })
  const page = () =>
    show(
      <Routes>
        <Route path="/help/:slug" element={<HelpArticlePage />} />
      </Routes>,
      { path: '/help/whats-new' },
    )

  it('stores the newest entry as seen, once', async () => {
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    let kept = state
    const calls = mockApi((url, method, body) => {
      if (url === '/api/onboarding') return onboarding(kept)
      if (url === '/api/settings' && method === 'PUT') {
        kept = (body as { onboarding: typeof state }).onboarding
        return {}
      }
      return {}
    })
    page()
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    await pause(150)
    const puts = calls.filter((c) => c.method === 'PUT')
    expect(puts).toHaveLength(1)
    expect(puts[0].body).toEqual({ onboarding: { ...state, seen_news: newestNews } })
  })

  it('tries once when the server refuses the write, not again and again', async () => {
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    const calls = mockApi((url, method) => {
      if (url === '/api/onboarding') return onboarding(state)
      if (url === '/api/settings' && method === 'PUT') return json(500, { error: 'internal error (KeyError)' })
      return {}
    })
    page()
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    // each failed write made the app read the state again, find the entry unseen and write again
    await pause(300)
    expect(calls.filter((c) => c.method === 'PUT')).toHaveLength(1)
  })
})

describe('a help article', () => {
  it('opens when the address names a section that cannot be read', async () => {
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    mockApi(() => ({}))
    // "%E0%A4%A" is not a complete character: decoding it throws
    const open = () =>
      show(
        <Routes>
          <Route path="/help/:slug" element={<HelpArticlePage />} />
        </Routes>,
        { path: '/help/faq#%E0%A4%A' },
      )
    expect(open).not.toThrow()
    expect(await screen.findByRole('link', { name: 'All help' })).toBeTruthy()
  })
})

describe('the problem report', () => {
  async function sendFrom(from: string) {
    mockApi(() => ({}))
    show(<HelpReportPage />, { path: `/help/report?from=${encodeURIComponent(from)}` })
    fireEvent.change(screen.getByTestId('report-body'), { target: { value: 'The chart is empty.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send report' }))
    return (await screen.findByRole('link', { name: 'Back to the page' })).getAttribute('href')
  }

  it('leads back to the page the report came from', async () => {
    expect(await sendFrom('/market?kind=commodity')).toBe('/market?kind=commodity')
  })

  it('leads back to the Dashboard when "from" is not a page of the app', async () => {
    // "//host" is another site to the browser, and so is "/\host"
    expect(await sendFrom('//example.org/x')).toBe('/')
    cleanup()
    expect(await sendFrom('/\\example.org/x')).toBe('/')
    cleanup()
    expect(await sendFrom('https://example.org/x')).toBe('/')
  })
})
