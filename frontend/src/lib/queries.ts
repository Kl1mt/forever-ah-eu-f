import { keepPreviousData, type QueryClient, useMutation, type UseMutationOptions, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useRef, useSyncExternalStore } from 'react'
import { type Choices, NO_CHOICES } from '@/lib/addonImport'
import {
  type AddonInbox,
  ApiError,
  type Backtest,
  type BacktestList,
  type ModelQuality,
  type FeedbackResponse,
  type OnboardingResponse,
  OWN_ERROR,
  type ReadinessResponse,
  api,
  type BookResponse,
  type ForecastResponse,
  type SeasonalityResponse,
  type ClassOption,
  type CraftingResponse,
  type ItemRecipesResponse,
  type RecipeDetail,
  type Health,
  type HistoryResponse,
  type HouseRow,
  type MarketResponse,
  type OpportunitiesResponse,
  type PlanResponse,
  type SessionResponse,
  type AdminUser,
  type AdminUserView,
  type SearchItem,
  type SettingsResponse,
  type SkuDetail,
  type SystemInfo,
  type TooltipResponse,
  type AdviceScoresResponse,
  type NetworthResponse,
  type PnlGroup,
  type PnlResponse,
  type PositionsResponse,
  type TradesResponse,
  type AlertEventsResponse,
  type AlertsResponse,
  type SparksResponse,
} from '@/lib/api'
import { syncClock } from '@/lib/hooks'

/** `GET /api/health`. Its `now` sets the clock the ages on screen are counted with. */
export async function fetchHealth(): Promise<Health> {
  const h = await api<Health>('/health')
  syncClock(h.now)
  return h
}

export const useHealth = () => useQuery({ queryKey: ['health'], queryFn: fetchHealth, refetchInterval: 60_000 })

/** Admins only (P09B): other users get 403, so they pass `enabled` false. */
export const useSystem = (enabled = true) =>
  useQuery({ queryKey: ['system'], queryFn: () => api<SystemInfo>('/system'), refetchInterval: 120_000, enabled })

export const useOnboarding = () =>
  // staleTime 0: the card re-reads on every visit, so a trade or alert logged elsewhere ticks it
  useQuery({ queryKey: ['onboarding'], queryFn: () => api<OnboardingResponse>('/onboarding'), staleTime: 0 })

/** History on a house (default: the home house); it grows by an hour per snapshot. */
export const useReadiness = (house?: number) =>
  useQuery({
    queryKey: ['readiness', house ?? null],
    queryFn: () => api<ReadinessResponse>(`/readiness${house != null ? `?house=${house}` : ''}`),
    staleTime: 10 * 60_000,
  })

export const useSettings = () => useQuery({ queryKey: ['settings'], queryFn: () => api<SettingsResponse>('/settings') })

/**
 * After a settings save: mark every cached answer but the settings themselves and the
 * session as out of date. Almost every page reads the settings on the server: the budget
 * and the risk profile size the plan and the opportunities, the profile sets the sell
 * advice of the positions, the home house is the house of every request that names none
 * (market, item, crafting, readiness), the characters decide the crafting table. A list
 * of keys here was incomplete twice; only queries on screen are fetched again at once.
 */
export function settingsSaved(qc: QueryClient): void {
  void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'settings' && q.queryKey[0] !== 'session' })
  dropAddonInbox(qc)
}

/** Market data changes hourly; refetch every five minutes so a new snapshot shows up. */
const MARKET_REFRESH = 5 * 60_000

export const useMarket = (params: string) =>
  useQuery({
    queryKey: ['market', params],
    queryFn: () => api<MarketResponse>(`/market?${params}`),
    placeholderData: keepPreviousData,
    refetchInterval: MARKET_REFRESH,
  })

export const useClasses = (house: number | null) =>
  useQuery({
    queryKey: ['market-classes', house],
    queryFn: () => api<{ items: ClassOption[] }>(`/market/classes${house ? `?house=${house}` : ''}`),
    staleTime: 30 * 60_000,
  })

export const useItemSearch = (q: string) =>
  useQuery({
    queryKey: ['search', q],
    queryFn: () => api<{ items: SearchItem[] }>(`/items/search?q=${encodeURIComponent(q)}&limit=12`),
    enabled: q.trim().length >= 2,
    staleTime: 60_000,
  })

const houseQ = (house: number | null) => (house ? `house=${house}` : '')

export const useSku = (sku: number, house: number | null) =>
  useQuery({
    queryKey: ['sku', sku, house],
    queryFn: () => api<SkuDetail>(`/sku/${sku}?${houseQ(house)}`),
    refetchInterval: MARKET_REFRESH,
  })

