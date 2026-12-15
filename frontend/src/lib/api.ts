// Typed client for the FastAPI backend (spec 09 section 1). Errors are `{"error": "..."}`.
// A 401 on any call except login sends the browser to /login.

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onUnauthorized: (() => void) | null = null
export function setUnauthorizedHandler(fn: (() => void) | null): void {
  onUnauthorized = fn
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init
  const res = await fetch(`/api${path}`, {
    credentials: 'same-origin',
    ...rest,
    headers: {
      Accept: 'application/json',
      ...(json !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...headers,
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  })
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`
    try {
      const body = (await res.json()) as { error?: string }
      if (body.error) message = body.error
    } catch {
      // not JSON (a proxy error page); keep the status text
    }
    if (res.status === 401 && path !== '/login') onUnauthorized?.()
    throw new ApiError(res.status, message)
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
  collector_stale: boolean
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

export interface UserSettings {
  home_house: number
  budget: number
  risk_profile: RiskProfile
  time_zone: string
}

export interface SettingsResponse {
  settings: UserSettings
  defaults: UserSettings
  options: { home_house: number[]; risk_profile: RiskProfile[] }
}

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
}

export const HOUSE_NAMES: Record<number, string> = { 111: 'Alliance', 114: 'Horde', 117: 'Blackwater' }

export function streamName(house: number, kind: Kind): string {
  return `${HOUSE_NAMES[house] ?? house} ${kind}`
}
