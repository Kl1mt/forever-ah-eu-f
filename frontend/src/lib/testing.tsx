// A small harness for the page tests (written in the code review of area i). Pages are
// rendered in jsdom with a real QueryClient and router; `fetch` is replaced by a table of
// answers and every request is recorded. Only tests import this file.
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { configure, render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { ApiError } from '@/lib/api'

// How long `waitFor` and `findBy…` wait. The default of one second is too short on a busy machine:
// the Market page needs longer there to draw what was typed.
configure({ asyncUtilTimeout: 5_000 })

export interface Call {
  url: string
  method: string
  body: unknown
}

export type Answer = unknown | Response | Promise<unknown>

/** `routes(url, method, body)` gives the JSON to answer with, a `Response`, or throws. */
export function mockApi(routes: (url: string, method: string, body: unknown) => Answer): Call[] {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      let body: unknown
      try {
        body = init?.body ? JSON.parse(String(init.body)) : undefined
      } catch {
        body = init?.body
      }
      calls.push({ url, method, body })
      const out = await routes(url, method, body)
      if (out instanceof Response) return out
      return new Response(JSON.stringify(out ?? {}), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }),
  )
  return calls
}

interface Drawn {
  yAxis: unknown
  series: { data: unknown[]; markLine?: { data: unknown[] } }[]
}
const drawn = new WeakMap<Element, Drawn>()

/** jsdom has no canvas: an element takes the place of a chart, and `chartOption` gives what the
 * page wants drawn there. Used as
 * `vi.mock('@/components/Chart', async (original) => (await import('@/lib/testing')).noCanvas(original))`. */
export async function noCanvas(original: () => Promise<unknown>) {
  const Chart = ({ option }: { option: unknown }) => (
    <div
      data-testid="chart"
      ref={(el) => {
        if (el) drawn.set(el, option as Drawn)
      }}
    />
  )
  return { ...((await original()) as object), Chart }
}
export const chartOption = (chart: Element): Drawn => drawn.get(chart)!

export const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** The same defaults as `frontend/src/main.tsx`. */
export function client(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache(),
    mutationCache: new MutationCache(),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: true,
        retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
        retryDelay: 1,
      },
    },
  })
}

export function show(ui: ReactElement, opts: { qc?: QueryClient; path?: string } = {}) {
  const qc = opts.qc ?? client()
  const view = render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[opts.path ?? '/']}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
  return { qc, ...view }
}

export const SETTINGS = {
  settings: {
    home_house: 111,
    budget: 5_000_000,
    risk_profile: 'balanced',
    trade_blackwater: false,
    time_zone: 'Europe/Berlin',
    characters: [],
    allow_subcraft: true,
    cooldowns_ready: false,
    quiet_hours: null,
    briefing_times: [],
    digest: false,
    digest_min_profit: 10_000,
    digest_min_confidence: 0.6,
    discord: false,
    onboarding: { wizard_done: true, dismissed: false, confirmed: [], seen_news: null },
    views: { market: [], flips: [] },
  },
  professions: [],
  defaults: {},
  options: {
    home_house: [111, 114, 117],
    risk_profile: ['conservative', 'balanced', 'aggressive'],
    professions: [],
    profiles: {},
  },
}
