import { keepPreviousData, useQuery } from '@tanstack/react-query'
import type { ColumnDef, PaginationState, SortingState } from '@tanstack/react-table'
import { useMemo, useState } from 'react'
import { Chart } from '@/components/Chart'
import { DataTable } from '@/components/DataTable'
import { PageHeader } from '@/components/Layout'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { api, HOUSE_NAMES, type Diagnostic, type JobRun, type Paged, type SystemInfo } from '@/lib/api'
import { formatBytes, formatInt, formatTime } from '@/lib/format'
import { useSystem } from '@/lib/queries'

function StatusBadge({ status }: { status: JobRun['status'] | null }) {
  const v = status === 'ok' ? 'ok' : status === 'failed' ? 'bad' : status === 'running' ? 'warn' : 'outline'
  return <Badge variant={v}>{status ?? '–'}</Badge>
}

function summarize(result: Record<string, unknown>): string {
  const text = JSON.stringify(result)
  return text.length > 140 ? `${text.slice(0, 140)}…` : text
}

const diagColumns: ColumnDef<Diagnostic, unknown>[] = [
  { accessorKey: 'name', header: 'Name' },
  { id: 'house', header: 'House', accessorFn: (d) => (d.house_id == null ? 'all' : (HOUSE_NAMES[d.house_id] ?? String(d.house_id))) },
  {
    id: 'ok',
    header: 'Result',
    accessorFn: (d) => d.ok,
    cell: ({ row }) =>
      row.original.ok == null ? <Badge variant="outline">info</Badge> : row.original.ok ? <Badge variant="ok">ok</Badge> : <Badge variant="bad">check</Badge>,
  },
  { accessorKey: 'run_at', header: 'Run at', cell: ({ row }) => formatTime(row.original.run_at) },
  {
    id: 'detail',
    header: 'Detail',
    enableSorting: false,
    accessorFn: (d) => summarize(d.result),
    cell: ({ row }) => (
      <span className="block max-w-[28rem] truncate font-mono text-xs text-muted" title={JSON.stringify(row.original.result, null, 2)}>
        {summarize(row.original.result)}
      </span>
    ),
  },
]

type JobSummary = SystemInfo['jobs'][number]
const jobSummaryColumns: ColumnDef<JobSummary, unknown>[] = [
  { accessorKey: 'job', header: 'Job' },
  { id: 'status', header: 'Last status', accessorFn: (j) => j.last_status, cell: ({ row }) => <StatusBadge status={row.original.last_status} /> },
  { accessorKey: 'last_started_at', header: 'Last run', cell: ({ row }) => formatTime(row.original.last_started_at) },
  { accessorKey: 'last_duration_s', header: 'Duration (s)', meta: { numeric: true }, cell: ({ getValue }) => (getValue() as number | null)?.toFixed(1) ?? '–' },
  { accessorKey: 'failed_24h', header: 'Failed 24 h', meta: { numeric: true } },
]

const jobColumns: ColumnDef<JobRun, unknown>[] = [
  { accessorKey: 'started_at', header: 'Started', cell: ({ row }) => formatTime(row.original.started_at) },
  { accessorKey: 'job', header: 'Job' },
  { accessorKey: 'status', header: 'Status', cell: ({ row }) => <StatusBadge status={row.original.status} /> },
  { id: 'duration', accessorKey: 'duration_s', header: 'Duration (s)', meta: { numeric: true }, cell: ({ getValue }) => (getValue() as number | null)?.toFixed(2) ?? '–' },
  {
    id: 'detail',
    header: 'Detail',
    enableSorting: false,
    cell: ({ row }) => {
      const r = row.original
      const text = r.error ?? (r.detail ? summarize(r.detail) : '')
      return (
        <span className="block max-w-[28rem] truncate font-mono text-xs text-muted" title={text}>
          {text}
        </span>
      )
    },
  },
]

function JobRuns() {
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: 15 })
  const [sorting, setSorting] = useState<SortingState>([{ id: 'started_at', desc: true }])
  const [status, setStatus] = useState('')
  const sort = sorting[0]
  const params = new URLSearchParams({
    limit: String(pagination.pageSize),
    offset: String(pagination.pageIndex * pagination.pageSize),
    sort: sort?.id ?? 'started_at',
    order: sort?.desc === false ? 'asc' : 'desc',
  })
  if (status) params.set('status', status)
  const runs = useQuery({
    queryKey: ['jobs', params.toString()],
    queryFn: () => api<Paged<JobRun>>(`/jobs?${params}`),
    placeholderData: keepPreviousData,
  })
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between">
        <CardTitle infoTo="/help/admin#system" info="Every poll, pipeline run and daily job.">
          Job runs
        </CardTitle>
        <Select
          className="h-8 w-36"
          aria-label="Status filter"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value)
            setPagination((p) => ({ ...p, pageIndex: 0 }))
          }}
        >
          <option value="">all statuses</option>
          <option value="ok">ok</option>
          <option value="failed">failed</option>
          <option value="running">running</option>
          <option value="skipped">skipped</option>
        </Select>
      </CardHeader>
      <CardContent>
        <DataTable
          columns={jobColumns}
          data={runs.data?.items ?? []}
          server={{ rowCount: runs.data?.total ?? 0, pagination, onPaginationChange: setPagination, sorting, onSortingChange: setSorting }}
          empty={runs.isPending ? 'Loading…' : 'No job runs.'}
        />
      </CardContent>
    </Card>
  )
}

