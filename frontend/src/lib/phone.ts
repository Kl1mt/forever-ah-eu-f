// Spec 09 section 2a: the phone breakpoint is 760 px. CSS does the layout; this is for
// what CSS cannot decide (which columns a table starts with, a filter sheet).
import { useEffect, useState } from 'react'

const QUERY = '(max-width: 760px)'

function matches(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia(QUERY).matches
}

/** Phone width when the app loaded (for defaults that must not jump on a resize). */
export const PHONE = matches()

/** Phone width now; follows a resize or a turn of the phone. */
export function usePhone(): boolean {
  const [phone, setPhone] = useState(matches)
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia(QUERY)
    const on = () => setPhone(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return phone
}
