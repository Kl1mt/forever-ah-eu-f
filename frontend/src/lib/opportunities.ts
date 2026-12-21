// Pure helpers for the Flips page, the dashboard plan and the Item page (P08, spec 07).
import { HOUSE_NAMES, type Opportunity, type ShoppingLine, type Strategy } from '@/lib/api'
import { formatGold } from '@/lib/format'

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
    'The price of the last 24 hours is under the 7-day fair value: the plan resells at the lower one.',
  check_tooltip: 'Random-suffix item: check the vendor price in its tooltip before buying.',
  no_market: 'No market for the product (no fair value or under one sold a day): cost only.',
  incomplete: 'Not every reagent can be bought: the books hold too few and no vendor or recipe supplies it.',
  cooldown: 'The recipe has a cooldown: one craft per cooldown, whatever the quantity says.',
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
    qty: s.qty,
    price: s.limit ?? (s.qty ? Math.round(s.cost / s.qty) : 0),
  })
  return { ah: shop.filter((s) => s.source === 'ah').map(line), vendor: shop.filter((s) => s.source === 'vendor').map(line) }
}

/** What a row buys: the item itself, or for a craft the reagents of its shopping list. */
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
 * contributes the auction-house reagents of its shopping list; its vendor reagents follow
 * a `# Vendor` line. When the rows buy on more than one house, each house's lines follow a
 * `# House` line, so a list never mixes the auction houses it is bought on.
 */
export function shoppingList(rows: Opportunity[]): string {
  const block = (rs: Opportunity[]) => listText(rs.map(purchases))
  const houses = [...new Set(rows.map((o) => o.buy_house))]
  if (houses.length <= 1) return block(rows)
  return houses.map((h) => `# ${houseName(h)}\n${block(rows.filter((o) => o.buy_house === h))}`).join('\n\n')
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
let visitBefore: number | null | undefined

/** When this browser opened the recommendations before this visit (ms), or null on the
 * first one. A visit is a tab's session: a reload keeps the marks, so the time before is
 * held in `sessionStorage` and the newest visit in `localStorage`. */
export function lastVisit(now: number = Date.now()): number | null {
  if (visitBefore !== undefined) return visitBefore
  try {
    const held = sessionStorage.getItem(VISIT_KEY)
    if (held != null) {
      visitBefore = held === '' ? null : Number(held)
    } else {
      const stored = Number(localStorage.getItem(VISIT_KEY))
      visitBefore = Number.isFinite(stored) && stored > 0 ? stored : null
      sessionStorage.setItem(VISIT_KEY, visitBefore == null ? '' : String(visitBefore))
    }
    localStorage.setItem(VISIT_KEY, String(now))
  } catch {
    visitBefore = null // storage switched off: the newest run's rows are the new ones
  }
  return visitBefore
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