function Storage({ s }: { s: SystemInfo }) {
  const top = s.tables.slice(0, 8)
  const option = useMemo(
    () => ({
      grid: { left: 8, right: 24, top: 8, bottom: 8 },
      tooltip: { trigger: 'item' as const, valueFormatter: (v: unknown) => formatBytes(Number(v)) },
      xAxis: { type: 'value' as const, axisLabel: { formatter: (v: number) => formatBytes(v), hideOverlap: true }, splitNumber: 3 },
      yAxis: { type: 'category' as const, inverse: true, data: top.map((t) => t.table) },
      series: [{ type: 'bar' as const, data: top.map((t) => t.bytes), barMaxWidth: 18 }],
    }),
    [top],
  )
  return (
    <Card>
      <CardHeader>
        <CardTitle>Storage</CardTitle>
        <p className="text-label text-muted">
          Database {formatBytes(s.database_bytes)} · raw archive {formatBytes(s.archive_bytes.json)} · normalized {formatBytes(s.archive_bytes.norm)} · disk{' '}
          {s.disk.used_pct}% used ({formatBytes(s.disk.free)} free) · retention {s.retention.hourly_days} d hourly, {s.retention.raw_days} d raw
        </p>
      </CardHeader>
      <CardContent className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Chart option={option} height={Math.max(160, top.length * 30)} />
        <DataTable
          columns={[
            { accessorKey: 'table', header: 'Table' },
            { accessorKey: 'bytes', header: 'Size', meta: { numeric: true }, cell: ({ getValue }) => formatBytes(getValue() as number) },
            { accessorKey: 'rows_estimate', header: 'Rows (est.)', meta: { numeric: true }, cell: ({ getValue }) => formatInt(getValue() as number) },
          ]}
          data={s.tables}
          pageSize={8}
          showFilter={false}
        />
      </CardContent>
    </Card>
  )
}

function Performance({ s }: { s: SystemInfo }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle
          infoTo="/help/admin#system"
          info="Slowest API routes by their 95th percentile since the api started (last 500 calls each), and job durations over 7 days."
        >
          Performance
        </CardTitle>
      </CardHeader>
      <CardContent className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <DataTable
          columns={[
            { accessorKey: 'route', header: 'Route', cell: ({ row }) => `${row.original.method} ${row.original.route}` },
            { accessorKey: 'count', header: 'Calls', meta: { numeric: true }, cell: ({ getValue }) => formatInt(getValue() as number) },
            { accessorKey: 'p50_ms', header: 'p50 ms', meta: { numeric: true } },
            { accessorKey: 'p95_ms', header: 'p95 ms', meta: { numeric: true } },
            { accessorKey: 'max_ms', header: 'max ms', meta: { numeric: true } },
          ]}
          data={s.endpoints}
          showFilter={false}
          pageSize={10}
          empty="No API calls since the api started."
        />
        <DataTable
          columns={[
            { accessorKey: 'job', header: 'Job' },
            { accessorKey: 'runs', header: 'Runs', meta: { numeric: true }, cell: ({ getValue }) => formatInt(getValue() as number) },
            { accessorKey: 'p50_s', header: 'p50 s', meta: { numeric: true } },
            { accessorKey: 'p95_s', header: 'p95 s', meta: { numeric: true } },
            { accessorKey: 'max_s', header: 'max s', meta: { numeric: true } },
          ]}
          data={s.job_durations_7d}
          showFilter={false}
          pageSize={10}
          empty="No finished jobs in the last 7 days."
        />
      </CardContent>
    </Card>
  )
}

export function SystemPage() {
  const system = useSystem()
  const diags = useQuery({ queryKey: ['diagnostics'], queryFn: () => api<Paged<Diagnostic>>('/diagnostics?limit=200&sort=name&order=asc') })
  const s = system.data
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="System">
        {s && (
          <Badge variant="outline">
            pipeline v{s.pipeline_version} ·{' '}
            {s.snapshots_by_version.map((v) => `${formatInt(v.snapshots)} at v${v.pipeline_version ?? '?'}`).join(', ') || 'no snapshots'}
          </Badge>
        )}
      </PageHeader>
      <Card>
        <CardHeader>
          <CardTitle infoTo="/help/admin#system" info="Newest result per diagnostic and house (FACTS.md D1 to D4, lifecycle gate, coverage).">
            Diagnostics
          </CardTitle>
        </CardHeader>
        <CardContent>
          {diags.data ? <DataTable columns={diagColumns} data={diags.data.items} pageSize={10} empty="No diagnostics recorded yet." /> : <Skeleton className="h-40" />}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Jobs</CardTitle>
        </CardHeader>
        <CardContent>{s ? <DataTable columns={jobSummaryColumns} data={s.jobs} showFilter={false} pageSize={10} /> : <Skeleton className="h-32" />}</CardContent>
      </Card>
      <JobRuns />
      {s ? <Storage s={s} /> : <Skeleton className="h-64" />}
      {s ? <Performance s={s} /> : <Skeleton className="h-48" />}
    </div>
  )
}
