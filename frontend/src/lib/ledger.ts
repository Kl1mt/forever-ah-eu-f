// Pure helpers of the trade form and the Inventory page (P10). Money stays integer copper.
import type { Advice, AdviceOption, AdviceOptionName, Strategy, Trade, TradeInput, TradeSide } from '@/lib/api'
import { realmDay } from '@/lib/done'
import { formatGold, goldError, parseGold } from '@/lib/format'

/** What the form holds: typed text, parsed on submit. */
export interface TradeFormState {
  sku_id: number | null
  side: TradeSide
  house_id: number
  to_house: number | null
  qty: string
  /** `unit`: the price is per unit; `total`: for all units. */
  price_mode: 'unit' | 'total'
  price: string
  /** Sales only; empty: the API computes the house's cut. */
  cut: string
  /** `datetime-local` value in the browser's time zone; empty: now. */
  when: string
  /**
   * Edit only: the text the time field starts with for the stored time. The field shows
   * minutes, the trade has seconds. While `when` still equals this text (or is empty) no
   * time is sent, and the API keeps the trade's time as stored.
   */
  when_stored?: string | null
  strategy: Strategy | ''
  note: string
  opp_id: number | null
  /** "I bought this" on a route: move the units to the sell house. */
  move_to: number | null
}

/** Sides whose money is entered (a move is at cost, a craft through "crafted k"). */
export function needsMoney(side: TradeSide): boolean {
  return side !== 'move' && side !== 'craft_in'
}

/** `2026-12-16T14:05` in the browser's time zone, for a `datetime-local` input. */
export function toLocalInput(iso: string | Date): string {
  const d = typeof iso === 'string' ? new Date(iso) : iso
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/**
 * The request body for POST/PUT /api/trades, or the first error in words. Quantity is a
 * whole number (negative only for an adjustment that removes units); the price is typed
 * gold (`12.5`, `12g 34s`) parsed to copper without floats. A price or a cut with a
 * decimal comma (`12,5`) is an error that says to use a point.
 */
export function tradeBody(f: TradeFormState): { body: TradeInput } | { error: string } {
  if (f.sku_id == null) return { error: 'Pick an item' }
  if (!/^-?\d+$/.test(f.qty.trim())) return { error: 'Quantity must be a whole number' }
  const qty = Number(f.qty.trim())
  if (qty === 0 || (qty < 0 && f.side !== 'adjust')) return { error: 'Quantity must be above 0 (negative only for an adjustment)' }
  const body: TradeInput = { side: f.side, house_id: f.house_id, sku_id: f.sku_id, qty }
  if (needsMoney(f.side)) {
    const copper = f.price.trim() === '' && f.side === 'adjust' && qty < 0 ? 0 : parseGold(f.price)
    if (copper == null) return { error: goldError(f.price, 'Enter a price, e.g. 12.5 or 12g 50s') }
    if (f.price_mode === 'unit') body.unit_price = copper
    else body.total = copper
    if (f.side === 'sell' && f.cut.trim() !== '') {
      const cut = parseGold(f.cut)
      if (cut == null) return { error: goldError(f.cut, 'The cut must be a gold amount or empty') }
      body.cut = cut
    }
  }
  if (f.side === 'move') {
    if (f.to_house == null || f.to_house === f.house_id) return { error: 'Pick the house the units move to' }
    body.to_house = f.to_house
  }
  if (f.when.trim() !== '' && f.when !== f.when_stored) {
    const d = new Date(f.when)
    if (Number.isNaN(d.getTime())) return { error: 'Enter a valid time' }
    body.ts = d.toISOString()
  }
  if (f.strategy) body.strategy = f.strategy
  if (f.note.trim()) body.note = f.note.trim()
  if (f.opp_id != null) body.opp_id = f.opp_id
  if (f.move_to != null && f.side === 'buy') body.move_to = f.move_to
  return { body }
}

/**
 * The cut field when a trade is edited. A cut the API computed stays empty, so the edit
 * sends none and the API computes it again from the new price, quantity and house; a cut
 * the user typed is shown and sent back.
 */
export function editCut(t: Pick<Trade, 'side' | 'cut' | 'cut_computed'>): string {
  return t.side === 'sell' && !t.cut_computed ? formatGold(t.cut) : ''
}

export const ADVICE_LABEL: Record<AdviceOptionName, string> = {
  now: 'Sell now',
  fair: 'List at fair value',
  peak: 'Wait for the peak',
  vendor: 'Vendor it',
}

/** The advice in two or three words for a table cell; null without advice. */
export function adviceLabel(a: Advice | null | undefined): string | null {
  if (!a?.option) return null
  return ADVICE_LABEL[a.option.name]
}

/**
 * The "Days" cell of an advice option: "now" for the vendor, and a dash when the advisor
 * made no sale plan (`q` is null: the item has no sales rate), since it then promises no
 * number of days.
 */
export function optionDays(o: Pick<AdviceOption, 'name' | 'q' | 'expected_days'>): string {
  if (o.name === 'vendor') return 'now'
  return o.q == null ? '–' : o.expected_days.toFixed(1)
}

/**
 * How much of a value total of the Inventory page is a price. Positions without a price
 * count at their cost (`atCost`, of a cost basis of `costBasis`): `none` when every
 * position does, so the page shows no number (insufficient data means no number), `part`
 * when some do, so the page says how much of the number is only the cost.
 */
export function valuedPart(atCost: number | null | undefined, costBasis: number | null | undefined): 'all' | 'part' | 'none' {
  if (!atCost || atCost <= 0) return 'all'
  return costBasis != null && atCost >= costBasis ? 'none' : 'part'
}

/**
 * The warning of the CSV check when rows of the file are already in the ledger (same
 * time, house, item, type, quantity and total); null when none is. Import appends every
 * row, so a file imported twice doubles its trades: the page says so before the import.
 */
export function importDuplicates(valid: number, duplicates: number | null | undefined): string | null {
  if (!duplicates || duplicates <= 0) return null
  const one = duplicates === 1
  const which = duplicates >= valid ? (one ? 'This row is' : `All ${valid} rows are`) : `${duplicates} of the ${valid} rows ${one ? 'is' : 'are'}`
  return `${which} already in your ledger (same time, house, item, type, quantity and total). Import adds ${one ? 'it' : 'them'} a second time.`
}

/** Days since an ISO time, at least 0. */
export function daysSince(iso: string | null | undefined, now: number = Date.now()): number | null {
  if (!iso) return null
  return Math.max(0, (now - new Date(iso).getTime()) / 86_400_000)
}

/** The realm day `n` days before `today` (`YYYY-MM-DD`), for the profit ranges. */
export function daysBefore(today: string, n: number): string {
  const d = new Date(`${today}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() - n)
  return d.toISOString().slice(0, 10)
}

/**
 * The first day of "the last `days` realm days", today included: the `from` of a profit
 * range. The API bins profit by realm day (Europe/Paris) and ends the range on the
 * realm's today, so the start is counted from the realm's today too, not from the
 * browser's or the UTC date (which is a day behind just after midnight realm time).
 */
export function rangeStart(days: number, now: Date = new Date()): string {
  return daysBefore(realmDay(now), days - 1)
}
