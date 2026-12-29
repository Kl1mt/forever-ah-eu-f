// Pure helpers for the Flips page, the dashboard plan and the Item page (P08, spec 07).
import { HOUSE_NAMES, type Opportunity, type ShoppingLine, type Strategy, type TrackRecord } from '@/lib/api'
import { formatGold, formatInt, formatPct, goldParts } from '@/lib/format'

export const STRATEGY_LABEL: Record<Strategy, string> = {
  dip: 'Dip buy',
  route: 'Cross-house',
  vendor: 'Vendor flip',
  cycle: 'Cycle trade',
  craft: 'Crafting',
}

/** The tabs of the Flips page. */
export const STRATEGY_TABS: Strategy[] = ['dip', 'route', 'vendor', 'cycle', 'craft']

export const STRATEGY_HELP: Record<Strategy, string> = {
  dip: 'Bought below its fair value on your house, resold there when the price recovers.',
  route: 'Bought on one house and resold on another: you need a character on both sides.',
  vendor: 'Listed below what a vendor pays: buy and sell to any vendor at once.',
  cycle: 'Bought in the cheap hours of its daily or weekly cycle, resold in the dear hours.',
  craft: 'Bought as reagents, crafted and sold.',
}

export const FLAG_LABEL: Record<string, string> = {
  deposit_unknown: 'Deposit unknown (no vendor price): the expected loss on an unsold listing is a guess.',
  recent_price:
    'The market price now or over the last 24 hours is under the 7-day fair value: the plan resells at the lowest of them.',
  check_tooltip: 'Random-suffix item: check the vendor price in its tooltip before buying.',
  no_market: 'No market for the product (no fair value or under one sold a day): cost only.',
  incomplete: 'Not every reagent can be bought: the books hold too few and no vendor or recipe supplies it.',
  cooldown: 'The recipe has a cooldown: at most one craft for each character who can make it and does not wait after a logged craft.',
  shared_cooldown: 'The big transmutes share one cooldown (Arcanite, Legionite and the essences): this one blocks the others until it is over.',
  vendor_sold: 'Vendors sell the product without limit: it is recommended only at a price below theirs.',
  zero_qty_reagent: 'The game lists a reagent with quantity 0; it is not counted as a cost.',
  cap_below_one_craft: 'One craft makes more units than the market takes in two days.',
}

export function flagLabel(flag: string): string {
  return FLAG_LABEL[flag] ?? flag.replace(/_/g, ' ')
}

/** Listing duration in minutes as the game names it (2, 8 or 24 hours). */
export function durationLabel(minutes: number | null | undefined): string {
  if (minutes == null) return '–'
  return minutes % 60 === 0 ? `${minutes / 60} h` : `${minutes} min`
}

export function houseName(house: number): string {
  return HOUSE_NAMES[house] ?? String(house)
}

export function itemLabel(o: Pick<Opportunity, 'name' | 'item_id' | 'suffix_name'>): string {
  return `${o.name ?? `item ${o.item_id}`}${o.suffix_name ? ` ${o.suffix_name}` : ''}`
}

interface ListLine {
  /** Which item the line buys: lines are merged by this, never by the name (two rolls of
   * "Bracers of the Bear" read the same and have their own limits). A reagent is a plain
   * item; a flip of a plain item is the same thing to buy. */
  key: string
  label: string
  qty: number
  price: number
}

function shopLines(shop: ShoppingLine[]): { ah: ListLine[]; vendor: ListLine[] } {
  const line = (s: ShoppingLine): ListLine => ({
    key: `item:${s.item_id}`,
    label: s.name ?? `item ${s.item_id}`,
    qty: stillToBuy(s),
    price: s.limit ?? (s.qty ? Math.round(s.cost / s.qty) : 0),
  })
  const from = (source: ShoppingLine['source']) => shop.filter((s) => s.source === source && stillToBuy(s) > 0).map(line)
  return { ah: from('ah'), vendor: from('vendor') }
}

/** The units of a shopping line that the user does not hold yet; all of them where the stock is not known. */
export function stillToBuy(s: ShoppingLine): number {
  return s.missing ?? s.qty
}