export const useSkuHistory = (sku: number, house: number | null, from: string | null) =>
  useQuery({
    queryKey: ['sku-history', sku, house, from],
    queryFn: () => api<HistoryResponse>(`/sku/${sku}/history?${houseQ(house)}${from ? `&from=${encodeURIComponent(from)}` : ''}`),
    placeholderData: keepPreviousData,
    refetchInterval: MARKET_REFRESH,
  })

export const useSkuBook = (sku: number, house: number | null) =>
  useQuery({
    queryKey: ['sku-book', sku, house],
    queryFn: () => api<BookResponse>(`/sku/${sku}/book?${houseQ(house)}&limit=200`),
    refetchInterval: MARKET_REFRESH,
  })

export const useSkuHouses = (sku: number) =>
  useQuery({
    queryKey: ['sku-houses', sku],
    queryFn: () => api<{ items: HouseRow[]; snapshot_ts: string | null }>(`/sku/${sku}/houses`),
    refetchInterval: MARKET_REFRESH,
  })

/** The seasonal profile changes once a day; the forecast every hour. */
export const useSkuSeasonality = (sku: number, house: number | null) =>
  useQuery({
    queryKey: ['sku-seasonality', sku, house],
    queryFn: () => api<SeasonalityResponse>(`/sku/${sku}/seasonality?${houseQ(house)}`),
    staleTime: 30 * 60_000,
  })

export const useSkuForecast = (sku: number, house: number | null) =>
  useQuery({
    queryKey: ['sku-forecast', sku, house],
    queryFn: () => api<ForecastResponse>(`/sku/${sku}/forecast?${houseQ(house)}`),
    refetchInterval: MARKET_REFRESH,
  })

/** Opportunities are regenerated after each snapshot (spec 07 section 7). */
export const useOpportunities = (params: string, enabled = true) =>
  useQuery({
    queryKey: ['opportunities', params],
    queryFn: () => api<OpportunitiesResponse>(`/opportunities?${params}`),
    placeholderData: keepPreviousData,
    refetchInterval: MARKET_REFRESH,
    enabled,
  })

export const usePlan = (enabled = true) =>
  useQuery({ queryKey: ['plan'], queryFn: () => api<PlanResponse>('/plan'), refetchInterval: MARKET_REFRESH, enabled })

/** The logged-in user; a 401 means not logged in. */
export const useSession = () =>
  useQuery({ queryKey: ['session'], queryFn: () => api<SessionResponse>('/session'), retry: false, staleTime: 60_000 })

/** Whether to show what still has to be tried in the game: "Get the addon" and "Copy for TSM".
 * Only the admin sees them until one evening of play has settled the checks C6, C8, C9, C11
 * and C12 (docs/plan/FACTS.md section 5). To give them to everyone, delete this hook and every
 * condition on it, and correct the help texts that `grep -rin "in trial" src/help` finds. */
export const useAddonTrial = () => useSession().data?.user.is_admin ?? false

export const useAdminUsers = () =>
  useQuery({ queryKey: ['admin-users'], queryFn: () => api<{ items: AdminUser[]; total: number }>('/admin/users') })

export const useAdminUser = (id: number) =>
  useQuery({ queryKey: ['admin-user', id], queryFn: () => api<AdminUserView>(`/admin/users/${id}`) })

/** Fetched on the first hover of an item link; tooltips change rarely. */
export const useTooltip = (sku: number, enabled: boolean) =>
  useQuery({
    queryKey: ['tooltip', sku],
    queryFn: () => api<TooltipResponse>(`/sku/${sku}/tooltip`),
    enabled,
    staleTime: 60 * 60_000,
  })

/** The crafting job runs after each snapshot of the home house (spec 08 section 4). */
export const useCrafting = (params: string) =>
  useQuery({
    queryKey: ['crafting', params],
    queryFn: () => api<CraftingResponse>(`/crafting?${params}`),
    placeholderData: keepPreviousData,
    refetchInterval: MARKET_REFRESH,
  })

export const useRecipe = (id: number, house: number | null) =>
  useQuery({
    queryKey: ['recipe', id, house],
    queryFn: () => api<RecipeDetail>(`/recipes/${id}?${houseQ(house)}`),
    refetchInterval: MARKET_REFRESH,
  })

export const useItemRecipes = (itemId: number | null, house: number | null) =>
  useQuery({
    queryKey: ['item-recipes', itemId, house],
    queryFn: () => api<ItemRecipesResponse>(`/items/${itemId}/recipes?${houseQ(house)}`),
    enabled: itemId != null,
    staleTime: MARKET_REFRESH,
  })

// ------------------------------------------------------------------ P10 ledger

/** `?user=` lets an admin read another user's ledger (P09B decision 2). */
const asUser = (user?: number) => (user != null ? `user=${user}` : '')

