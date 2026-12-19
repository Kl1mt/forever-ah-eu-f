// Review P15 area i (i-11): what a logged trade and a new alert rule mark as out of date.
// The "getting started" card (`GET /api/onboarding`) ticks "Log your first trade", "Enter
// the gold you have" and "Set your first alert" from this data.
import { QueryClientProvider } from '@tanstack/react-query'
import { renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { useAlertWrite, useLedgerWrite } from '@/lib/queries'
import { client } from './harness'

afterEach(() => vi.unstubAllGlobals())

it('i-11: a ledger write and an alert write mark the onboarding card as out of date', async () => {
  const qc = client()
  qc.setQueryData(['onboarding'], { show_card: true, steps: [{ id: 'trade', kind: 'action', done: false }] })
  qc.setQueryData(['plan'], {})
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  const ledger = renderHook(() => useLedgerWrite(async () => ({ trade_ids: [1] })), { wrapper })
  ledger.result.current.mutate(undefined)
  await waitFor(() => expect(qc.getQueryState(['plan'])?.isInvalidated).toBe(true)) // the plan is refreshed
  const afterTrade = qc.getQueryState(['onboarding'])?.isInvalidated
  const alert = renderHook(() => useAlertWrite(async () => ({ rule_id: 1 })), { wrapper })
  alert.result.current.mutate(undefined)
  await waitFor(() => expect(alert.result.current.isSuccess).toBe(true))
  const afterAlert = qc.getQueryState(['onboarding'])?.isInvalidated
  expect({ afterTrade, afterAlert }).toEqual({ afterTrade: true, afterAlert: true })
})
