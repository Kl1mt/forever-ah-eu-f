import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import type { StreamHealth } from '@/lib/api'
import { serverTime } from '@/lib/hooks'
import { fetchHealth, useSettings } from '@/lib/queries'

// The live data age of the top bar (spec 09 section 2a): the home house's newest snapshot,
// the next expected one, and a refresh of the open page when a new one was processed.

/** The stream the badge shows: the home house's auctions, else its first stream. */
export function homeStream(streams: StreamHealth[], house: number | undefined): StreamHealth | undefined {
  const mine = streams.filter((s) => s.house_id === house)
  return mine.find((s) => s.kind === 'auctions') ?? mine[0] ?? streams[0]
}

/** What changes when a snapshot has been processed: the newest `processed_at` of the
 * streams whose flows are done. */
export function processedMark(streams: StreamHealth[]): string | null {
  let mark: string | null = null
  for (const s of streams) if (s.flows_done !== false && s.processed_at && (mark == null || s.processed_at > mark)) mark = s.processed_at
  return mark
}

/** How often to ask for the health: every 20 s from two minutes before the expected
 * snapshot until 15 minutes after it, every minute otherwise. */
export function healthInterval(nextExpected: string | undefined, now: number): number {
  if (!nextExpected) return 60_000
  const late = (now - new Date(nextExpected).getTime()) / 60_000
  return late > -2 && late < 15 ? 20_000 : 60_000
}

// Queries a new snapshot does not change.
const KEEP = new Set(['session', 'health', 'settings', 'help-values', 'onboarding', 'tooltip', 'search'])

/** The health with the live clock, for the top bar. Mount once (the layout): when the
 * processed mark moves, every market-derived query of the open page is refetched. */
export function useLiveData() {
  const qc = useQueryClient()
  const home = useSettings().data?.settings.home_house
  const health = useQuery({
    queryKey: ['health'],
    queryFn: fetchHealth,
    refetchInterval: (q) => healthInterval(homeStream(q.state.data?.streams ?? [], home)?.next_expected_ts, serverTime()),
  })
  const streams = health.data?.streams
  const mark = streams ? processedMark(streams) : null
  const seen = useRef<string | null>(null)
  useEffect(() => {
    if (mark == null) return
    if (seen.current != null && mark > seen.current)
      void qc.invalidateQueries({ predicate: (q) => !KEEP.has(String(q.queryKey[0])) })
    seen.current = mark
  }, [mark, qc])
  return { stream: streams ? homeStream(streams, home) : undefined, house: home, pending: health.isPending }
}
