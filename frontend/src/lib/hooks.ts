import { useEffect, useState, useSyncExternalStore } from 'react'

// The server's clock minus this browser's, in ms; 0 until the first health answer. Every
// age on screen compares a timestamp of the API with "now". With the browser's own clock,
// one that runs behind shows fresh data as "in 3 min old", and one that is half an hour
// off moves the 75-minute freshness limit by half an hour in either direction.
let serverAhead = 0
const clockListeners = new Set<() => void>()

/**
 * Take the API's `now` (`GET /api/health`), read at `at` on the browser's clock. The
 * answer's travel time, well under a second, is the error left; a difference of less than
 * a second to the offset in use is not taken, so the pages do not redraw at every poll.
 */
export function syncClock(serverNow: string, at: number = Date.now()): void {
  const t = Date.parse(serverNow)
  if (Number.isNaN(t) || Math.abs(t - at - serverAhead) < 1000) return
  serverAhead = t - at
  for (const fn of clockListeners) fn()
}

/** The time on the server's clock, in ms. */
export function serverTime(at: number = Date.now()): number {
  return at + serverAhead
}

function onClock(fn: () => void): () => void {
  clockListeners.add(fn)
  return () => clockListeners.delete(fn)
}

/** Current time in ms on the server's clock (see `syncClock`), refreshed every `ms`
 * (default 30 s) so ages tick. */
export function useNow(ms = 30_000): number {
  const [now, setNow] = useState(() => Date.now())
  const ahead = useSyncExternalStore(onClock, () => serverAhead)
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), ms)
    return () => window.clearInterval(id)
  }, [ms])
  return now + ahead
}

/** `value` once it has stayed the same for `ms`: a search box asks the API when the
 * typing pauses, not on every key press. The first value is returned at once. */
export function useDebounced<T>(value: T, ms: number): T {
  const [held, setHeld] = useState(value)
  useEffect(() => {
    const id = window.setTimeout(() => setHeld(value), ms)
    return () => window.clearTimeout(id)
  }, [value, ms])
  return held
}
