import { keepPreviousData, type QueryClient, useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  type Backtest,
  type BacktestList,
  type ModelQuality,
  type FeedbackResponse,
  type OnboardingResponse,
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

/** A ledger write changes positions, profit, the plan (position caps, sells) and the
 * opportunities (units others bought); refetch all of them. The "getting started" card
 * ticks "Log your first trade" and "Enter the gold you have" from the ledger and the
 * wallet, so its answer is out of date too. */
export function useLedgerWrite<T, V>(fn: (v: V) => Promise<T>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      for (const key of ['ledger', 'plan', 'opportunities', 'crafting', 'onboarding']) void qc.invalidateQueries({ queryKey: [key] })
    },
  })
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
