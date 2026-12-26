import { AlertTriangle, ChevronDown } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { GameTrades } from '@/components/addon/GameTrades'
import { DailyPlan } from '@/components/DailyPlan'
import { GoldAmount } from '@/components/GoldAmount'
import { GettingStarted } from '@/components/onboarding/GettingStarted'
import { DataReadiness } from '@/components/Readiness'
import { SnapshotAge } from '@/components/SnapshotAge'
import { AreaLine } from '@/components/Sparkline'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { BUILTIN_LABEL } from '@/lib/alerts'
import { streamName } from '@/lib/api'
import { ageMinutes, formatDuration, formatInt, formatPct, formatTime } from '@/lib/format'
import { useNow } from '@/lib/hooks'
import { daysBefore, valuedPart } from '@/lib/ledger'
import { useAlertEvents, useHealth, useNetworth, useOnboarding, usePlan, usePnl, usePositions, useReadiness, useSession, useSystem } from '@/lib/queries'
import { cn } from '@/lib/utils'
import { EventList } from '@/pages/Alerts'
import { AtCost } from '@/pages/Inventory'

function NextExpected({ ts }: { ts?: string }) {
  const now = useNow()
  const m = ageMinutes(ts, now)
  if (m == null) return <span className="text-muted">–</span>
  // ageMinutes is negative while the snapshot is still in the future.
  if (m < 0) return <span>next {formatDuration(m)}</span>
  return <span className={m > 15 ? 'text-warn' : 'text-muted'}>due {formatDuration(m)} ago</span>
}

/** The five newest alerts (P11). */
function RecentAlerts() {
  const events = useAlertEvents(5)
  return (
    <Card data-testid="dashboard-alerts">
      <CardHeader className="flex-row items-center justify-between gap-2">
        <CardTitle>Recent alerts</CardTitle>
        <Button size="sm" variant="secondary" asChild>
          <Link to="/alerts">All alerts</Link>
        </Button>
      </CardHeader>
      <CardContent>
        {events.data ? <EventList events={events.data.events} empty="No alerts yet. Set some up on the Alerts page." /> : <Skeleton className="h-32" />}
      </CardContent>
    </Card>
  )
}

/** While a built-in alert holds (admins) or the collector is stale (everyone). */
function AlertBanner() {
  const d = useAlertEvents(5).data
  if (!d || (!d.stale && d.active.length === 0)) return null
  const kinds = [...new Set(d.active.map((a) => a.kind))]
  return (
    <div role="alert" data-testid="alert-banner" className="flex flex-wrap items-center gap-2.5 rounded-lg bg-neg/10 px-4 py-3 text-sm">
      <AlertTriangle className="size-4 shrink-0 text-neg" />
      {kinds.length > 0 ? (
        <span>Active: {kinds.map((k) => BUILTIN_LABEL[k] ?? k).join('; ')}.</span>
      ) : (
        <span>No new market data for over 100 minutes: prices and recommendations may be stale.</span>
      )}
      {kinds.length > 0 && (
        <Link to="/alerts" className="ml-auto font-medium text-neg hover:underline">
          Details
        </Link>
      )}
    </div>
  )
}

function Profit({ label, copper }: { label: string; copper: number | null | undefined }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="text-label font-medium text-muted">{label}</span>
      <GoldAmount copper={copper} signed compact className="text-[19px] font-semibold tracking-[-0.02em] md:text-big" />
    </div>
  )
}

/** Realized profit today, 7 and 30 days (realm days) and net worth with its line (P10). */
export function ProfitCard() {
  const pnl = usePnl('day', null)
  const pos = usePositions()
  const worth = useNetworth()
  const d = pnl.data
  const since = (n: number) => (d ? d.rows.filter((r) => String(r.key) >= daysBefore(d.to, n - 1)).reduce((a, r) => a + r.profit, 0) : null)
  const line = (worth.data?.points ?? []).filter((p) => p.total != null).map((p, i) => [i, p.total as number] as const)
  return (
    <Card data-testid="dashboard-profit">
      <CardHeader className="flex-row items-center justify-between gap-2">
        <CardTitle>Profit and net worth</CardTitle>
        <Button size="sm" variant="secondary" asChild>
          <Link to="/inventory">Inventory</Link>
        </Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
          <Profit label="Realized today" copper={since(1)} />
          <Profit label="7 days" copper={since(7)} />
          <Profit label="30 days" copper={d?.total} />
        </div>
        <div>
          <div className="flex flex-col gap-1">
            <span className="text-label font-medium text-muted">
              Net worth · {pos.data && !pos.data.wallet.set ? 'enter your wallet gold on the Inventory page' : `${formatInt(pos.data?.items.length ?? 0)} positions`}
            </span>
            <GoldAmount copper={pos.data?.net_worth} compact className="text-[19px] font-semibold tracking-[-0.02em] md:text-big" />
            {/* Positions without a market price count at what was paid: say how much of the
                number that is, as the Inventory tile does. */}
            {pos.data && pos.data.net_worth != null && valuedPart(pos.data.totals.liquidation_at_cost, pos.data.totals.cost_basis) !== 'all' && (
              <span className="text-xs text-muted" data-testid="networth-at-cost">
                <AtCost copper={pos.data.totals.liquidation_at_cost} why="not listed now" />
              </span>
            )}
          </div>
          {line.length >= 2 && <AreaLine points={line} height={96} label={`Net worth over ${line.length} days`} className="mt-3" />}
        </div>
      </CardContent>
    </Card>
  )
}

