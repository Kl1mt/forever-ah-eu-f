import type { ColumnDef } from '@tanstack/react-table'
import { AlertTriangle } from 'lucide-react'
import { DailyPlan } from '@/components/DailyPlan'
import { GettingStarted } from '@/components/onboarding/GettingStarted'
import { DataReadiness } from '@/components/Readiness'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { Button } from '@/components/ui/button'
import { Link } from 'react-router'
import { PageHeader } from '@/components/Layout'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { streamName, type StreamHealth } from '@/lib/api'
import { ageMinutes, formatBytes, formatDuration, formatInt, formatPct, formatTime } from '@/lib/format'
import { useNow } from '@/lib/hooks'
import { daysBefore } from '@/lib/ledger'
import { BUILTIN_LABEL } from '@/lib/alerts'
import { useAlertEvents, useHealth, usePnl, usePositions, useSession, useSystem } from '@/lib/queries'
import { EventList } from '@/pages/Alerts'

function NextExpected({ ts }: { ts?: string }) {
  const now = useNow()
  const m = ageMinutes(ts, now)
  if (m == null) return <span className="text-muted-foreground">–</span>
  // ageMinutes is negative while the snapshot is still in the future.
  if (m < 0) return <span>{formatDuration(m)}</span>
  return <span className={m > 15 ? 'text-warn' : 'text-muted-foreground'}>due {formatDuration(m)} ago</span>
}

const streamColumns: ColumnDef<StreamHealth, unknown>[] = [
  { id: 'stream', header: 'Stream', accessorFn: (s) => streamName(s.house_id, s.kind), enableHiding: false },
  { id: 'latest', header: 'Latest snapshot', accessorFn: (s) => s.latest_ts, cell: ({ row }) => formatTime(row.original.latest_ts) },
  { id: 'age', header: 'Age', accessorFn: (s) => s.age_minutes ?? null, cell: ({ row }) => <SnapshotAge ts={row.original.latest_ts} label="" /> },
  { id: 'next', header: 'Next expected', accessorFn: (s) => s.next_expected_ts, cell: ({ row }) => <NextExpected ts={row.original.next_expected_ts} /> },
  { id: 'rows', header: 'Rows', accessorFn: (s) => s.n_rows ?? null, cell: ({ getValue }) => formatInt(getValue() as number | null), meta: { numeric: true } },
  { id: 'n24', header: 'Snapshots 24 h', accessorFn: (s) => s.snapshots_24h ?? 0, meta: { numeric: true } },
  {
    id: 'flows',
    header: 'Flows',
    accessorFn: (s) => s.flows_done,
    cell: ({ row }) =>
      row.original.latest_ts == null ? null : row.original.flows_done ? <Badge variant="ok">yes</Badge> : <Badge variant="outline">no</Badge>,
  },
]

