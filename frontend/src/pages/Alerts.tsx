import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { Pencil, Plus, Send, Trash2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { AlertRuleDialog, type AlertRuleInit } from '@/components/AlertRuleDialog'
import { DataTable } from '@/components/DataTable'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { Badge, Chip } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { api, streamName, type AlertEvent, type Kind, type AlertRule, type AlertsResponse } from '@/lib/api'
import { BUILTIN_LABEL, describeRule, EVENT_LABEL, eventLink } from '@/lib/alerts'
import { formatTime } from '@/lib/format'
import { useAlertEvents, useAlerts, useAlertWrite, useSession, useSettings } from '@/lib/queries'

function Delivery({ e }: { e: AlertEvent }) {
  if (e.delivered == null) return null
  if (e.delivered) return <Chip variant="ok">Discord</Chip>
  return <Chip variant="warn">Discord pending</Chip>
}

/** Events newest first: time, kind, the message, a link to the item. Shared with the Dashboard. */
export function EventList({ events, empty }: { events: AlertEvent[]; empty: string }) {
  if (events.length === 0) return <p className="text-sm text-muted">{empty}</p>
  return (
    <ul className="flex flex-col divide-y divide-line" data-testid="alert-events">
      {events.map((e) => {
        const link = eventLink(e)
        return (
          <li key={e.event_id} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1 py-3 first:pt-0 last:pb-0 md:grid-cols-[132px_minmax(0,1fr)_auto]">
            <span className="tabular text-table whitespace-nowrap text-muted max-md:order-2 max-md:text-right">{formatTime(e.fired_at)}</span>
            <div className="min-w-0 max-md:order-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <Chip variant={e.builtin ? 'bad' : 'default'}>{EVENT_LABEL[e.kind] ?? e.kind}</Chip>
                <Delivery e={e} />
              </div>
              <p className="mt-1 text-sm break-words whitespace-pre-line">{e.text}</p>
            </div>
            {link && (
              <Link to={link} className="self-start text-table font-medium text-accent-ink hover:underline max-md:order-3">
                item
              </Link>
            )}
          </li>
        )
      })}
    </ul>
  )
}

function RulesTable({ rules, onEdit }: { rules: AlertRule[]; onEdit: (init: AlertRuleInit) => void }) {
  // Only `mutate` and `isPending` go into the columns: the result object of a mutation is a
  // new one on every render, and with it as a dependency every cell was replaced each time.
  const { mutate: toggle, isPending: toggling } = useAlertWrite((r: AlertRule) => api<AlertRule>(`/alerts/${r.rule_id}`, { method: 'PUT', json: { enabled: !r.enabled } }))
  const { mutate: remove } = useAlertWrite((r: AlertRule) => api(`/alerts/${r.rule_id}`, { method: 'DELETE' }))
  const columns = useMemo<ColumnDef<AlertRule, unknown>[]>(
    () => [
      {
        id: 'item',
        header: 'Item',
        accessorFn: (r) => r.name ?? '',
        cell: ({ row: { original: r } }) =>
          r.params.sku_id != null ? (
            <ItemLink skuId={r.params.sku_id} name={r.name ?? `sku ${r.params.sku_id}`} quality={r.quality} icon={r.icon} suffix={r.suffix_name} />
          ) : (
            <span className="text-muted">{r.kind === 'position' ? 'all positions' : 'all items'}</span>
          ),
      },
      {
        id: 'when',
        header: 'Fires when',
        meta: { wide: true },
        accessorFn: (r) => describeRule(r),
        cell: ({ row: { original: r } }) => (
          <div className="flex min-w-56 flex-col whitespace-normal">
            <span>{describeRule(r)}</span>
            {r.params.note && <span className="text-xs text-muted">{r.params.note}</span>}
          </div>
        ),
      },
      {
        id: 'state',
        header: 'State',
        accessorFn: (r) => (r.enabled ? r.active : -1),
        cell: ({ row: { original: r } }) =>
          !r.enabled ? (
            <Badge variant="outline">off</Badge>
          ) : r.active > 0 ? (
            <Badge variant="warn" title="The condition holds now; the rule fires again after it has cleared">
              holding{r.active > 1 ? ` (${r.active})` : ''}
            </Badge>
          ) : (
            <Badge variant="ok">armed</Badge>
          ),
      },
      { id: 'last', header: 'Last fired', accessorKey: 'last_fired', cell: (c) => formatTime(c.getValue() as string | null) },
      {
        id: 'act',
        header: '',
        enableSorting: false,
        cell: ({ row: { original: r } }) => (
          <div className="flex justify-end gap-1">
            <Button size="sm" variant="outline" onClick={() => toggle(r, { onError: (e) => toast.error(e.message) })} disabled={toggling}>
              {r.enabled ? 'Turn off' : 'Turn on'}
            </Button>
            <Button size="icon" variant="ghost" aria-label="Edit alert" onClick={() => onEdit({ kind: r.kind, rule: r })}>
              <Pencil className="size-4" />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              aria-label="Delete alert"
              onClick={() => {
                if (window.confirm('Delete this alert?')) remove(r, { onSuccess: () => toast.success('Alert deleted'), onError: (e) => toast.error(e.message) })
              }}
            >
              <Trash2 className="size-4" />
            </Button>
          </div>
        ),
      },
    ],
    [toggle, toggling, remove, onEdit],
  )
  return <DataTable columns={columns} data={rules} showFilter={rules.length > 10} getRowId={(r) => String(r.rule_id)} empty="No alerts yet. Create one here, or use “Alert me” on an item or a position." />
}

function ChannelCard({ d }: { d: AlertsResponse }) {
  const qc = useQueryClient()
  const discordOn = useSettings().data?.settings.discord ?? true
  const [result, setResult] = useState<string | null>(null)
  const test = useMutation({
    mutationFn: () => api<{ event_id: number; discord: 'sent' | 'failed' | 'off' }>('/alerts/test', { method: 'POST' }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ['alerts', 'events'] })
      const text = {
        sent: 'Sent: check the Discord channel.',
        failed: 'Discord did not accept it; the server retries it with the next run. Check DISCORD_WEBHOOK_URL.',
        off: 'Stored in the history below. Discord is not configured on the server.',
      }[r.discord]
      setResult(text)
      if (r.discord === 'failed') toast.error(text)
      else toast.success(text)
    },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Card>
      <CardHeader>
        <CardTitle
          infoTo="/help/alerts"
          info={
            <>
              <p>Every alert shows up in the history below. Discord, when the server has it configured, is a channel shared by all users.</p>
              <p>
                Quiet hours, the daily plan times, the new-snapshot digest and whether your alerts go to Discord are on the{' '}
                <Link to="/settings" className="underline">
                  Settings page
                </Link>
                .
              </p>
            </>
          }
        >
          Channels
        </CardTitle>
        <p className="text-label text-muted">
          {d.discord ? 'Discord is configured: a channel shared by all users, your messages are prefixed with your name.' : 'Discord is not configured on the server (DISCORD_WEBHOOK_URL).'}
        </p>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={d.discord ? 'ok' : 'outline'}>Discord {d.discord ? 'on' : 'off'}</Badge>
          {d.discord && !discordOn && <Badge variant="warn">your alerts stay in the app</Badge>}
          <Button size="sm" variant="outline" onClick={() => test.mutate()} disabled={test.isPending}>
            <Send /> {test.isPending ? 'Sending…' : 'Send test message'}
          </Button>
        </div>
        {result && (
          <p className="text-xs text-muted" data-testid="test-result">
            {result}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** `111:commodities` as "Alliance commodities"; other subjects (job names) as they are. */
function subjectLabel(subject: string): string {
  const m = /^(\d+):(auctions|commodities)$/.exec(subject)
  return m ? streamName(Number(m[1]), m[2] as Kind) : subject
}

function BuiltinCard({ d }: { d: AlertsResponse }) {
  const events = useAlertEvents(1)
  const active = events.data?.active ?? []
  return (
    <Card>
      <CardHeader>
        <CardTitle infoTo="/help/alerts" info="Admins only. Checked by the API every five minutes, so a stopped worker is still reported.">
          Built-in alerts
        </CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col gap-1.5 text-sm" data-testid="builtin-rules">
          {(d.builtin ?? []).map((b) => {
            const now = active.filter((a) => a.kind === b.kind)
            return (
              <li key={b.kind} className="flex flex-wrap items-center gap-2">
                {now.length ? <Badge variant="bad">active</Badge> : <Badge variant="ok">{b.enabled ? 'clear' : 'off'}</Badge>}
                <span>{BUILTIN_LABEL[b.kind] ?? b.kind}</span>
                {now.map((a) => (
                  <span key={a.subject} className="text-xs text-muted">
                    {a.subject ? `${subjectLabel(a.subject)} ` : ''}since {formatTime(a.since)}
                  </span>
                ))}
              </li>
            )
          })}
        </ul>
      </CardContent>
    </Card>
  )
}

const PAGE = 50

function History() {
  // A stack of `before` cursors: the last one is the page shown.
  const [stack, setStack] = useState<(number | null)[]>([null])
  const before = stack[stack.length - 1]
  const events = useAlertEvents(PAGE, before)
  const d = events.data
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle infoTo="/help/alerts" info="Newest first, in your browser’s time zone.">
          History
        </CardTitle>
        <div className="flex gap-1">
          <Button size="sm" variant="outline" disabled={stack.length === 1} onClick={() => setStack((s) => s.slice(0, -1))}>
            Newer
          </Button>
          {/* While the next page loads, the page shown is still the last one: its cursor must not be pushed a second time. */}
          <Button size="sm" variant="outline" disabled={!d?.next_before || events.isPlaceholderData} onClick={() => d?.next_before && setStack((s) => [...s, d.next_before])}>
            Older
          </Button>
        </div>
      </CardHeader>
      <CardContent>{d ? <EventList events={d.events} empty="Nothing has fired yet." /> : <Skeleton className="h-48" />}</CardContent>
    </Card>
  )
}

export function AlertsPage() {
  const alerts = useAlerts()
  const isAdmin = useSession().data?.user.is_admin ?? false
  const [dialog, setDialog] = useState<AlertRuleInit | null>(null)
  const d = alerts.data
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="Alerts">
        <Button size="sm" onClick={() => setDialog({ kind: 'opportunity' })}>
          <Plus /> New alert
        </Button>
      </PageHeader>
      {d ? (
        <>
          <Card>
            <CardHeader>
              <CardTitle
                infoTo="/help/alerts"
                info="Checked after each new snapshot. An alert fires once, then again only after its condition has cleared. Prices are limit levels: the snapshot can be up to an hour old."
              >
                My alerts
              </CardTitle>
            </CardHeader>
            <CardContent>
              <RulesTable rules={d.rules} onEdit={setDialog} />
            </CardContent>
          </Card>
          <div className="grid gap-4 md:grid-cols-2">
            <ChannelCard d={d} />
            {isAdmin && d.builtin && <BuiltinCard d={d} />}
          </div>
        </>
      ) : (
        <Skeleton className="h-64" />
      )}
      <History />
      {dialog && <AlertRuleDialog init={dialog} onClose={() => setDialog(null)} />}
    </div>
  )
}