/** One figure of the system line. `wrap`: a sentence that is longer than a phone is wide
 * breaks into lines there; without it the line ran past the card and its end was cut off. */
function Item({ children, wrap = false }: { children: React.ReactNode; wrap?: boolean }) {
  return <span className={cn(wrap ? 'min-w-0' : 'whitespace-nowrap', 'text-muted [&_b]:font-medium [&_b]:text-text')}>{children}</span>
}

/** System health in one line at the bottom: the collector for everyone, and for admins
 * disk, jobs and item coverage (from the admin-only /api/system). It opens to the streams. */
function SystemStrip() {
  const health = useHealth()
  const isAdmin = useSession().data?.user.is_admin ?? false
  const system = useSystem(isAdmin)
  const [open, setOpen] = useState(false)
  const h = health.data
  const s = system.data
  if (!h) return <Skeleton className="h-14" />
  const fresh = h.streams.filter((x) => x.age_minutes != null && x.age_minutes < 75).length
  return (
    <Card data-testid="dashboard-system" className="text-table">
      <div className="flex flex-wrap items-center gap-x-7 gap-y-2 px-4 py-3.5 md:px-6">
        <span className="font-semibold">{isAdmin ? 'System' : 'Market data'}</span>
        <Item wrap>
          <span className={cn('mr-2 inline-block size-1.5 rounded-full align-middle', h.collector_stale ? 'bg-neg' : 'bg-pos')} />
          Collector <b>{h.collector_stale ? `stale: ${h.stale_streams.length} of ${h.streams.length} streams without a new snapshot for ${h.stale_after_minutes} min` : 'healthy'}</b>
        </Item>
        <Item>
          <b>
            {fresh} of {h.streams.length}
          </b>{' '}
          streams fresh
        </Item>
        {isAdmin && s && (
          <>
            <Item>
              Disk <b>{s.disk.used_pct ?? '–'}%</b> used
            </Item>
            <Item>
              <b>{formatInt(s.jobs.reduce((n, j) => n + j.failed_24h, 0))}</b> failed jobs in 24 h
            </Item>
            <Item>
              <b>{formatPct(s.coverage.share_qty_named ?? s.coverage.share_skus_named, 1)}</b> of listings named
            </Item>
          </>
        )}
        <span className="ml-auto flex items-center gap-1">
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            Streams <ChevronDown className={cn('transition-transform duration-150', open && 'rotate-180')} />
          </Button>
          {isAdmin && (
            <Button size="sm" variant="ghost" asChild>
              <Link to="/system" className="text-accent-ink!">
                Open System
              </Link>
            </Button>
          )}
        </span>
      </div>
      {open && (
        <ul className="grid gap-x-10 px-4 pb-4 md:grid-cols-2 md:px-6" data-testid="streams">
          {h.streams.map((x) => (
            <li key={`${x.house_id}-${x.kind}`} className="flex items-center justify-between gap-3 border-t border-line py-2.5">
              <span className="min-w-0">
                <span className="block font-medium">{streamName(x.house_id, x.kind)}</span>
                <span className="block text-label text-muted">
                  {x.latest_ts ? `${formatTime(x.latest_ts)} · ${formatInt(x.n_rows ?? null)} rows · ` : ''}
                  <NextExpected ts={x.next_expected_ts} />
                </span>
              </span>
              <SnapshotAge ts={x.latest_ts} label="" />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

/** "Getting started" until it is done or hidden, and the price-history milestones while
 * one is still ahead; once the history is complete that card has nothing left to say. */
function Onboarding() {
  const card = useOnboarding().data?.show_card ?? false
  const readiness = useReadiness().data
  const waiting = readiness != null && readiness.next != null
  if (!card && !waiting) return null
  return (
    <div className={cn('grid gap-5', card && waiting && 'xl:grid-cols-[2fr_1fr]')}>
      <GettingStarted />
      {waiting && <DataReadiness />}
    </div>
  )
}

export function DashboardPage() {
  const plan = usePlan()
  return (
    <div className="flex flex-col gap-5">
      <DailyPlan>
        <AlertBanner />
        <GameTrades ts={plan.data?.addon_ts} />
        <Onboarding />
      </DailyPlan>
      <div className="grid gap-5 xl:grid-cols-2">
        <ProfitCard />
        <RecentAlerts />
      </div>
      <SystemStrip />
    </div>
  )
}
