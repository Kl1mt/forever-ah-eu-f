import { useCallback, useMemo, useState } from 'react'
import type { Opportunity } from '@/lib/api'

// The Dashboard's ticked actions (spec 09 section 2a): which rows of today's plan the user
// has logged. Kept in the browser per user and realm day; the trade itself is in the
// ledger, this only remembers the tick so "2 of 7 done" survives a reload. A buy's tick
// is for one offer of the plan, not for the item all day (`buyKey`).

const KEY = 'fah.done.v1'

/** Today's realm day (`YYYY-MM-DD`, Europe/Paris). */
export function realmDay(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now)
}

/**
 * The tick key of a buy row of the plan: the house, the item and the snapshot the row was
 * planned from. These are the three the API matches a logged purchase to its row by (spec
 * 07 section 6), so the tick belongs to that offer: it stays while the plan shows the row
 * the user bought from, and when a later snapshot makes the plan offer the item again,
 * that new row has another key and is open (the user's answer Q12). The old tick still
 * counts as done (`todoCount`). Sell rows keep one key per realm day.
 */
export function buyKey(o: { buy_house: number; sku_id: number; snapshot_ts: string }): string {
  return `buy:${o.buy_house}:${o.sku_id}@${o.snapshot_ts}`
}

/**
 * The tick key of a craft row. One without a cooldown keeps its key for the realm day, and has its
 * tick when all of the row was logged. With a cooldown the tick belongs to the offer, as a buy's
 * does: the API leaves out what was logged, so a row that is still there, or there again, is a cast
 * that is still to do (`validTicks`).
 */
export function craftKey(o: Pick<Opportunity, 'buy_house' | 'recipe_id' | 'sku_id' | 'cooldown'>): string {
  const key = `craft:${o.buy_house}:${o.recipe_id ?? o.sku_id}`
  return o.cooldown ? `${key}@${o.cooldown.cast_at ?? ''}:${o.cooldown.waiting}` : key
}

/**
 * The ticks that count. A craft with a cooldown that is in the plan is always still to do, so a
 * stored tick for its row is of a craft that was deleted since: logged by mistake, and the plan
 * offers it again under the same key.
 */
export function validTicks(keys: readonly string[], crafts: readonly Parameters<typeof craftKey>[0][]): string[] {
  const open = new Set(crafts.filter((o) => o.cooldown).map(craftKey))
  return keys.filter((k) => !open.has(k))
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

/** So many sales a day are "to do" at most, and the sell list shows as many rows before "Show
 * all": after an import of the whole stock every kind of goods in the bags is a position. */
export const SALES_A_DAY = 10

/** The sales still to do today: the best open rows, less those that were ticked. */
export function salesToDo(sellKeys: readonly string[], done: readonly string[]): string[] {
  const left = SALES_A_DAY - done.filter((k) => k.startsWith('sell:')).length
  return sellKeys.filter((k) => !done.includes(k)).slice(0, Math.max(0, left))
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
  return { keys, set }
}
