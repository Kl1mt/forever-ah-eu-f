// Typed client for the FastAPI backend (spec 09 section 1). Errors are `{"error": "..."}`.
// A 401 on any call except login sends the browser to /login; a 403
// `password_change_required` (P12) re-reads the session, which shows the password step.

export class ApiError extends Error {
  status: number
  /** The JSON body of the answer, when it had one (the CSV import reads its line errors). */
  body: unknown
  constructor(status: number, message: string, body?: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

/**
 * `meta` of a mutation whose own page says what went wrong, in its own words: the global
 * error toast (`main.tsx`), which shows the error's text as it is, stays away.
 */
export const OWN_ERROR = { ownError: true } as const

/** Said where a logout was asked for and the server did not do it. */
export const NOT_SIGNED_OUT = 'Could not sign out. You are still signed in. Try again.'

let onUnauthorized: (() => void) | null = null
export function setUnauthorizedHandler(fn: (() => void) | null): void {
  onUnauthorized = fn
}

/** The API's answer while the account still has a password someone else chose (P12). */
export const PASSWORD_CHANGE_REQUIRED = 'password_change_required'
let onPasswordRequired: (() => void) | null = null
export function setPasswordRequiredHandler(fn: (() => void) | null): void {
  onPasswordRequired = fn
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init
  const res = await fetch(`/api${path}`, {
    credentials: 'same-origin',
    ...rest,
    headers: {
      Accept: 'application/json',
      // Required by the API on state-changing requests (CSRF protection, spec 10)
      'X-Requested-With': 'fah',
      ...(json !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...headers,
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  })
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`
    let body: { error?: string } | undefined
    try {
      body = (await res.json()) as { error?: string }
      if (body?.error) message = body.error
    } catch {
      // not JSON (a proxy error page); keep the status text
    }
    if (res.status === 401 && path !== '/login') onUnauthorized?.()
    if (res.status === 403 && message === PASSWORD_CHANGE_REQUIRED) onPasswordRequired?.()
    throw new ApiError(res.status, message, body)
  }
  return (await res.json()) as T
}

// ------------------------------------------------------------------ response types

export type Kind = 'auctions' | 'commodities'

export interface StreamHealth {
  house_id: number
  kind: Kind
  latest_ts: string | null
  age_minutes?: number
  next_expected_ts?: string
  n_rows?: number | null
  processed_at?: string | null
  pipeline_version?: number | null
  flows_done?: boolean
  snapshots_24h?: number
}

export interface Health {
  ok: boolean
  database: boolean
  /** True while any stream of a configured house is stale (the built-in alert's rule). */
  collector_stale: boolean
  /** The stale streams as `house:kind`: no processed snapshot newer than the limit. */
  stale_streams: string[]
  stale_after_minutes: number
  snapshot_ts: string | null
  streams: StreamHealth[]
  now: string
}

export interface House {
  house_id: number
  name: string
  faction: string
  cut_bps: number
  deposit_mult: number
  collected: boolean
  latest_ts: Record<Kind, string | null>
}

export interface Paged<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export type RiskProfile = 'conservative' | 'balanced' | 'aggressive'

export interface ProfessionSkill {
  id: number
  /** 1 to 300, or null when not entered. */
  skill: number | null
}

/** A character with its professions (P09; per user from P09B). */
export interface Character {
  name: string
  house_id: number
  professions: ProfessionSkill[]
}

export interface UserSettings {
  home_house: number
  budget: number
  risk_profile: RiskProfile
  /** Plans may buy and sell on Blackwater, the neutral house. Off by default. */
  trade_blackwater: boolean
  time_zone: string
  characters: Character[]
  allow_subcraft: boolean
  /** Sub-craft through cooldown recipes too, up to the crafts the cooldown allows. */
  cooldowns_ready: boolean
  /** P11, all in the user's time zone: user rules and the digest wait during quiet hours. */
  quiet_hours: { start: string; end: string } | null
  /** HH:MM, at most four: the daily plan message. */
  briefing_times: string[]
  /** One message of new opportunities after each home-house snapshot. */
  digest: boolean
  /** Copper (conservative profit). */
  digest_min_profit: number
  digest_min_confidence: number
  /** My alerts also go to my own Discord channel (if the admin has set one up). */
  discord: boolean
  /** P12: the setup wizard and the "getting started" card. */
  onboarding: OnboardingState
  /** Saved views of the Market and Flips pages. */
  views: Record<ViewPage, SavedView[]>
}

export type ViewPage = 'market' | 'flips'
/** A page's URL query (filters and sort) and the ids of its hidden columns. */
export interface SavedView {
  name: string
  query: string
  hidden: string[]
}

/** Steps a user can tick by hand; the others follow the data (P12). */
export type ConfirmableStep = 'house' | 'risk_profile' | 'notifications' | 'plan'
export type OnboardingStepId = ConfirmableStep | 'budget' | 'characters' | 'wallet' | 'trade' | 'alert'

export interface OnboardingState {
  wizard_done: boolean
  dismissed: boolean
  confirmed: ConfirmableStep[]
  /** Date (YYYY-MM-DD) of the newest "what's new" entry the user has opened. */
  seen_news: string | null
}

/** `GET /api/onboarding`: the state and each step's computed state. */
export interface OnboardingResponse {
  state: OnboardingState
  steps: { id: OnboardingStepId; kind: 'setup' | 'action'; done: boolean }[]
  open: number
  show_wizard: boolean
  show_card: boolean
}

export interface SettingsResponse {
  settings: UserSettings
  /** The union of the characters' professions, highest skill each. */
  professions: ProfessionSkill[]
  defaults: UserSettings
  options: {
    home_house: number[]
    risk_profile: RiskProfile[]
    professions: { id: number; name: string }[]
    /** P12: what each profile trades, as the opportunity engine runs it. */
    profiles: Record<RiskProfile, ProfileParams>
  }
}

/** P12 `GET /api/readiness`: days of history on a house and what they unlock. The day
 * counts are the analytics constants (fah.api.onboarding.MILESTONES). */
export type MilestoneId = 'now' | 'sales' | 'fair_value' | 'fair_value_full' | 'daily_cycle' | 'weekly_cycle'
export interface ReadinessResponse {
  house: number
  first_ts: string | null
  as_of: string | null
  days: number
  covered_min: number
  rules: {
    covered_min: number
    fv_min_days: number
    fv_days: number
    vol_min_points: number
    rate_min_hours: number
    min_daily_days: number
    min_weekly_days: number
  }
  milestones: { id: MilestoneId; days: number; reached: boolean }[]
  next: MilestoneId | null
}

/** A risk profile's limits (spec 07 section 1), defaults plus installation overrides. */
export interface ProfileParams {
  /** Smallest return on the money spent, as a share (0.25 = 25%). */
  min_roi: number
  /** Statistics tiers the profile trades. */
  tiers: Tier[]
  /** Largest share of the budget one item may take. */
  max_position_pct: number
  /** Smallest expected profit of one deal, copper. */
  min_profit: number
}

/** The logged-in user (P09B). */
export interface SessionUser {
  user_id: number
  username: string
  is_admin: boolean
  /** P12: the password was set by an admin; nothing works until the user changes it. */
  must_change_password: boolean
}

export interface SessionResponse {
  authenticated: boolean
  user: SessionUser
}

/** An account as the admin panel lists it. */
export interface AdminUser extends SessionUser {
  disabled: boolean
  created_at: string
  last_login_at: string | null
  budget: number | null
  risk_profile: RiskProfile | null
  home_house: number | null
  characters: number
}

/** The admin's read-only view of one user. */
export interface AdminUserView {
  user: Omit<AdminUser, 'budget' | 'risk_profile' | 'home_house' | 'characters'>
  settings: UserSettings
  professions: ProfessionSkill[]
  options: SettingsResponse['options']
  plan: PlanResponse
}

/** Shortest password the API accepts (P09B). */
export const MIN_PASSWORD = 12

export interface Diagnostic {
  name: string
  run_at: string
  house_id: number | null
  ok: boolean | null
  result: Record<string, unknown>
}

export interface JobRun {
  id: number
  job: string
  started_at: string
  finished_at: string | null
  status: 'running' | 'ok' | 'failed' | 'skipped'
  detail: Record<string, unknown> | null
  error: string | null
  duration_s: number | null
}

export interface Coverage {
  skus: number
  listed_qty: number
  share_skus_named: number | null
  share_qty_named: number | null
  share_skus_vendor_price: number | null
  share_qty_vendor_price: number | null
  items: { total: number; ok: number; icon_ok: number; icon_missing: number }
  computed_at: string
}

export interface SystemInfo {
  pipeline_version: number
  snapshots_by_version: { pipeline_version: number | null; snapshots: number; with_flows: number }[]
  disk: { path: string; total: number; used: number; free: number; used_pct: number | null }
  archive_bytes: { json: number; norm: number }
  database_bytes: number
  tables: { table: string; bytes: number; rows_estimate: number }[]
  jobs: {
    job: string
    last_started_at: string
    last_finished_at: string | null
    last_status: JobRun['status']
    last_error: string | null
    last_duration_s: number | null
    failed_24h: number
  }[]
  coverage: Coverage
  retention: { hourly_days: number; raw_days: number }
  endpoints: { method: string; route: string; count: number; p50_ms: number; p95_ms: number; max_ms: number }[]
  job_durations_7d: { job: string; runs: number; p50_s: number; p95_s: number; max_s: number }[]
}

export const HOUSE_NAMES: Record<number, string> = { 111: 'Alliance', 114: 'Horde', 117: 'Blackwater' }
/** The neutral house. */
export const BLACKWATER = 117

export function streamName(house: number, kind: Kind): string {
  return `${HOUSE_NAMES[house] ?? house} ${kind}`
}

// ------------------------------------------------------------------ P06 market and items

/** Blizzard quality ids as stored in item.quality. Forever uses 0-5 only; 6 and 7 are
 * kept so an unexpected value still gets a name, but filters offer 0-5. */
export const QUALITY_NAMES = ['Poor', 'Common', 'Uncommon', 'Rare', 'Epic', 'Legendary', 'Artifact', 'Heirloom']

export interface ItemCols {
  item_id: number
  name: string | null
  quality: number | null
  icon: string | null
  icon_status: string | null
  class_id: number | null
  class_name: string | null
  subclass_id: number | null
  subclass_name: string | null
  item_level: number | null
  bonus_key: string
  suffix_name: string | null
}

/** A `sku_latest` row (spec 02 section 2) with the derived change and days of supply. */
export interface LatestCols {
  kind: Kind
  ts: string
  min_price: number | null
  mkt_price: number | null
  median_price: number | null
  qty: number
  n_auctions: number
  qty_5pct: number
  qty_10pct: number
  qty_25pct: number
  mkt_24h_ago: number | null
  mkt_7d_ago: number | null
  covered_hours: number | null
  sold_per_day: number | null
  gold_per_day: number | null
  avg_sale_price: number | null
  sell_through: number | null
  chg_24h: number | null
  chg_7d: number | null
  days_supply: number | null
}

export interface Paged<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

// ------------------------------------------------------------------ P07 statistics

export type Tier = 'A' | 'B' | 'C' | 'D'
export type Regime = 'falling' | 'flat' | 'rising'
export type SeasKind = 'daily' | 'weekly'

/** Statistics of a market row (spec 06); all null when the job has not seen the sku. */
export interface StatCols {
  fv: number | null
  fv_cons: number | null
  vol: number | null
  z: number | null
  tier: Tier | null
  slope_7d: number | null
  seas_kind: SeasKind | null
  seas_amp: number | null
  seas_consistency: number | null
  insufficient: string[] | null
  regime: Regime | null
  tradable: boolean
}

/** `sku_stats` of one sku (GET /api/sku/{id}, field `analytics`). */
export interface SkuAnalytics {
  computed_at: string
  as_of: string
  fv: number | null
  fv_cons: number | null
  vol: number | null
  z: number | null
  slope_7d: number | null
  slope_14d: number | null
  sold_per_day: number | null
  gold_per_day: number | null
  sell_through: number | null
  days_of_supply: number | null
  avg_sale_price: number | null
  days_seen: number | null
  tier: Tier
  seas_kind: SeasKind | null
  seas_amp: number | null
  seas_buy_how: number | null
  seas_sell_how: number | null
  seas_consistency: number | null
  regime: Regime | null
  tradable: boolean
  tradable_min_amp: number
  insufficient: string[]
  forecast_skill: Record<string, boolean>
}

export interface SeasonalityResponse {
  sku_id: number
  house_id: number
  kind: SeasKind | null
  cycle_hours: 24 | 168 | null
  computed_at: string | null
  as_of: string | null
  /** 168 effects in log units, index 0 = Monday 00:00 realm time (Europe/Paris). */
  effects: number[]
  n: number[]
  amp: number | null
  buy_how: number | null
  sell_how: number | null
  window_hours: number
  consistency: number | null
  tradable: boolean
  tradable_min_amp: number
  tradable_min_consistency: number
  min_days: { daily: number; weekly: number }
}

export type Quantiles = { p10: number; p25: number; p50: number; p75: number; p90: number }

export interface ForecastResponse {
  sku_id: number
  house_id: number
  as_of: string | null
  horizons: { h: number; target_ts: string; model: Quantiles | null; naive: Quantiles | null; skill: boolean }[]
  any_skill: boolean
  insufficient: boolean
}

export type MarketRow = ItemCols & LatestCols & StatCols & { sku_id: number; watched: boolean }
export type MarketResponse = Paged<MarketRow> & { house_id: number; snapshot_ts: string | null }

export interface ClassOption {
  class_id: number
  name: string
  n: number
  subclasses: { subclass_id: number; name: string; n: number }[]
}

export interface SearchItem {
  item_id: number
  name: string
  quality: number | null
  icon: string | null
  icon_status: string | null
  is_commodity: boolean | null
  sku_id: number
  n_skus: number
}

export interface SkuStats {
  days: number
  covered_hours: number | null
  sold_qty: number | null
  sold_value: number | null
  sold_per_day: number | null
  gold_per_day: number | null
  avg_sale_price: number | null
  sell_through: number | null
  sufficient: boolean
  n_hours: number | null
  sold_certain_qty: number | null
  ambiguous_qty: number | null
  cancelled_qty: number | null
  expired_qty: number | null
  new_qty: number | null
}

export interface SkuVariant {
  sku_id: number
  bonus_key: string
  suffix_name: string | null
  min_price: number | null
  mkt_price: number | null
  qty: number | null
  sold_per_day: number | null
}

export interface SkuDetail {
  sku: ItemCols & {
    sku_id: number
    is_commodity: boolean | null
    required_level: number | null
    inventory_type: string | null
    vendor_sell: number | null
    vendor_refuses: boolean // in the data with a sell price, but no vendor takes it
    vendor_buy: number | null
    max_stack: number | null
    is_stackable: boolean | null
    source: string | null
    item_status: string
  }
  house: { house_id: number; name: string; faction: string; cut_bps: number; deposit_mult: number }
  kind: Kind | null
  latest: LatestCols | null
  last_seen: { ts: string; min_price: number | null; mkt_price: number | null; qty: number } | null
  stats: SkuStats[]
  rate_window_days: number
  variants: SkuVariant[]
  watched: boolean
  snapshot_ts: string | null
  analytics: SkuAnalytics | null
}

export interface HistoryPoint {
  ts: string
  day?: string
  min_price: number | null
  mkt_price: number | null
  median_price: number | null
  low_mkt?: number | null
  high_mkt?: number | null
  qty: number | null
  sold_qty: number | null
  expired_qty: number | null
  cancelled_qty: number | null
  ambiguous_qty?: number | null
  new_qty: number | null
  /** Hourly rows: the minutes the row's flows cover (the snapshot before to this one; the
   * sum over a bucket's rows). Null with the flows on a first row; absent on daily rows. */
  gap_minutes?: number | null
}

export interface HistoryResponse {
  sku_id: number
  house_id: number
  res: 'hour' | 'day'
  bucket_hours: number
  from: string | null
  to: string | null
  points: HistoryPoint[]
  snapshot_ts: string | null
}

export interface BookLevel {
  unit_price: number
  qty: number
  n_auctions: number
  cum_qty: number
  cum_cost: number
}

export type BookResponse = Paged<BookLevel> & {
  total_qty: number
  min_price: number | null
  house_id: number
  snapshot_ts: string | null
  cut_bps: number | null
  /** Smallest price whose proceeds repay the cheapest unit (spec 05 section 2). */
  break_even: number | null
}

export type HouseRow = Partial<LatestCols> & {
  house_id: number
  name: string
  faction: string
  cut_bps: number
  net_min_price: number | null
  net_mkt_price: number | null
}

// ------------------------------------------------------------------ P08 opportunities

export type Strategy = 'dip' | 'route' | 'vendor' | 'cycle' | 'craft'

export interface OpportunityDetails {
  duration?: number
  q?: number
  s_cons?: number
  z?: number | null
  fv?: number | null
  /** The median price of the last 24 hours on the selling house (null: unknown). */
  recent?: number | null
  /** The market price on the selling house when the plan was made (null: unknown). */
  now?: number | null
  regime?: string | null
  ahead?: number
  units?: number
  sold_per_day?: number | null
  deposit?: number
  n_cons?: number
  cost_cons?: number
  flags?: string[]
  travel?: boolean
  vendor_sell?: number
  /** The liquidity tier on the selling house. */
  tier?: string | null
  sell_window?: string
  cycle?: 'daily' | 'weekly'
  /** Craft opportunities (P09): the recipe name and the leaf purchases. */
  recipe?: string
  shopping?: ShoppingLine[]
}

/** One purchase of a craft's shopping list (spec 08 section 5), with item fields. */
export interface ShoppingLine {
  item_id: number
  source: 'ah' | 'vendor'
  qty: number
  cost: number
  /** Highest book price used; null for vendor purchases. */
  limit: number | null
  /** Crafts of the daily plan: how many of `qty` are still to be bought. Absent when nothing is held. */
  missing?: number
  name?: string | null
  quality?: number | null
  icon?: string | null
  sku_id?: number | null
}

/** An `opportunity` row (spec 02 section 3) with the item fields. */
export interface Opportunity extends ItemCols {
  opp_id: number
  generated_at: string
  /** When this recommendation first appeared; later runs replace the row and keep it. */
  first_seen?: string | null
  snapshot_ts: string
  strategy: Strategy
  buy_house: number
  sell_house: number
  sku_id: number
  recipe_id?: number | null
  qty: number
  max_buy_price: number
  buy_cost: number
  sell_price: number
  exp_profit: number
  cons_profit: number
  roi: number
  days_to_sell: number
  confidence: number
  score: number
  details: OpportunityDetails
  /** Plan rows only: the allocator re-planned the quantity to fit. */
  replanned?: boolean
  /** Crafts of the daily plan: what the goods cost that are still to be bought; `buy_cost` when nothing is held. */
  to_buy?: number
  /** Re-planned to the user's position cap (P09B). */
  sized?: boolean
  /** Other active users whose current plan has this row (P09B). */
  others?: number
  /** The backtest's record of this strategy and tier for the user's profile (P16). */
  track?: TrackRecord | null
  /** Crafts with a cooldown only: who still waits for it. */
  cooldown?: CraftCooldown
}

/** A cooldown as the user's logged crafts and the addon's records tell it (spec 08 section 4). */
export interface CraftCooldown {
  /** Those who can make it; `waiting` of them cannot yet. */
  characters: number
  waiting: number
  /** When one more of them is ready; null when nobody waits. */
  ready_at: string | null
  /** The newest craft that started it, and its recipe; null without one in the last days. */
  cast_at: string | null
  recipe: string | null
  /** The one cooldown of the big transmutes. */
  shared: boolean
  /** Who says that they wait; null when nobody does. */
  by: 'ledger' | 'addon' | 'both' | null
  /** Crafts of the recipe in the last two days, which count against what the market takes. */
  made: number
  /** When the market takes one more if it takes no more now; else null. */
  full_until: string | null
}

/** A craft that waits because the market takes no more of it for now: `made` in the last two days. */
export interface FullCraft {
  recipe_id: number
  recipe: string
  made: number
  until: string
}

/** Closed trades of a strategy and tier in the reported part of the newest backtest. */
export interface TrackRecord {
  closed: number
  /** How many of the closed trades made money. */
  hits: number
  /** Trades with units left at the end of the window. */
  open: number
  /** Of the open ones: unsold long after the planned time, so they count as no profit. */
  overdue: number
  /** 30 or more closed or overdue trades; else no share may be shown. */
  enough: boolean
  days: number
  preliminary: boolean
}

export interface StrategySettingsView {
  profile: string
  budget: number | null
  min_roi: number
  tiers: string[]
  max_position_pct: number
  min_profit: number
  vendor_min_profit: number
  home_house: number
  /** False too when Blackwater is the home house. */
  trade_blackwater: boolean
}

export interface HouseSnapshot {
  house_id: number
  ts: string | null
  age_minutes: number | null
  stale: boolean
}

export interface OpportunitiesResponse {
  settings: StrategySettingsView
  /** Where the user's plans buy and sell: the home house, and Blackwater if switched on. */
  houses: number[]
  snapshots: HouseSnapshot[]
  /** Of all the user's rows, whatever the filters. */
  counts: Partial<Record<Strategy, number>>
  /** The 1,000 best scores at most; `truncated` says when more matched. */
  rows: Opportunity[]
  truncated: boolean
  /** As in the plan, of the crafts that match the filters. */
  cooldowns: CraftCooldown[]
  full: FullCraft[]
}

/** `qty` units of the `held` that the plan does not offer for sale, and the crafts they are for. */
export interface KeptRow extends Partial<ItemCols> {
  house_id: number
  sku_id: number
  qty: number
  held: number
  /** `qty`: the units for this craft, made `crafts` times; `ready_at`: when it can be made again, null when it is in the plan. */
  crafts: { recipe_id: number; recipe: string; crafts: number; qty: number; ready_at: string | null }[]
}

/** What `POST /api/trades/craft` answers. `made`: crafts logged along with it, because their
 * product was missing (Smelt Thorium for a transmute). */
export interface CraftLogged {
  trade_ids: number[]
  batch: number
  made: { recipe_id: number; recipe: string; crafts: number; batch: number; item_id: number; name: string; qty: number; used: { item_id: number; name: string; qty: number }[] }[]
}

export interface PlanResponse {
  settings: StrategySettingsView
  snapshots: HouseSnapshot[]
  needs_budget: boolean
  buys: Opportunity[]
  crafts: Opportunity[]
  /** Those that keep a craft out of the plan or cut its number. */
  cooldowns: CraftCooldown[]
  /** Crafts left out because the market takes no more of them for now. */
  full: FullCraft[]
  /** Open positions with sell advice, best expected profit first (P10), less the units `kept`. */
  sells: PositionRow[]
  /** Units of the stock that a craft of the plan needs, or one that has to wait. */
  kept: KeptRow[]
  /** `held`: cost of the stock held; `used`: `held` plus what the plan's rows take from the budget (P15). */
  totals: { budget: number; held: number; used: number; capital: number; exp_profit: number; cons_profit: number } | null
  skipped: Record<string, number>
  /** Trades of the in-game addon are here up to this time; null without any, and in the view of another user. */
  addon_ts: string | null
}

/** `GET /api/sku/{id}/tooltip`: sanitised Wowhead tooltip HTML (P08). `suffix` names a
 * random suffix whose stats the item's plain tooltip does not show. */
export interface TooltipResponse {
  html: string | null
  source: 'bonus' | 'item' | null
  suffix: string | null
}

// ------------------------------------------------------------------ P09 crafting

export type CraftFlag = 'no_market' | 'incomplete' | 'deposit_unknown' | 'cooldown' | 'shared_cooldown' | 'vendor_sold' | 'zero_qty_reagent' | 'cap_below_one_craft'
export type CraftStop = 'incomplete' | 'market_share' | 'unprofitable' | 'no_added_profit' | 'no_market' | 'cooldown' | 'max_crafts'

/** A `craft_calc` row with its recipe, profession and product (`GET /api/crafting`). */
export interface CraftingRow {
  recipe_id: number
  recipe: string
  profession_id: number
  profession: string
  category: string | null
  cooldown_s: number | null
  yield_min: number
  yield_max: number
  item_id: number | null
  name: string | null
  quality: number | null
  icon: string | null
  icon_status: string | null
  sku_id: number | null
  computed_at: string
  cost_one: number | null
  revenue_one: number | null
  profit_one: number | null
  best_qty: number
  profit_total: number | null
  profit_per_day: number | null
  complete: boolean
  sell_price: number | null
  sold_per_day: number | null
  tier: Tier | null
  flags: CraftFlag[] | null
  /** Estimate at today's lowest listing (spec 08 section 3a); null when not listed. */
  today_price: number | null
  today_revenue: number | null
  today_profit: number | null
  /** Skill named by the recipe item (spec 08 section 2b); null when unknown. */
  required_skill: number | null
  /** A character of yours can craft it; null when none has the profession. */
  able: boolean | null
  /** Other active users whose current plan has this craft (P09B). */
  others?: number
}

export interface ProfessionCount {
  profession_id: number
  name: string
  recipes: number
}

export interface CraftingResponse {
  house: number
  computed_at: string | null
  professions: ProfessionCount[]
  mine: ProfessionSkill[]
  snapshot: string | null
  rows: CraftingRow[]
}

/** A reagent line of `craft_calc.details` (spec 08 section 5); `parts` for a sub-craft. */
export interface CraftPart {
  item_id: number
  qty: number
  source: 'ah' | 'vendor' | 'craft' | null
  cost: number | null
  /** `cost / qty` in whole copper, rounded half up. */
  unit_cost: number | null
  limit: number | null
  /** Cost of all `qty` units per available source: the make-or-buy comparison. */
  options: Partial<Record<'ah' | 'vendor' | 'craft', number>>
  recipe_id?: number
  crafts?: number
  parts?: CraftPart[]
}

export interface CraftDetails {
  product: {
    item_id: number
    sku_id: number | null
    price: number | null
    fv: number | null
    tier: Tier | null
    sold_per_day: number | null
    units: number
    vendor_sell: number | null
  }
  reagents: CraftPart[]
  shopping: ShoppingLine[]
  sale: { duration: number; q: number; days_to_sell: number; deposit: number; net_revenue: number } | null
  /** `[k, cost, revenue, profit]` for k = 1 up to the first failing step. */
  curve: [number, number | null, number | null, number | null][]
  stop: CraftStop | null
  flags: CraftFlag[]
  yield: [number, number]
  cooldown_s: number | null
  ahead?: number
  cap?: number
  fv?: number
  s_fair?: number
  /** Estimate at today's lowest listing (spec 08 section 3a); null when not listed. */
  today?: { price: number; revenue_one: number; profit_one: number | null } | null
}

export interface RecipeItem {
  item_id: number
  name: string | null
  quality: number | null
  icon: string | null
  icon_status: string | null
  vendor_sell: number | null
  sku_id: number | null
  vendor_price: number | null
  min_price: number | null
  listed: number | null
}

export interface RecipeDetail {
  house: number
  recipe: {
    recipe_id: number
    name: string
    profession_id: number
    profession: string
    tier: string | null
    category: string | null
    crafted_item_id: number | null
    yield_min: number
    yield_max: number
    cooldown_s: number | null
    source: string
    status: string
    product_by: string | null
    flags: string[] | null
    required_skill: number | null
  }
  reagents: { item_id: number; qty: number; item: RecipeItem | null; made_by: { recipe_id: number; name: string; profession: string }[] }[]
  product: RecipeItem | null
  items: Record<string, RecipeItem>
  calc: {
    computed_at: string
    cost_one: number | null
    revenue_one: number | null
    profit_one: number | null
    best_qty: number
    profit_total: number | null
    profit_per_day: number | null
    complete: boolean
    details: CraftDetails
  } | null
  /** `shopping`: the reagents of its `qty`; those in `calc` are for the best quantity. */
  opportunity: {
    shopping: ShoppingLine[]
    opp_id: number
    qty: number
    buy_cost: number
    sell_price: number
    exp_profit: number
    cons_profit: number
    roi: number
    days_to_sell: number
    confidence: number
    score: number
  } | null
  /** Null for a recipe without one, or that misses a rule anyway. */
  cooldown: CraftCooldown | null
  payback: {
    item_id: number
    name: string
    quality: number | null
    icon: string | null
    sku_id: number
    min_price: number
    crafts_to_pay_back: number | null
  } | null
  mine: boolean
  able: boolean | null
}

export interface ItemRecipeRow {
  recipe_id: number
  name: string
  profession: string
  profession_id: number
  crafted_item_id: number | null
  qty: number | null
  cost_one: number | null
  profit_one: number | null
  best_qty: number | null
  profit_total: number | null
  flags: CraftFlag[] | null
  product_name: string | null
  product_quality: number | null
  product_icon: string | null
  product_icon_status: string | null
}

export interface ItemRecipesResponse {
  house: number
  item_id: number
  made_by: ItemRecipeRow[]
  used_in: ItemRecipeRow[]
  /** A recipe item: the recipes it teaches and its payback (spec 08 section 5). */
  teaches: { recipe_id: number; name: string; profession: string; profit_one: number | null; min_price: number | null; crafts_to_pay_back: number | null }[]
}

// ------------------------------------------------------------------ P10 ledger

export type TradeSide = 'buy' | 'sell' | 'vendor_sell' | 'craft_in' | 'craft_out' | 'deposit_lost' | 'adjust' | 'move'

export const SIDE_LABEL: Record<TradeSide, string> = {
  buy: 'Buy',
  sell: 'Sale',
  vendor_sell: 'Vendor sale',
  craft_in: 'Craft: reagent',
  craft_out: 'Craft: product',
  deposit_lost: 'Lost deposit',
  adjust: 'Adjustment',
  move: 'Move',
}

/** Sides a user enters by hand (crafts go through "crafted k"). */
export const FORM_SIDES: TradeSide[] = ['buy', 'sell', 'vendor_sell', 'deposit_lost', 'adjust', 'move']

/** A `trade` row (spec 02 section 5) with item fields. */
export interface Trade extends Partial<ItemCols> {
  trade_id: number
  ts: string
  house_id: number
  sku_id: number
  side: TradeSide
  qty: number
  unit_price: number
  total: number
  cut: number
  /** The cut is the one the API computed from the total and the house, not one the user typed. */
  cut_computed: boolean
  strategy: Strategy | null
  opp_id: number | null
  batch: number | null
  to_house: number | null
  note: string
  source: string
  /** Profit booked by a sale (sum over its lots). */
  realized?: number | null
  /** A crafted product's cost. */
  craft_cost?: number | null
}

export type TradesResponse = Paged<Trade> & { user_id: number }

/** A form body for POST/PUT /api/trades. Money as copper; `unit_price` or `total`. */
export interface TradeInput {
  side: TradeSide
  house_id: number
  sku_id: number
  qty: number
  unit_price?: number | null
  total?: number | null
  cut?: number | null
  ts?: string
  strategy?: Strategy | null
  opp_id?: number | null
  to_house?: number | null
  move_to?: number | null
  note?: string
}

export type AdviceOptionName = 'now' | 'fair' | 'peak' | 'vendor'

export interface AdviceOption {
  name: AdviceOptionName
  price: number
  net: number
  value: number
  duration: number | null
  q: number | null
  expected_days: number
  wait_days: number
  horizon: number | null
}

/** Sell advice for one position (spec 07 section 5). */
export interface Advice {
  option: AdviceOption | null
  options: AdviceOption[]
  profit: number | null
  flags: string[]
  loss: number | null
  reason: string
  fv_move?: number
}

export interface PositionRow extends Partial<ItemCols> {
  house_id: number
  sku_id: number
  qty: number
  avg_cost: number
  cost_basis: number
  first_ts: string | null
  strategies: Strategy[]
  min_price: number | null
  fv: number | null
  liquidation: number | null
  fair: number | null
  unrealized: number | null
  advice: Advice | null
}

export interface WalletState {
  set: { copper: number; ts: string } | null
  estimated: number | null
}

export interface PositionsResponse {
  user_id: number
  items: PositionRow[]
  /** `*_at_cost`: the part of the total that is the cost of positions without a price
   * (not listed) or without a fair value, which count at their cost. */
  totals: { cost_basis: number; liquidation: number; fair: number; liquidation_at_cost: number; fair_at_cost: number }
  /** Per house that holds a position: the time its prices are complete to. */
  snapshots: HouseSnapshot[]
  wallet: WalletState
  net_worth: number | null
  /** As in `PlanResponse`. */
  addon_ts: string | null
}

export type PnlGroup = 'day' | 'item' | 'strategy' | 'house'

export interface PnlRow extends Partial<ItemCols> {
  key: string | number | null
  qty: number
  proceeds: number
  /** Of the units sold, with the lost deposits. */
  cost: number
  deposits_lost: number
  profit: number
  trades: number
}

export interface PnlResponse {
  group: PnlGroup
  from: string
  to: string
  rows: PnlRow[]
  total: number
}

export interface NetworthPoint {
  day: string
  wallet: number | null
  positions: number
  at_cost: number
  cost_basis: number
  total: number | null
}

export interface NetworthResponse {
  from: string
  to: string
  wallet_set: boolean
  points: NetworthPoint[]
}

export interface AdviceScore extends Partial<ItemCols> {
  opp_id: number
  strategy: Strategy
  sku_id: number | null
  house_id: number | null
  ts: string | null
  bought: number
  sold: number
  pred_profit: number
  realized: number
  error: number
  pred_days: number | null
  days: number | null
  done: boolean
}

export interface AdviceScoresResponse {
  user_id: number
  items: AdviceScore[]
  totals: { pred_profit: number; realized: number }
}

// ------------------------------------------------------------------ P16 backtest

export type Profile = 'conservative' | 'balanced' | 'aggressive'
export type BacktestPart = 'all' | 'tune' | 'test' | 'pause' | 'steady'

/** The metrics of a group of simulated trades (spec 11 section 3); money in copper. */
export interface BacktestTotals {
  trades: number
  closed: number
  open: number
  /** Of the open ones: unsold long after the planned time, so they count as no profit. */
  overdue: number
  capital: number
  profit: number
  roi: number | null
  hits: number
  hit_rate: number | null
  median_days: number | null
  orders: number
  fill_share: number | null
  postings: number
  expired: number | null
  worst_loss: number
  open_cost: number
  open_value: number
  unrealized: number
}
export interface BacktestGroup extends BacktestTotals {
  strategy: Strategy
  /** Null: vendor flips. */
  tier: string | null
}
export interface BacktestRow {
  run_id: number
  finished_at: string
  start: string
  until: string
  profile: Profile
  changed: Record<string, number>
  strategies: Strategy[]
  home: number
  budget: number
  /** Postings sold only from the sales that are certain. */
  certain_only: boolean
  own_recipes: boolean
  /** With trades on Blackwater, as the setting `trade_blackwater`. */
  blackwater: boolean
  /** Every strategy, no setting changed: what the tool advises. */
  standard: boolean
}
export interface BacktestListRow extends BacktestRow {
  days: number
  preliminary: boolean
  items: number | null
  seconds: number | null
  total: BacktestTotals
}
export interface BacktestList {
  rows: BacktestListRow[]
  outdated: number
}
export interface QBucket {
  bucket: number
  n: number
  predicted: number
  realized: number
}
export interface DaysBucket {
  from: number
  to: number | null
  n: number
  open: number
  predicted: number
  realized: number | null
}
export interface DurationBucket {
  minutes: number
  n: number
  predicted_q: number | null
  realized_q: number | null
  closed: number
  open: number
  predicted_days: number
  realized_days: number | null
}
export interface Backtest extends BacktestRow {
  min_trades: number
  tune_share: number
  metrics: {
    days: number
    preliminary: boolean
    split: string
    budget: number
    cash: number
    stock: number
    items?: number
    parts: Record<BacktestPart, { total: BacktestTotals; groups: BacktestGroup[] }>
    calibration: {
      q: QBucket[]
      days: DaysBucket[]
      duration: DurationBucket[]
      profit: { n: number; expected: number; conservative: number; realized: number }
    }
    /** Time, cash, liquidation value of the stock. */
    equity: [string, number, number][]
  }
}
export interface ForecastCheck {
  n: number
  coverage: number
  skill: boolean
  factor: number
}
export interface TrackFactor {
  closed: number
  overdue: number
  hits: number
  roi: number | null
  factor: number
  off: boolean
}
export interface ModelQuality {
  home_house: number
  profile: Profile
  trade_blackwater: boolean
  forecast: {
    houses: { house_id: number; run_at: string; ok: boolean | null; tiers: Record<string, Record<string, ForecastCheck>> }[]
    min_n: number
    target: number
    low: number
    high: number
  }
  sales_check: {
    n: number
    needed: number
    enough: boolean
    matched?: number
    verdicts?: Record<'match' | 'too_dear' | 'too_cheap' | 'not_sold' | 'nothing', number>
    low?: number
  }
  track: {
    applied: Partial<Record<Profile, { run_id: number; days: number; applied_at: string; factors: Record<string, TrackFactor> }>>
    min_trades: number
    min_days: number
  }
  parameters: { competition: number; stale_fill: number; market_share: number; hold_rate: number; min_roi: Record<Profile, number> }
}

// ------------------------------------------------------------------ P11 alerts

export type AlertKind = 'price_below' | 'price_above' | 'z_below' | 'opportunity' | 'position'
export type BuiltinKind = 'collector_stale' | 'disk' | 'schema_drift' | 'job_failed' | 'retention_refused'
export type PriceField = 'min' | 'market'

/** Rule parameters as stored (spec 09 section 4 "As built"); which keys apply depends on the kind. */
export interface AlertParams {
  house_id?: number
  sku_id?: number
  /** Copper. */
  price?: number
  field?: PriceField
  z?: number
  /** Copper. */
  min_profit?: number
  min_confidence?: number
  strategy?: Strategy
  gain_pct?: number
  loss_pct?: number
  falling?: boolean
  note?: string
}

export interface AlertRule {
  rule_id: number
  kind: AlertKind
  params: AlertParams
  enabled: boolean
  created_at: string
  updated_at: string
  item_id: number | null
  name: string | null
  suffix_name: string | null
  icon: string | null
  quality: number | null
  /** Subjects whose condition held at the last evaluation. */
  active: number
  last_fired: string | null
}

export interface AlertsResponse {
  rules: AlertRule[]
  /** A Discord channel is set up for my account (the admin lists them on the server). */
  discord: boolean
  options: { kinds: AlertKind[]; fields: PriceField[]; strategies: Strategy[]; houses: number[] }
  defaults: { min_profit: number; min_confidence: number }
  /** Admins only. */
  builtin?: { kind: BuiltinKind; enabled: boolean }[]
}

export type EventKind = AlertKind | BuiltinKind | 'briefing' | 'digest' | 'test'

export interface AlertEvent {
  event_id: number
  rule_id: number | null
  kind: EventKind
  subject: string
  fired_at: string
  payload: Record<string, unknown> & { sku_id?: number; house_id?: number; name?: string }
  /** Discord: true sent, false waiting or failed (retried up to five times), null in-app only. */
  delivered: boolean | null
  sent_at: string | null
  /** A built-in alert (admins only). */
  builtin: boolean
  /** The message as plain text. */
  text: string
}

export interface ActiveBuiltin {
  kind: BuiltinKind
  subject: string
  since: string
}

export interface AlertEventsResponse {
  events: AlertEvent[]
  next_before: number | null
  /** Built-in alerts holding now (admins; empty for others). */
  active: ActiveBuiltin[]
  /** The collector is stale (everyone, for the banner). */
  stale: boolean
}

/** P12: a problem report as the admin panel lists it. */
export interface FeedbackItem {
  feedback_id: number
  user_id: number | null
  username: string | null
  created_at: string
  page: string
  body: string
  resolved: boolean
}

export interface FeedbackResponse {
  items: FeedbackItem[]
  open: number
}

/** `GET /api/sparks`: the 7-day price line of the rows on screen (P14). */
export interface SparksResponse {
  house_id: number
  days: number
  bucket_hours: number
  from: string | null
  to: string | null
  /** Per sku id: `[bucket, copper]`, bucket 0 to `days * 24 / bucket_hours - 1`. */
  series: Record<string, [number, number][]>
  snapshot_ts: string | null
}

// ------------------------------------------------------------------ P18 import of the addon's records (spec 13)

export type AddonKind = 'purchase' | 'sale' | 'craft' | 'merchant' | 'lost' | 'correction'

/** `POST /api/addon/upload`, whose body is the saved file. The headers of sessions are not counted. */
export interface AddonUpload {
  /** Parts that could not be read. */
  damaged: number
  new: number
  known: number
  /** Known, and stored with other content; the first version stays. */
  changed: number
  /** Of sessions that began more than 80 days ago. */
  too_old: number
  /** Records the reader left out, by reason. */
  skipped: Record<string, number>
  /** New records that did not fit into this upload: "Book these, then upload the file again." */
  left_over: number
  /** Every character of the file. Only `accepted` and `off` were stored. */
  characters: { name: string; faction: string; result: 'accepted' | 'off' | 'region' | 'ruleset' | 'other_user' }[]
}

/** Times are those of the last look, null: never. */
export interface AddonCharacter {
  guid: string
  name: string
  faction: string
  include: boolean
  gold_ts: string | null
  bags_ts: string | null
  bank_ts: string | null
  mail_ts: string | null
  /** Letters that did not fit into the mailbox at that look. */
  more: number
}

export interface AddonItem {
  item_id: number
  name: string
  suffix_name: string | null
  /** Tells two items apart that look the same otherwise. */
  bonus_key: string
  quality: number | null
  icon: string | null
}

/** One cause, one question: the answer holds for every entry that names its id. */
export interface AddonQuestion {
  id: string
  what: 'house' | 'sku'
  /** Houses or skus to choose from. Empty: the user searches for the item. */
  choices: number[]
  /** The item as the letter names it. */
  name: string | null
}

export type AddonHandAnswer = 'take' | 'mine' | 'both'

/** Trades logged by hand that may be the same trade. */
export interface AddonHand {
  /** With an `answer`: together they are it. Without: one of them may be it, the best first, at most 5. */
  trades: { trade_id: number; ts: string; house_id: number; sku_id: number; qty: number; total: number }[]
  /** Chosen beforehand. Null: the units do not fit, and the user must choose. */
  answer: 'take' | 'mine' | null
}

/** One entry of the list. At the start it is ticked when it is not `short` and
 * - it has a `hand` with an `answer`: `take` and `mine` write no row of its own, so neither `questions` nor
 *   `after` count (with `both` they do), or
 * - it has no `hand`, no `questions`, and every key in `after` is ticked. */
export interface AddonEntry {
  key: string
  kind: AddonKind
  guid: string
  ts: string
  /** Null while it is asked, and for a sale to a vendor: the ledger decides whose units those are. */
  house_id: number | null
  sku_id: number | null
  /** What the letter calls the goods, while the item is asked. */
  name?: string
  /** Of a craft the units of the product, of a correction the change. */
  qty: number
  /** Of a craft 0, of a correction the change. */
  total: number
  /** A sale's cut. */
  cut?: number
  /** A craft. */
  crafts?: number
  reagents?: { sku_id: number; qty: number }[]
  /** A purchase: units that letters have shown, 0 for "no letter seen yet". Left out: all of them. */
  letter_units?: number
  /** A ticked sale to a vendor: units the ledger holds, when those are fewer. The rest is loot. */
  held?: number
  /** A sale to a vendor, or its correction: the gold of the visit does not cover all its lines. */
  short?: true
  /** Ids of its questions. */
  questions?: string[]
  hand?: AddonHand
  /** Keys of open purchases and crafts of what it takes: they come first. Some may stand in `not_booked`. */
  after?: string[]
  /** A plan that was active then. Never linked by itself. */
  plan?: { opp_id: number; strategy: Strategy }
  /** A correction: the trade it changes, as it is now. */
  trade?: AddonTradeRef
}

/** Why something is not booked. `left` and `deleted` can be put back. */
export type AddonReason =
  | 'item'
  | 'deposit'
  | 'unpaid'
  | 'no_quote'
  | 'no_answer'
  | 'no_product'
  | 'no_reagents'
  | 'hidden'
  | 'other_product'
  | 'no_price'
  | 'not_loaded'
  | 'left'
  | 'deleted'

export interface AddonNotBooked {
  key: string
  reason: AddonReason
  kind: AddonKind
  ts: string
  sku_id: number | null
  name: string | null
  qty: number
}

/** Units in the ledger against units in the game. */
export interface AddonStockRow {
  sku_id: number
  ledger: number
  game: number
  /** An entry with this item is open: no difference is offered. */
  open?: true
}

export interface AddonGold {
  copper: number
  characters: { guid: string; ts: string | null; gold: number; letters: number; deposits: number }[]
}

/** Units without a purchase. The field "cost of one" is sent as `costs["<house_id>:<sku_id>"]`. */
export interface AddonUnknown {
  house_id: number
  sku_id: number
  qty: number
}

export interface AddonTradeRef {
  trade_id: number
  ts: string
  side: TradeSide
  house_id: number
  sku_id: number
  qty: number
  total: number
}

/** Why the ledger refuses, and at which of its trades. Also the body of a 400 of `book` and `undo`. */
export interface AddonRefusal {
  error: string
  trade: AddonTradeRef | null
}

/** The body of a 400 of `book` for an answer that cannot be booked. */
export interface AddonAnswerRefusal {
  error: string
  /** The entry; of a stock answer its sku, of the gold "". */
  key: string
}

export interface AddonInbox {
  /** Goes back with the answers; 409 when the list has changed since. */
  rev: string
  /** Time of the newest record, null before the first upload. */
  addon_ts: string | null
  version: { yours: string | null; offered: string | null }
  characters: AddonCharacter[]
  /** Periods of which records are missing. */
  missing: { from: string; to: string; records: number }[]
  /** Records from before this time were dropped for want of room. Null: none. */
  complete_from: string | null
  /** A character was looked at after its newest record here, so the rest of the file is still to come:
   * no stock, no gold. */
  behind: boolean
  /** Every sku this answer names. */
  items: Record<string, AddonItem>
  questions: AddonQuestion[]
  entries: AddonEntry[]
  /** What a booking of everything that is ticked would add as "no purchase known". */
  unknown: AddonUnknown[]
  /** Why the ledger refuses that booking. */
  refused: AddonRefusal | null
  /** Only the lines that differ; `stock_equal` counts the others. */
  stock: AddonStockRow[]
  stock_equal: number
  gold: AddonGold | null
  /** The newest 200 of `not_booked_total`. */
  not_booked: AddonNotBooked[]
  not_booked_total: number
  /** The newest 10 that can still be undone. `at` goes back with the number. */
  bookings: { booking: number; at: string; entries: number }[]
}

export interface AddonAnswer {
  do: 'book' | 'leave'
  /** Answers to `questions`. */
  house_id?: number
  sku_id?: number
  hand?: AddonHandAnswer
  /** Which of `hand.trades`, when the units do not fit. */
  row?: number
  opp_id?: number
}

export interface AddonStockAnswer {
  do: 'used' | 'lost' | 'add'
  /** Of `add`: cost of one, 0 when left out. */
  cost?: number
}

/** `POST /api/addon/book`. An entry without an answer stays open. */
export interface AddonBookRequest {
  rev: string
  answers: Record<string, AddonAnswer>
  /** `"<house_id>:<sku_id>"` -> cost of one. 0 is the same as nothing. */
  costs: Record<string, number>
  stock: Record<string, AddonStockAnswer>
  wallet: boolean
}

/** The answer with `?dry_run=true`. */
export interface AddonPreview {
  /** Rows that the ledger does not hold in this form yet. */
  rows: {
    ts: string
    side: TradeSide
    house_id: number
    to_house?: number
    sku_id: number
    qty: number
    total: number
    /** Left out: a row of the entry itself. */
    why?: 'move' | 'merchant' | 'vendor' | 'unknown' | 'stock'
  }[]
  /** Trades that get other numbers: trades logged by hand and corrections. */
  changed: { before: AddonTradeRef; after: AddonTradeRef }[]
  /** Trades that go: those of a correction, and guesses that are not needed any more. */
  deleted: AddonTradeRef[]
  unknown: AddonUnknown[]
  items: Record<string, AddonItem>
  refused: AddonRefusal | null
}

/** `booking` is null when the answers wrote, changed or linked no trade: then there is nothing to undo.
 * What was left out, the stock table and the gold are written all the same. */
export interface AddonBooked {
  booking: number | null
  entries: number
}

/** `POST /api/addon/undo`: a booking as `bookings` names it, or entries of "Not booked". */
export type AddonUndoRequest = { booking: number; at: string } | { keys: string[] }

export interface AddonUndone {
  /** Records that are open again. */
  opened: number
}