/** What a row buys: the item itself, or for a craft the reagents of its shopping list that are still missing. */
function purchases(o: Opportunity): { ah: ListLine[]; vendor: ListLine[] } {
  const shop = o.strategy === 'craft' ? o.details.shopping : undefined
  if (!shop) return { ah: [{ key: o.bonus_key ? `sku:${o.sku_id}` : `item:${o.item_id}`, label: itemLabel(o), qty: o.qty, price: o.max_buy_price }], vendor: [] }
  return shopLines(shop)
}

function listText(all: { ah: ListLine[]; vendor: ListLine[] }[]): string {
  const text = (l: ListLine) => `${l.label}; ${l.qty}; ${formatGold(l.price)}`
  const ah = merge(all.flatMap((p) => p.ah)).map(text)
  const vendor = merge(all.flatMap((p) => p.vendor)).map(text)
  return [...ah, ...(vendor.length ? [...(ah.length ? [''] : []), '# Vendor', ...vendor] : [])].join('\n')
}

/** One recipe's shopping list as copied from the recipe page (same format). */
export function shoppingText(shop: ShoppingLine[]): string {
  return listText([shopLines(shop)])
}

/** The same item twice (two crafts sharing a reagent) becomes one line: quantities add,
 * the limit is the higher one. Two different items stay two lines, also when they have
 * the same name. */
function merge(lines: ListLine[]): ListLine[] {
  const out = new Map<string, ListLine>()
  for (const l of lines) {
    const had = out.get(l.key)
    out.set(l.key, had ? { ...had, qty: had.qty + l.qty, price: Math.max(had.price, l.price) } : { ...l })
  }
  return [...out.values()]
}

/**
 * "Copy shopping list": one line per item, `Item name; quantity; max price`. A craft row
 * contributes the auction-house reagents of its shopping list that the user does not hold
 * yet; its vendor reagents follow a `# Vendor` line. When there is something to buy on more
 * than one house, each house's lines follow a `# House` line, so a list never mixes the
 * auction houses it is bought on.
 */
export function shoppingList(rows: Opportunity[]): string {
  const texts = [...new Set(rows.map((o) => o.buy_house))]
    .map((h) => ({ house: h, text: listText(rows.filter((o) => o.buy_house === h).map(purchases)) }))
    .filter((t) => t.text)
  if (texts.length <= 1) return texts[0]?.text ?? ''
  return texts.map((t) => `# ${houseName(t.house)}\n${t.text}`).join('\n\n')
}

/** What the rows buy on one auction house, as text for TSM. */
export interface TsmList {
  house: number
  /** Empty when only gear with a suffix is to be bought there. */
  text: string
  /** Items that are not in the text: gear with a suffix. */
  leftOut: number
}

/** A price as TSM reads it: `1g20s`, without the parts that are zero. */
function tsmPrice(copper: number): string {
  const p = goldParts(copper)
  return `${p.gold ? `${p.gold}g` : ''}${p.silver ? `${p.silver}s` : ''}${p.copper ? `${p.copper}c` : ''}`
}

/**
 * "Copy for TSM" (spec 13 section 10): the auction-house lines of the shopping list for the
 * search box of TSM's Shopping tab, one text per house, because a character buys on the one
 * it stands at. Each entry is `i:<item>/<highest price of one>/x<units>`. TSM refuses the
 * whole text when it cannot read one part, so nothing else is in it, not even a space. Gear
 * with a suffix has the item number of every other suffix too, so it is counted instead.
 */
export function tsmLists(rows: Opportunity[]): TsmList[] {
  const houses = [...new Set(rows.map((o) => o.buy_house))].sort((a, b) => a - b)
  return houses.flatMap((house) => {
    const lines = merge(rows.filter((o) => o.buy_house === house).flatMap((o) => purchases(o).ah))
    if (lines.length === 0) return []
    const items = lines.filter((l) => l.key.startsWith('item:'))
    const text = items.map((l) => `${l.key.replace('item:', 'i:')}/${tsmPrice(l.price)}/x${l.qty}`).join(';')
    return [{ house, text, leftOut: lines.length - items.length }]
  })
}

