// Pure helpers for the Flips page, the dashboard plan and the Item page (P08, spec 07).
import { HOUSE_NAMES, type Opportunity, type Strategy } from '@/lib/api'
import { formatGold } from '@/lib/format'

export const STRATEGY_LABEL: Record<Strategy, string> = {
  dip: 'Dip buy',
  route: 'Cross-house',
  vendor: 'Vendor flip',
  cycle: 'Cycle trade',
  craft: 'Crafting',
}

/** The tabs of the Flips page; crafting arrives with P09. */
export const STRATEGY_TABS: Strategy[] = ['dip', 'route', 'vendor', 'cycle']

export const STRATEGY_HELP: Record<Strategy, string> = {
  dip: 'Bought below its fair value on your house, resold there when the price recovers.',
  route: 'Bought on one house and resold on another: you need a character on both sides.',
  vendor: 'Listed below what a vendor pays: buy and sell to any vendor at once.',
  cycle: 'Bought in the cheap hours of its daily or weekly cycle, resold in the dear hours.',
  craft: 'Bought as reagents, crafted and sold.',
}

export const FLAG_LABEL: Record<string, string> = {
  deposit_unknown: 'Deposit unknown (no vendor price): the expected loss on an unsold listing is a guess.',
  check_tooltip: 'Random-suffix item: check the vendor price in its tooltip before buying.',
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

/**
 * "Copy shopping list": one line per opportunity, `Item name; quantity; max price`.
 * When the rows buy on more than one house, each house's lines follow a `# House` line,
 * so a list never mixes the auction houses it is bought on.
 */
export function shoppingList(rows: Opportunity[]): string {
  const line = (o: Opportunity) => `${itemLabel(o)}; ${o.qty}; ${formatGold(o.max_buy_price)}`
  const houses = [...new Set(rows.map((o) => o.buy_house))]
  if (houses.length <= 1) return rows.map(line).join('\n')
  return houses
    .map((h) => [`# ${houseName(h)}`, ...rows.filter((o) => o.buy_house === h).map(line)].join('\n'))
    .join('\n\n')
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