export const useTrades = (params: string, user?: number) =>
  useQuery({
    queryKey: ['ledger', 'trades', params, user],
    queryFn: () => api<TradesResponse>(`/trades?${[params, asUser(user)].filter(Boolean).join('&')}`),
    placeholderData: keepPreviousData,
  })

export const usePositions = (user?: number) =>
  useQuery({
    queryKey: ['ledger', 'positions', user],
    queryFn: () => api<PositionsResponse>(`/positions?${asUser(user)}`),
    refetchInterval: MARKET_REFRESH,
  })

export const usePnl = (group: PnlGroup, from: string | null, user?: number) =>
  useQuery({
    queryKey: ['ledger', 'pnl', group, from, user],
    queryFn: () => api<PnlResponse>(`/pnl?group=${group}${from ? `&from=${from}` : ''}&${asUser(user)}`),
  })

export const useNetworth = (user?: number) =>
  useQuery({ queryKey: ['ledger', 'networth', user], queryFn: () => api<NetworthResponse>(`/networth?${asUser(user)}`) })

export const useBacktests = () => useQuery({ queryKey: ['backtests'], queryFn: () => api<BacktestList>('/backtests') })

export const useBacktest = (id: number | undefined) =>
  useQuery({ queryKey: ['backtests', id], queryFn: () => api<Backtest>(`/backtests/${id}`), enabled: id != null, placeholderData: keepPreviousData })

export const useModelQuality = () => useQuery({ queryKey: ['model-quality'], queryFn: () => api<ModelQuality>('/model-quality') })

export const useAdviceScores = (user?: number) =>
  useQuery({ queryKey: ['ledger', 'scores', user], queryFn: () => api<AdviceScoresResponse>(`/advice-scores?${asUser(user)}`) })

/** A ledger write changes positions, profit, the plan (position caps, sells), the
 * opportunities (units others bought) and what a recipe's page recommends (a craft starts its
 * cooldown); refetch all of them. The "getting started" card
 * ticks "Log your first trade" and "Enter the gold you have" from the ledger and the
 * wallet, so its answer is out of date too. */
export function useLedgerWrite<T, V>(fn: (v: V) => Promise<T>) {
  const qc = useQueryClient()
  return useMutation({ mutationFn: fn, onSuccess: () => ledgerChanged(qc) })
}

/** What a change of the ledger makes old. */
function ledgerChanged(qc: QueryClient): void {
  // `recipe`: its recommendation and cooldown. `admin-user`: an admin's view of a plan, their own too
  for (const key of ['ledger', 'plan', 'opportunities', 'crafting', 'recipe', 'admin-user', 'onboarding']) void qc.invalidateQueries({ queryKey: [key] })
  dropAddonInbox(qc)
}

// ------------------------------------------------------------------ P11 alerts

export const useAlerts = () => useQuery({ queryKey: ['alerts', 'rules'], queryFn: () => api<AlertsResponse>('/alerts') })

/** Newest events first; `before` pages back by event id. Built-in alerts are evaluated
 * every five minutes, so the list and the banner refetch on that clock. */
export const useAlertEvents = (limit: number, before: number | null = null) =>
  useQuery({
    queryKey: ['alerts', 'events', limit, before],
    queryFn: () => api<AlertEventsResponse>(`/alerts/events?limit=${limit}${before != null ? `&before=${before}` : ''}`),
    placeholderData: keepPreviousData,
    refetchInterval: MARKET_REFRESH,
  })

/** A rule write changes the rule list and possibly the events, and the first rule ticks
 * "Set your first alert" on the "getting started" card. */
export function useAlertWrite<T, V>(fn: (v: V) => Promise<T>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      for (const key of ['alerts', 'onboarding']) void qc.invalidateQueries({ queryKey: [key] })
    },
  })
}

/** P12: the values the help articles name (the code's constants); they change with a deploy. */
export const useHelpValues = () =>
  useQuery({ queryKey: ['help-values'], queryFn: () => api<{ values: Record<string, string> }>('/help/values'), staleTime: Infinity })

/** P12: problem reports for the admin panel (`resolved`: null = all). */
export const useAdminFeedback = (resolved: boolean | null = null) =>
  useQuery({
    queryKey: ['admin-feedback', resolved],
    queryFn: () => api<FeedbackResponse>(`/admin/feedback${resolved == null ? '' : `?resolved=${resolved}`}`),
  })

/** The 7-day price lines of the rows on screen (P14): one request per house for the skus
 * shown. `get(house, sku)` gives a row's points (undefined while loading or without
 * history); `span` is the x range of a week. */
