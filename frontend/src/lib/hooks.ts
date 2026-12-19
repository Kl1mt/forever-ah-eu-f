import { useEffect, useState } from 'react'

/** Current time in ms, refreshed every `ms` (default 30 s) so ages tick. */
export function useNow(ms = 30_000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), ms)
    return () => window.clearInterval(id)
  }, [ms])
  return now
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
