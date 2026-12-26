// Pure helpers for the Crafting pages (P09, spec 08 section 5).
import type { CraftCooldown, CraftingRow, CraftPart, CraftStop } from '@/lib/api'
import { formatInt, formatTime } from '@/lib/format'
import { flagLabel } from '@/lib/opportunities'

export const STOP_LABEL: Record<CraftStop, string> = {
  incomplete: 'the reagents on sale run out',
  market_share: 'more would flood the market (20% of two days of sales)',
  unprofitable: 'the first craft loses money',
  no_added_profit: 'one more craft would add no profit',
  no_market: 'the product has no market (no fair value or under one sold a day)',
  cooldown: 'the cooldown allows no more crafts in two days (one per character with the profession, plus one per full cooldown)',
  max_crafts: 'the calculation goes no further (1,000 crafts at most)',
}

export const SOURCE_LABEL: Record<'ah' | 'vendor' | 'craft', string> = {
  ah: 'Auction house',
  vendor: 'Vendor',
  craft: 'Craft it',
}

/** A cooldown in seconds as `3 d 20 h`, `20 h`, `45 min`. */
export function formatCooldown(seconds: number | null | undefined): string {
  if (!seconds) return '–'
  const m = Math.round(seconds / 60)
  const d = Math.floor(m / 1440)
  const h = Math.floor((m % 1440) / 60)
  const min = m % 60
  const parts = [d ? `${d} d` : '', h ? `${h} h` : '', min && !d ? `${min} min` : ''].filter(Boolean)
  return parts.join(' ') || '–'
}

/** The yield as the game shows it: `1`, `5`, `1–4`. */
export function formatYield(min: number, max: number): string {
  return min === max ? String(min) : `${min}–${max}`
}

export interface MakeOrBuy {
  /** Every available source, cheapest first. */
  options: { source: 'ah' | 'vendor' | 'craft'; cost: number }[]
  /** What the cheapest source saves over the next one; null with a single source. */
  saving: number | null
}

/** The make-or-buy comparison of one reagent line: its sources by cost. */
export function makeOrBuy(part: CraftPart): MakeOrBuy {
  const order = { vendor: 0, ah: 1, craft: 2 } as const
  const options = (Object.entries(part.options) as ['ah' | 'vendor' | 'craft', number][])
    .map(([source, cost]) => ({ source, cost }))
    .sort((a, b) => a.cost - b.cost || order[a.source] - order[b.source])
  return { options, saving: options.length > 1 ? options[1].cost - options[0].cost : null }
}

/** Crafts it takes for the recipe item to pay for itself (spec 08 section 5). */
export function paybackText(crafts: number | null): string {
  if (crafts == null) return 'never at today’s prices (a craft makes no profit)'
  return `${crafts.toLocaleString('en-US')} craft${crafts === 1 ? '' : 's'}`
}

/** The required-skill note (spec 08 section 2b): null when the skill is unknown. */
export function skillText(required: number | null, able: boolean | null): string | null {
  if (required == null) return null
  if (able === false) return `needs ${required}, yours is lower`
  return `skill ${required}`
}

/** Who waits for a cooldown and until when. */
export function waitingText(c: CraftCooldown): string {
  const what = c.shared ? 'The big transmutes are' : `${c.recipe ?? 'The recipe'} is`
  const until = `until ${formatTime(c.ready_at)}`
  if (c.waiting < c.characters)
    return `${what} on cooldown for ${formatInt(c.waiting)} of ${formatInt(c.characters)} characters, the next one is ready at ${formatTime(c.ready_at)}`
  return `${what} on cooldown ${until}${c.characters > 1 ? `, when the first of ${formatInt(c.characters)} characters is ready` : ''}`
}

/** The length of a cooldown, and that the big transmutes share theirs. */
export function cooldownTitle(r: Pick<CraftingRow, 'cooldown_s' | 'flags'>): string {
  const own = `Cooldown ${formatCooldown(r.cooldown_s)}`
  return r.flags?.includes('shared_cooldown') ? `${own}. ${flagLabel('shared_cooldown')}` : own
}