function Stat({ label, value, sub }: { label: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="tabular text-lg font-semibold">{value}</span>
      {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
    </div>
  )
}

/** The five newest alerts (P11). */
function RecentAlerts() {
  const events = useAlertEvents(5)
  return (
    <Card data-testid="dashboard-alerts">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle>Recent alerts</CardTitle>
        <Button size="sm" variant="ghost" asChild>
          <Link to="/alerts">Alerts</Link>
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
    <div role="alert" data-testid="alert-banner" className="flex flex-wrap items-center gap-2 rounded-lg border border-destructive/50 bg-destructive/10 px-3 py-2 text-sm">
      <AlertTriangle className="size-4 text-destructive" />
      {kinds.length > 0 ? (
        <span>
          Active: {kinds.map((k) => BUILTIN_LABEL[k] ?? k).join('; ')}.
        </span>
      ) : (
        <span>No new market data for over 100 minutes: prices and recommendations may be stale.</span>
      )}
      {kinds.length > 0 && (
        <Link to="/alerts" className="ml-auto underline">
          details
        </Link>
      )}
    </div>
  )
}

/** Realized profit today, 7 and 30 days (realm days) and net worth (P10). */
function ProfitCard() {
  const pnl = usePnl('day', null)
  const pos = usePositions()
  const d = pnl.data
  const since = (n: number) => (d ? d.rows.filter((r) => String(r.key) >= daysBefore(d.to, n - 1)).reduce((a, r) => a + r.profit, 0) : null)
  return (
    <Card data-testid="dashboard-profit">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle>Profit and net worth</CardTitle>
        <Button size="sm" variant="ghost" asChild>
          <Link to="/inventory">Inventory</Link>
        </Button>
      </CardHeader>
      <CardContent className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Stat label="Realized today" value={<GoldAmount copper={since(1)} signed />} />
        <Stat label="7 days" value={<GoldAmount copper={since(7)} signed />} />
        <Stat label="30 days" value={<GoldAmount copper={d?.total} signed />} />
        <Stat
          label="Net worth"
          value={<GoldAmount copper={pos.data?.net_worth} compact />}
          sub={pos.data && !pos.data.wallet.set ? 'enter your wallet gold' : `${formatInt(pos.data?.items.length ?? 0)} positions`}
        />
      </CardContent>
    </Card>
  )
}

export function DashboardPage() {
  const health = useHealth()
  // Coverage, disk and jobs come from the admin-only /api/system (P09B).
  const isAdmin = useSession().data?.user.is_admin ?? false
  const system = useSystem(isAdmin)
  const h = health.data
  const s = system.data
  const fresh = h?.streams.filter((x) => x.age_minutes != null && x.age_minutes < 75).length ?? 0
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="Dashboard">
        <SnapshotAge ts={h?.snapshot_ts} label="market data" />
      </PageHeader>

      <AlertBanner />

      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <GettingStarted />
        <DataReadiness />
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader>
            <CardTitle>Collector</CardTitle>
          </CardHeader>
          <CardContent>
            {h ? (
              <Stat
                label={h.collector_stale ? `no new snapshot for ${h.stale_after_minutes} min` : 'collecting'}
                value={h.collector_stale ? <Badge variant="bad">stale</Badge> : <Badge variant="ok">healthy</Badge>}
                sub={`${fresh} of ${h.streams.length} streams under 75 min old`}
              />
            ) : (
              <Skeleton className="h-12" />
            )}
          </CardContent>
        </Card>
        {isAdmin && (
          <>
            <Card>
              <CardHeader>
                <CardTitle>Item coverage</CardTitle>
              </CardHeader>
              <CardContent>
                {s ? (
                  <Stat
                    label={s.coverage.share_qty_named != null ? 'listed quantity with a name' : 'skus with a name'}
                    value={formatPct(s.coverage.share_qty_named ?? s.coverage.share_skus_named, 2)}
                    sub={`${formatInt(s.coverage.items.total)} items, ${formatInt(s.coverage.skus)} skus, ${formatPct(s.coverage.share_skus_named)} named`}
                  />
                ) : (
                  <Skeleton className="h-12" />
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Disk</CardTitle>
              </CardHeader>
              <CardContent>
                {s ? (
                  <Stat
                    label={`${formatBytes(s.disk.free)} free of ${formatBytes(s.disk.total)}`}
                    value={`${s.disk.used_pct ?? '–'}% used`}
                    sub={`database ${formatBytes(s.database_bytes)}, archive ${formatBytes(s.archive_bytes.json + s.archive_bytes.norm)}`}
                  />
                ) : (
                  <Skeleton className="h-12" />
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Jobs</CardTitle>
              </CardHeader>
              <CardContent>
                {s ? (
                  <Stat
                    label="failed runs in 24 h"
                    value={s.jobs.reduce((n, j) => n + j.failed_24h, 0)}
                    sub={`pipeline version ${s.pipeline_version}`}
                  />
                ) : (
                  <Skeleton className="h-12" />
                )}
              </CardContent>
            </Card>
          </>
        )}
      </div>

      <DailyPlan />

      <Card>
        <CardHeader>
          <CardTitle>Data health per stream</CardTitle>
          <CardDescription>Blizzard publishes each stream about hourly; times are in your browser's time zone.</CardDescription>
        </CardHeader>
        <CardContent>
          {h ? (
            <>
              <ul className="flex flex-col divide-y rounded-lg border md:hidden">
                {h.streams.map((x) => (
                  <li key={`${x.house_id}-${x.kind}`} className="flex flex-col gap-1 px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">{streamName(x.house_id, x.kind)}</span>
                      <SnapshotAge ts={x.latest_ts} label="" />
                    </div>
                    <div className="flex justify-between text-xs text-muted-foreground">
                      <span>
                        {formatTime(x.latest_ts)} · {formatInt(x.n_rows ?? null)} rows
                      </span>
                      <NextExpected ts={x.next_expected_ts} />
                    </div>
                  </li>
                ))}
              </ul>
              <DataTable className="hidden md:flex" columns={streamColumns} data={h.streams} showFilter={false} pageSize={10} />
            </>
          ) : (
            <Skeleton className="h-48" />
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <ProfitCard />
        <RecentAlerts />
      </div>
    </div>
  )
}
