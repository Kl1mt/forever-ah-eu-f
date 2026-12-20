// Pure helpers for the Alerts page, the rule dialog and the Dashboard (P11, spec 09 section 4).
import { HOUSE_NAMES, type AlertEvent, type AlertKind, type AlertParams, type AlertRule, type BuiltinKind, type EventKind, type PriceField, type Strategy } from '@/lib/api'
import { formatGold, goldError, parseGold } from '@/lib/format'
import { STRATEGY_LABEL } from '@/lib/opportunities'

export const KIND_LABEL: Record<AlertKind, string> = {
  price_below: 'Price below',
  price_above: 'Price above',
  z_below: 'Cheap for its history (z below)',
  opportunity: 'New opportunity',
  position: 'Position',
}

export const BUILTIN_LABEL: Record<BuiltinKind, string> = {
  collector_stale: 'Collector stale (a stream without a new snapshot for 100 minutes)',
  disk: 'Disk over 80 %',
  schema_drift: 'Snapshot rejected (schema drift)',
  job_failed: 'Job failed',
  retention_refused: 'Old hourly history could not be removed',
}

export const EVENT_LABEL: Record<EventKind, string> = {
  ...KIND_LABEL,
  collector_stale: 'Collector stale',
  disk: 'Disk',
  schema_drift: 'Schema drift',
  job_failed: 'Job failed',
  retention_refused: 'Retention refused',
  briefing: 'Daily plan',
  digest: 'Digest',
  test: 'Test',
}

export const FIELD_LABEL: Record<PriceField, string> = { min: 'Lowest price', market: 'Market price' }

/** Said in place of a Discord switch when the admin has set up no channel for the account:
 * a switch would do nothing. */
export const NO_DISCORD_CHANNEL = 'No Discord channel is set up for your account. Ask the admin.'

/** The line under "Channels" on the Alerts page. `hasChannel`: the admin has set up a
 * Discord channel for this account; `switchOn`: the user's own Discord setting. */
export function discordLine(hasChannel: boolean, switchOn: boolean): string {
  if (!hasChannel) return NO_DISCORD_CHANNEL
  if (!switchOn) return 'You have a Discord channel of your own, but your alerts stay in the app: Discord is turned off in your settings.'
  return 'Your alerts, the daily plan and the digest also go to your own Discord channel. Nobody else’s messages arrive there.'
}

/** What "Send test message" answers, by the outcome the server reports. */
export const TEST_RESULT: Record<'sent' | 'failed' | 'off', string> = {
  sent: 'Sent: check your Discord channel.',
  failed: 'Discord did not accept it; the server tries again with the next run. If it stays so, ask the admin to check the channel of your account.',
  off: `Stored in the history below. ${NO_DISCORD_CHANNEL}`,
}

/** Kinds that need one item on one house. */
export const ITEM_KINDS: AlertKind[] = ['price_below', 'price_above', 'z_below']

/** The rule dialog's fields: amounts as typed text, parsed on save. */
export interface RuleForm {
  kind: AlertKind
  house_id: number
  /** null: no item picked; for `position`, all positions. */
  sku_id: number | null
  price: string
  field: PriceField
  z: string
  min_profit: string
  min_confidence: string
  strategy: Strategy | ''
  gain_pct: string
  loss_pct: string
  falling: boolean
  note: string
}

const num = (v: number | undefined): string => (v == null ? '' : String(v))

/** Form fields for a new or stored rule; missing params take the defaults. */
export function ruleForm(
  kind: AlertKind,
  params: AlertParams,
  defaults: { min_profit: number; min_confidence: number; house_id: number },
): RuleForm {
  return {
    kind,
    house_id: params.house_id ?? defaults.house_id,
    sku_id: params.sku_id ?? null,
    price: params.price != null ? formatGold(params.price) : '',
    field: params.field ?? 'min',
    z: num(params.z ?? (kind === 'z_below' ? -2 : undefined)),
    min_profit: formatGold(params.min_profit ?? defaults.min_profit),
    min_confidence: num(params.min_confidence ?? defaults.min_confidence),
    strategy: params.strategy ?? '',
    gain_pct: num(params.gain_pct),
    loss_pct: num(params.loss_pct),
    falling: params.falling ?? false,
    note: params.note ?? '',
  }
}