export function useSparks(rows: readonly { house: number; sku: number }[]) {
  const byHouse = new Map<number, number[]>()
  for (const r of rows) {
    const list = byHouse.get(r.house) ?? []
    if (!list.includes(r.sku)) list.push(r.sku)
    byHouse.set(r.house, list)
  }
  const houses = [...byHouse.keys()].sort((a, b) => a - b)
  const results = useQueries({
    queries: houses.map((h) => {
      const skus = [...byHouse.get(h)!].sort((a, b) => a - b).slice(0, 200)
      return {
        queryKey: ['sparks', h, skus.join(',')],
        queryFn: () => api<SparksResponse>(`/sparks?house=${h}&skus=${skus.join(',')}`),
        staleTime: MARKET_REFRESH,
        placeholderData: keepPreviousData,
      }
    }),
  })
  const first = results.find((r) => r.data)?.data
  const span: [number, number] = [0, first ? (first.days * 24) / first.bucket_hours - 1 : 41]
  return {
    span,
    get: (house: number, sku: number) => results[houses.indexOf(house)]?.data?.series[String(sku)],
  }
}

// ------------------------------------------------------------------ P18 import of the addon's file

const ADDON_INBOX = { queryKey: ['addon', 'inbox'], queryFn: () => api<AddonInbox>('/addon/inbox'), gcTime: Infinity }
const ADDON_CHOICES = ['addon-choices']

/** What the addon's file holds for the ledger. The user works through this list, so it must not
 * change under their hands: `static` keeps focus, clock and new snapshots away. `useAddonWrite`
 * asks for a new one. */
export const useAddonInbox = () => useQuery({ ...ADDON_INBOX, staleTime: 'static' })

/** A `static` query is not renewed by marking it as old. So a list that no page shows is dropped,
 * and the import page loads it when it opens the next time. */
const dropAddonInbox = (qc: QueryClient) => qc.removeQueries({ queryKey: ADDON_INBOX.queryKey, type: 'inactive' })

/** Loads the list again. One that is under way is stopped: it may be older than the last write.
 * When it fails, the page says so in place of the list. */
async function renewAddonInbox(qc: QueryClient): Promise<void> {
  await qc.cancelQueries({ queryKey: ADDON_INBOX.queryKey })
  await qc.fetchQuery({ ...ADDON_INBOX, staleTime: 0 }).catch(() => {})
}

/** The list that the server has now. Undefined when it could not be loaded: the data is that of the one before. */
export function addonList(qc: QueryClient): AddonInbox | undefined {
  const now = qc.getQueryState<AddonInbox>(ADDON_INBOX.queryKey)
  return now?.status === 'success' ? now.data : undefined
}

/** A request to the import; it counts as done when the new list is there. They go one after the
 * other, because the server refuses a second one while it works. Without a network it fails at
 * once: by itself it would wait without a word, and book when nobody is looking. `writes`: false
 * for a check. */
export function useAddonWrite<T, V = void>(
  fn: (v: V) => Promise<T>,
  { writes = true, ...then }: { writes?: boolean } & Pick<UseMutationOptions<T, Error, V>, 'onMutate' | 'onSuccess' | 'onError'> = {},
) {
  const qc = useQueryClient()
  // A button turns grey a moment after the click. The second of two quick ones would ask for what is
  // done by then, and be refused right beside the good news.
  const under = useRef(false)
  const { mutate, ...mutation } = useMutation({
    ...then,
    mutationFn: async (v: V) => {
      try {
        const answer = await fn(v)
        if (writes) {
          ledgerChanged(qc)
          await renewAddonInbox(qc)
        }
        return answer
      } catch (e) {
        // What it names is not there any more: the list on the page is an old one.
        if (e instanceof ApiError && (e.status === 404 || e.status === 409)) await renewAddonInbox(qc)
        throw e
      } finally {
        under.current = false
      }
    },
    scope: { id: 'addon' },
    networkMode: 'always',
    meta: OWN_ERROR,
  })
  return {
    ...mutation,
    mutate: (v: V) => {
      if (under.current) return
      under.current = true
      mutate(v)
    },
  }
}

/** The user's choices in that list and how to change them. They stand beside the list in the query
 * cache, so they outlive the page and end with the session. Read from the cache and not with
 * `useQuery`, which tells of a change a moment too late for a text field: its cursor would jump. */
export function useAddonChoices() {
  const qc = useQueryClient()
  const choices = useSyncExternalStore(
    // Of the others the cache tells too, and also while another component is being rendered.
    useCallback((changed) => qc.getQueryCache().subscribe(({ query }) => query.queryKey[0] === ADDON_CHOICES[0] && changed()), [qc]),
    () => qc.getQueryData<Choices>(ADDON_CHOICES) ?? NO_CHOICES,
  )
  const change = useCallback(
    (to: (now: Choices) => Choices) => {
      qc.setQueryDefaults(ADDON_CHOICES, { gcTime: Infinity })
      qc.setQueryData<Choices>(ADDON_CHOICES, (now) => to(now ?? NO_CHOICES))
    },
    [qc],
  )
  return [choices, change] as const
}
