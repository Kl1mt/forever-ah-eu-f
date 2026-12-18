import { useCallback, useMemo, useState } from 'react'

// The Dashboard's ticked actions (spec 09 section 2a): which rows of today's plan the user
// has logged. Kept in the browser per user and realm day; the trade itself is in the
// ledger, this only remembers the tick so "2 of 7 done" survives a reload.

const KEY = 'fah.done.v1'

/** Today's realm day (`YYYY-MM-DD`, Europe/Paris). */
export function realmDay(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now)
}

interface Stored {
  user: number
  day: string
  keys: string[]
}

/** The stored ticks of `user` for `day`; ticks of another day or user are dropped. */
export function readDone(raw: string | null, user: number, day: string): string[] {
  if (!raw) return []
  try {
    const v = JSON.parse(raw) as Partial<Stored>
    if (v.user !== user || v.day !== day || !Array.isArray(v.keys)) return []
    return v.keys.filter((k): k is string => typeof k === 'string')
  } catch {
    return []
  }
}

/** Done and total of the "to do" figure: a ticked row counts even after the plan dropped
 * it (a bought row leaves the buy list), so the total is the rows shown plus those. */
export function todoCount(rowKeys: readonly string[], done: readonly string[]): { done: number; total: number } {
  const shown = new Set(rowKeys)
  return { done: done.length, total: shown.size + done.filter((k) => !shown.has(k)).length }
}

export function useDone(user: number | undefined) {
  const day = realmDay()
  // the ticks live in localStorage; `version` re-reads them after a write
  const [version, setVersion] = useState(0)
  const keys = useMemo(
    () => (user == null ? [] : readDone(localStorage.getItem(KEY), user, day)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [user, day, version],
  )
  const set = useCallback(
    (key: string, on: boolean) => {
      if (user == null) return
      const old = readDone(localStorage.getItem(KEY), user, day)
      const next = on ? (old.includes(key) ? old : [...old, key]) : old.filter((k) => k !== key)
      localStorage.setItem(KEY, JSON.stringify({ user, day, keys: next } satisfies Stored))
      setVersion((v) => v + 1)
    },
    [user, day],
  )
  return { keys, has: (key: string) => keys.includes(key), set }
}