const NUMBER = /^-?\d+(?:\.\d+)?$/

function parseNum(text: string): number | null {
  const s = text.trim().replace(',', '.')
  return NUMBER.test(s) ? Number(s) : null
}

/** The params to send for a form, or the first problem in words. The server validates
 * again; this only catches typing mistakes early. */
export function ruleParams(f: RuleForm): { params: AlertParams } | { error: string } {
  const out: AlertParams = {}
  if (ITEM_KINDS.includes(f.kind)) {
    if (f.sku_id == null) return { error: 'Pick an item.' }
    out.house_id = f.house_id
    out.sku_id = f.sku_id
  }
  if (f.kind === 'price_below' || f.kind === 'price_above') {
    const price = parseGold(f.price)
    if (price == null || price < 1) return { error: goldError(f.price, 'Enter a price, e.g. 12.5 or 12g 50s.') }
    out.price = price
    out.field = f.field
  } else if (f.kind === 'z_below') {
    const z = parseNum(f.z)
    if (z == null || z < -10 || z > 10) return { error: 'Enter z as a number from -10 to 10, e.g. -2.' }
    out.z = z
  } else if (f.kind === 'opportunity') {
    const profit = parseGold(f.min_profit)
    if (profit == null) return { error: goldError(f.min_profit, 'Enter the minimum conservative profit in gold.') }
    const conf = parseNum(f.min_confidence)
    if (conf == null || conf < 0 || conf > 1) return { error: 'Confidence is a number from 0 to 1, e.g. 0.6.' }
    out.min_profit = profit
    out.min_confidence = conf
    if (f.strategy) out.strategy = f.strategy
  } else if (f.kind === 'position') {
    if (f.sku_id != null) {
      out.house_id = f.house_id
      out.sku_id = f.sku_id
    }
    for (const key of ['gain_pct', 'loss_pct'] as const) {
      if (f[key].trim() === '') continue
      const v = parseNum(f[key])
      if (v == null || v < 0 || v > 10_000) return { error: 'Percentages are numbers from 0 to 10,000, e.g. 20.' }
      out[key] = v
    }
    if (f.falling) out.falling = true
    if (out.gain_pct == null && out.loss_pct == null && !out.falling) return { error: 'Set take profit, stop loss or "trend turns falling".' }
  }
  if (f.note.trim()) out.note = f.note.trim()
  return { params: out }
}

const house = (h: number | undefined) => (h == null ? '' : (HOUSE_NAMES[h] ?? String(h)))

/** One line saying when the rule fires (the item name is shown next to it). */
export function describeRule(r: Pick<AlertRule, 'kind' | 'params'>): string {
  const p = r.params
  switch (r.kind) {
    case 'price_below':
    case 'price_above':
      return `${FIELD_LABEL[p.field ?? 'min']} ${r.kind === 'price_below' ? 'at or below' : 'at or above'} ${formatGold(p.price ?? 0)} on ${house(p.house_id)}`
    case 'z_below':
      return `z under ${p.z} on ${house(p.house_id)}`
    case 'opportunity': {
      const what = p.strategy ? `${STRATEGY_LABEL[p.strategy]} opportunity` : 'Opportunity'
      return `${what} with conservative profit ${formatGold(p.min_profit ?? 0)} or more and confidence ${p.min_confidence} or more`
    }
    case 'position': {
      const parts: string[] = []
      if (p.gain_pct != null) parts.push(`take profit at +${p.gain_pct} %`)
      if (p.loss_pct != null) parts.push(`stop loss at -${p.loss_pct} %`)
      if (p.falling) parts.push('trend turns falling')
      const scope = p.sku_id != null ? `on ${house(p.house_id)}` : 'any position'
      const text = `${parts.join(', ')} (${scope})`
      return text.charAt(0).toUpperCase() + text.slice(1)
    }
  }
}

/** The Item page an event is about, or null. */
export function eventLink(e: Pick<AlertEvent, 'payload'>): string | null {
  const { sku_id, house_id } = e.payload
  return typeof sku_id === 'number' && typeof house_id === 'number' ? `/item/${sku_id}?house=${house_id}` : null
}
