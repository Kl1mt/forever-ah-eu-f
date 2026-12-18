import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'

// Motion (spec 09 section 2a): 150 to 300 ms, nothing loops, nothing delays a click. The
// switch is `prefers-reduced-motion: reduce`: index.css turns every CSS transition and
// animation off under it, and this module answers the same question for what CSS cannot
// reach (the chart's draw-in, view transitions). No other file asks the media query.

const QUERY = '(prefers-reduced-motion: reduce)'

export function reducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia(QUERY).matches
}

/** `reducedMotion()` as state: it follows a change of the system setting. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(reducedMotion)
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia(QUERY)
    const on = () => setReduced(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return reduced
}

/** A counter that goes up each time `value` changes after the first render: the key that
 * drives a one-shot CSS animation (`Tick`, `useFlash`). A value that arrives after
 * `undefined` or `null` (the first load) does not count. */
export function useChangeCount(value: unknown): number {
  const [count, setCount] = useState(0)
  const prev = useRef(value)
  useEffect(() => {
    if (Object.is(prev.current, value)) return
    const had = prev.current != null
    prev.current = value
    if (had && value != null) setCount((c) => c + 1)
  }, [value])
  return count
}

/** The class that plays a one-shot animation for change number `n`: nothing before the
 * first change, then two names in turn, so each change restarts it without a remount. */
export function oneShot(n: number, a: string, b: string): string {
  return n === 0 ? '' : n % 2 === 1 ? a : b
}

/** Class for a row that flashes once when `value` changes (a new snapshot changed it):
 * `<tr className={useFlash(row.price)}>`. */
export function useFlash(value: unknown): string {
  return oneShot(useChangeCount(value), 'animate-flash', 'animate-flash-b')
}

/** Run a state change inside the browser's view transition (a cross-fade of the page),
 * where it exists and motion is allowed; otherwise just run it. */
export function withViewTransition(update: () => void): void {
  const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown }
  if (reducedMotion() || typeof doc.startViewTransition !== 'function') update()
  else doc.startViewTransition(() => flushSync(update))
}
