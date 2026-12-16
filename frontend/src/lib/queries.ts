import { keepPreviousData, useQuery } from '@tanstack/react-query'
import {
  api,
  type BookResponse,
  type ForecastResponse,
  type SeasonalityResponse,
  type ClassOption,
  type Health,
  type HistoryResponse,
  type HouseRow,
  type MarketResponse,
  type OpportunitiesResponse,
  type PlanResponse,
  type SearchItem,
  type SettingsResponse,
  type SkuDetail,
  type SystemInfo,
  type TooltipResponse,
} from '@/lib/api'

export const useHealth = () =>
  useQuery({ queryKey: ['health'], queryFn: () => api<Health>('/health'), refetchInterval: 60_000 })

export const useSystem = () =>
  useQuery({ queryKey: ['system'], queryFn: () => api<SystemInfo>('/system'), refetchInterval: 120_000 })

export const useSettings = () => useQuery({ queryKey: ['settings'], queryFn: () => api<SettingsResponse>('/settings') })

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

export const usePlan = () =>
  useQuery({ queryKey: ['plan'], queryFn: () => api<PlanResponse>('/plan'), refetchInterval: MARKET_REFRESH })

/** Fetched on the first hover of an item link; tooltips change rarely. */
export const useTooltip = (sku: number, enabled: boolean) =>
  useQuery({
    queryKey: ['tooltip', sku],
    queryFn: () => api<TooltipResponse>(`/sku/${sku}/tooltip`),
    enabled,
    staleTime: 60 * 60_000,
  })