/** Days to sell in words: hours under a day. Vendor flips sell at once. */
export function formatDaysToSell(days: number | null | undefined): string {
  if (days == null) return '–'
  if (days === 0) return 'at once'
  if (days < 1) return `${Math.max(1, Math.round(days * 24))} h`
  return `${days.toFixed(1)} d`
}

/** Sum of a copper column (integers stay integers). */
export function sumCopper(rows: Opportunity[], key: 'buy_cost' | 'exp_profit' | 'cons_profit'): number {
  return rows.reduce((s, o) => s + o[key], 0)
}

// -- new since the last visit -----------------------------------------------------------

const VISIT_KEY = 'fah.flips.visit'
/** A visit goes on while the list was on screen within this time; after a longer break
 * the next look starts a new one. */
export const VISIT_GAP_MS = 30 * 60_000

/** `before`: when the visit before the current one last had the list on screen (null on
 * the first visit); `seen`: when the current one last had. */
export interface Visit {
  before: number | null
  seen: number
}

/** The visit after the list is seen at `now`. Rows first seen after `before` are new: a
 * reload or an open tab keeps the marks, and a tab left open for a day does not keep
 * yesterday's. */
export function nextVisit(v: Visit | null, now: number): Visit {
  if (v == null) return { before: null, seen: now }
  return now - v.seen > VISIT_GAP_MS ? { before: v.seen, seen: now } : { before: v.before, seen: now }
}

/** When this browser last had the recommendations on screen before this visit (ms), or
 * null on the first one. Kept in `localStorage`, so every tab shares it. */
export function lastVisit(now: number = Date.now()): number | null {
  try {
    let held: Visit | null = null
    const raw = localStorage.getItem(VISIT_KEY)
    if (raw) {
      const v = JSON.parse(raw) as Partial<Visit> | null
      if (v && typeof v.seen === 'number') held = { before: typeof v.before === 'number' ? v.before : null, seen: v.seen }
    }
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return held?.before ?? null
    const next = nextVisit(held, now)
    localStorage.setItem(VISIT_KEY, JSON.stringify(next))
    return next.before
  } catch {
    return null // storage switched off: the newest run's rows are the new ones
  }
}

/** When the recommendation first appeared (ms); every hourly run replaces the row. */
export function firstSeen(o: Pick<Opportunity, 'first_seen' | 'generated_at'>): number {
  return Date.parse(o.first_seen ?? o.generated_at)
}

/** New: it appeared after the visit before this one. Without an earlier visit: it came
 * with the newest run. */
export function isNew(o: Pick<Opportunity, 'first_seen' | 'generated_at'>, before: number | null): boolean {
  const t = firstSeen(o)
  return before != null ? t > before : t >= Date.parse(o.generated_at)
}

/** The backtest's record of a plan's strategy and tier in one sentence, null without one.
 * Under 30 finished or late trades their number only: a share of so few says nothing. */
export function trackText(t: TrackRecord | null | undefined): string | null {
  if (!t) return null
  const n = t.closed + t.overdue
  const early = t.preliminary ? ` (preliminary, ${Math.floor(t.days)} days)` : ''
  if (!t.enough) {
    const few = n === 0 ? 'no such trade finished yet' : `only ${formatInt(n)} such ${n === 1 ? 'trade' : 'trades'} finished${t.overdue > 0 ? ' or never sold in time' : ''}, too few to judge`
    return `In the backtest: ${few}${early}`
  }
  const late = t.overdue > 0 ? `, ${formatInt(t.overdue)} never sold in time` : ''
  return `In the backtest: ${formatPct(t.hits / n, 0)} of ${formatInt(n)} such trades made money${late}${early}`
}

/** What stands behind that sentence. The late trades are in its number already, so only
 * the other unsold ones are named here. */
export function trackNote(t: TrackRecord): string {
  return `The same strategy and tier for your risk profile, replayed on the recorded market. ${formatInt(t.open - t.overdue)} more were still unsold at the end. See the Model page.`
}
