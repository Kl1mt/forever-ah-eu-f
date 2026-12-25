import { Table } from '@/components/ui/table'
import type { ColumnDef, PaginationState } from '@tanstack/react-table'
import { AlertTriangle, Bell, Download, Pencil, Puzzle, Trash2, Upload } from 'lucide-react'
import { useCallback, useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'
import { AlertRuleDialog, type AlertRuleInit } from '@/components/AlertRuleDialog'
import { Chart, CHART_COLORS } from '@/components/Chart'
import { tok } from '@/lib/theme'
import { Estimated, NotEnoughHistory } from '@/components/Confidence'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader, SectionBar } from '@/components/Layout'
import { SnapshotAges } from '@/components/OpportunityPlan'
import { Modal, TradeDialog, type TradeFormInit } from '@/components/TradeForm'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import {
  api,
  ApiError,
  HOUSE_NAMES,
  SIDE_LABEL,
  type AdviceScore,
  type PnlGroup,
  type PnlRow,
  type PositionRow,
  type Trade,
  type TradeSide,
} from '@/lib/api'
import { formatGold, formatInt, formatTime, goldError, parseGold } from '@/lib/format'
import { ADVICE_LABEL, adviceLabel, daysSince, editCut, importDuplicates, optionDays, rangeStart, toLocalInput, valuedPart } from '@/lib/ledger'
import { durationLabel, FLAG_LABEL, flagLabel, formatDaysToSell, STRATEGY_LABEL } from '@/lib/opportunities'
import { useAddonTrial, useAdviceScores, useLedgerWrite, useNetworth, usePnl, usePositions, useTrades } from '@/lib/queries'

export const ADVICE_FLAG: Record<string, string> = {
  below_cost: 'below cost',
  falling: 'falling market',
  no_history: 'no history',
  deposit_unknown: 'deposit unknown',
}

/** The sale form prefilled from a position and its advice ("sold" quick action). */
export function soldInit(p: PositionRow): TradeFormInit {
  const o = p.advice?.option
  const vendor = o?.name === 'vendor'
  return {
    item: { sku_id: p.sku_id, name: p.name ?? null, quality: p.quality, icon: p.icon, suffix_name: p.suffix_name },
    sku_id: p.sku_id,
    side: vendor ? 'vendor_sell' : 'sell',
    house_id: p.house_id,
    qty: String(p.qty),
    price_mode: 'unit',
    price: o ? formatGold(o.price) : '',
    context: `You hold ${formatInt(p.qty)} at ${formatGold(p.avg_cost)} each on ${HOUSE_NAMES[p.house_id] ?? p.house_id}. Enter what sold, at the price it sold for.`,
  }
}

function AdviceCell({ p }: { p: PositionRow }) {
  const a = p.advice
  if (!a) return <span className="text-muted">–</span>
  if (!a.option) return <span className="text-muted">{a.reason}</span>
  const o = a.option
  return (
    <div className="flex max-w-md min-w-64 flex-col gap-0.5 whitespace-normal" title={a.reason}>
      <span className="font-medium">
        {adviceLabel(a)}: <GoldAmount copper={o.price} />
        {o.duration != null && <span className="text-muted"> · {durationLabel(o.duration)}</span>}
      </span>
      <span className="text-xs text-muted">{a.reason}</span>
      {a.flags.length > 0 && (
        <span className="flex flex-wrap gap-1">
          {a.flags.map((f) => (
            <Badge key={f} variant={f === 'below_cost' ? 'bad' : 'warn'} className="text-[10px]" title={FLAG_LABEL[f]}>
              {ADVICE_FLAG[f] ?? flagLabel(f)}
            </Badge>
          ))}
        </span>
      )}
    </div>
  )
}

/** Every option the advisor valued, for the expanded position row. */
export function AdviceOptions({ p }: { p: PositionRow }) {
  const a = p.advice
  if (!a || a.options.length === 0) return <p className="p-3 text-sm text-muted">No way to price this position yet.</p>
  return (
    <div className="p-3 text-sm">
      <Table cards className="w-full max-w-2xl">
        <thead className="text-xs text-muted">
          <tr>
            <th className="text-left font-normal">Option</th>
            <th className="text-right font-normal">Price each</th>
            <th className="text-right font-normal">Net revenue</th>
            <th className="text-right font-normal">Profit</th>
            <th className="text-right font-normal">Days</th>
          </tr>
        </thead>
        <tbody>
          {a.options.map((o) => (
            <tr key={o.name} className={o.name === a.option?.name ? 'font-medium' : ''}>
              <td>
                {ADVICE_LABEL[o.name]}
                {o.horizon != null && <span className="text-muted"> (in {o.horizon} h)</span>}
              </td>
              <td className="text-right">
                <GoldAmount copper={o.price} />
              </td>
              <td className="text-right">
                <GoldAmount copper={o.net} />
              </td>
              <td className="text-right">
                <GoldAmount copper={o.net - p.cost_basis} signed />
              </td>
              <td className="text-right tabular">{optionDays(o)}</td>
            </tr>
          ))}
        </tbody>
      </Table>
      {a.loss != null && (
        <p className="mt-2 flex items-center gap-1.5 text-warn">
          <AlertTriangle className="size-4" /> Below cost: selling at the advised price loses <GoldAmount copper={a.loss} />.
        </p>
      )}
    </div>
  )
}

/** "Alert me" on a position (P11): take profit, stop loss or a falling trend. */
export function positionAlert(p: PositionRow): AlertRuleInit {
  return {
    kind: 'position',
    item: { sku_id: p.sku_id, name: p.name ?? null, quality: p.quality, icon: p.icon, suffix_name: p.suffix_name },
    params: { house_id: p.house_id, sku_id: p.sku_id },
    context: `You hold ${formatInt(p.qty)} at an average cost of ${formatGold(p.avg_cost)} on ${HOUSE_NAMES[p.house_id] ?? p.house_id}.`,
  }
}

export function PositionsTable({ rows, onSold }: { rows: PositionRow[]; onSold?: (p: PositionRow) => void }) {
  const [alert, setAlert] = useState<AlertRuleInit | null>(null)
  const columns = useMemo<ColumnDef<PositionRow, unknown>[]>(
    () => [
      {
        id: 'item',
        header: 'Item',
        accessorFn: (p) => p.name ?? '',
        cell: ({ row: { original: p } }) => (
          <ItemLink skuId={p.sku_id} name={p.name ?? `sku ${p.sku_id}`} quality={p.quality} icon={p.icon} suffix={p.suffix_name} />
        ),
      },
      { id: 'house', header: 'House', accessorFn: (p) => HOUSE_NAMES[p.house_id] ?? p.house_id },
      { id: 'qty', header: 'Held', accessorKey: 'qty', meta: { numeric: true }, cell: (c) => formatInt(c.getValue() as number) },
      { id: 'avg', header: 'Avg cost', accessorKey: 'avg_cost', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number} /> },
      { id: 'basis', header: 'Cost basis', accessorKey: 'cost_basis', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number} /> },
      { id: 'min', header: 'Lowest now', accessorKey: 'min_price', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number | null} /> },
      {
        id: 'unreal',
        header: 'Unrealized',
        accessorKey: 'unrealized',
        meta: { numeric: true, label: 'Unrealized (liquidation)' },
        cell: (c) => <GoldAmount copper={c.getValue() as number | null} signed />,
      },
      {
        id: 'advice',
        header: 'Advice',
        meta: { wide: true },
        accessorFn: (p) => p.advice?.profit ?? -Infinity,
        cell: ({ row: { original: p } }) => <AdviceCell p={p} />,
      },
      {
        id: 'profit',
        header: 'Exp. profit',
        accessorFn: (p) => p.advice?.profit ?? null,
        meta: { numeric: true, label: 'Expected profit of the advice' },
        cell: (c) => <GoldAmount copper={c.getValue() as number | null} signed />,
      },
      { id: 'age', header: 'Held for', accessorFn: (p) => daysSince(p.first_ts), meta: { numeric: true }, cell: (c) => formatDaysToSell(c.getValue() as number | null) },
      ...(onSold
        ? [
            {
              id: 'act',
              header: '',
              enableSorting: false,
              cell: ({ row: { original: p } }) => (
                <div className="flex justify-end gap-1">
                  <Button size="sm" variant="outline" onClick={() => onSold(p)}>
                    Sold
                  </Button>
                  <Button size="icon" variant="ghost" aria-label="Alert me on this position" title="Alert me: take profit, stop loss" onClick={() => setAlert(positionAlert(p))}>
                    <Bell className="size-4" />
                  </Button>
                </div>
              ),
            } as ColumnDef<PositionRow, unknown>,
          ]
        : []),
    ],
    [onSold],
  )
  return (
    <>
      <DataTable
        columns={columns}
        data={rows}
        initialHidden={{ age: true, min: true }}
        getRowId={(p) => `${p.house_id}-${p.sku_id}`}
        renderExpanded={(p) => <AdviceOptions p={p} />}
        empty="No open positions. Log a buy, or enter what you hold as an adjustment at its real cost."
      />
      {alert && <AlertRuleDialog init={alert} onClose={() => setAlert(null)} />}
    </>
  )
}

function Total({ label, children, hint, note }: { label: string; children: React.ReactNode; hint?: string; /** A muted line under the number. */ note?: React.ReactNode }) {
  return (
    <div className="flex flex-col" title={hint}>
      <span className="text-xs text-muted">{label}</span>
      <span className="text-lg font-semibold">{children}</span>
      {note && <span className="text-xs text-muted">{note}</span>}
    </div>
  )
}

/** The line under a total that holds positions without a price: they count at cost. */
export function AtCost({ copper, why }: { copper: number; why: string }) {
  return (
    <>
      of which <GoldAmount copper={copper} /> at cost: {why}
    </>
  )
}

export function WalletForm({ current, onClose }: { current: number | null; onClose: () => void }) {
  const [text, setText] = useState(current != null ? formatGold(current) : '')
  const save = useLedgerWrite((copper: number) => api('/wallet', { method: 'PUT', json: { copper } }))
  const copper = parseGold(text)
  // Typed text that is no amount (`12,5`): the button stays off and the line below says why.
  const bad = copper == null && text.trim() !== ''
  return (
    <Modal title="Wallet gold" onClose={onClose}>
      <p className="mb-3 text-sm text-muted">
        The gold on your characters now, all of them together. From here the ledger's buys and sales move it until you enter it again.
      </p>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (copper != null) save.mutate(copper, { onSuccess: onClose })
        }}
      >
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. 1250 or 1250g 30s" aria-label="Wallet gold" aria-invalid={bad} autoFocus />
        <Button type="submit" disabled={copper == null || save.isPending}>
          Save
        </Button>
      </form>
      {bad && (
        <p className="mt-2 text-xs text-neg" role="alert">
          {goldError(text, 'Enter gold, e.g. 1250 or 1250g 30s')}
        </p>
      )}
    </Modal>
  )
}

function NetWorthChart({ user }: { user?: number }) {
  const nw = useNetworth(user)
  const pts = nw.data?.points ?? []
  if (nw.isPending) return <div className="h-64" />
  if (pts.length < 2) return <NotEnoughHistory need="two days of ledger or wallet entries" />
  return (
    <>
      {!nw.data?.wallet_set && <p className="mb-2 text-sm text-warn">No wallet gold entered: the line shows the positions only.</p>}
      <Chart
        height={260}
        option={{
          color: [CHART_COLORS[0], CHART_COLORS[1], CHART_COLORS[2], tok('muted')],
          tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? formatGold(Math.round(v * 10_000)) : '–') },
          // one row at every width, with arrows when the names do not fit: with the "at cost"
          // line a phone's legend broke into a second row that lay over the top of the plot
          legend: { top: 0, type: 'scroll' },
          grid: { left: 60, right: 16, top: 32, bottom: 28 },
          xAxis: { type: 'category', data: pts.map((p) => p.day) },
          yAxis: { type: 'value', name: 'gold', axisLabel: { formatter: (v: number) => v.toLocaleString('en-US') } },
          series: [
            { name: 'Net worth', type: 'line', showSymbol: false, data: pts.map((p) => (p.total == null ? null : p.total / 10_000)) },
            { name: 'Wallet', type: 'line', showSymbol: false, data: pts.map((p) => (p.wallet == null ? null : p.wallet / 10_000)) },
            { name: 'Positions', type: 'line', showSymbol: false, data: pts.map((p) => p.positions / 10_000) },
            // the part of "Positions" that is a cost, not a price (no price that day)
            ...(pts.some((p) => p.at_cost > 0)
              ? [{ name: 'of which at cost (no price)', type: 'line' as const, showSymbol: false, lineStyle: { type: 'dashed' as const, width: 1 }, data: pts.map((p) => p.at_cost / 10_000) }]
              : []),
          ],
        }}
      />
    </>
  )
}

const RANGES = [7, 30, 90, 365]

function pnlKeyLabel(group: PnlGroup, r: PnlRow): React.ReactNode {
  if (group === 'item' && r.key != null)
    return <ItemLink skuId={Number(r.key)} name={r.name ?? `sku ${r.key}`} quality={r.quality} icon={r.icon} suffix={r.suffix_name} />
  if (group === 'strategy') return r.key == null ? 'None' : (STRATEGY_LABEL[r.key as keyof typeof STRATEGY_LABEL] ?? String(r.key))
  if (group === 'house') return HOUSE_NAMES[Number(r.key)] ?? String(r.key)
  return String(r.key)
}

function PnlTable({ group, from, user }: { group: 'item' | 'strategy'; from: string; user?: number }) {
  const q = usePnl(group, from, user)
  const rows = q.data?.rows ?? []
  return (
    <Table cards className="w-full text-sm" data-testid={`pnl-${group}`}>
      <thead className="text-xs text-muted">
        <tr>
          <th className="text-left font-normal">{group === 'item' ? 'Item' : 'Strategy'}</th>
          <th className="text-right font-normal">Units</th>
          <th className="text-right font-normal">Proceeds</th>
          <th className="text-right font-normal">Profit</th>
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 && (
          <tr>
            <td colSpan={4} className="py-2 text-muted">
              No sales in this range.
            </td>
          </tr>
        )}
        {rows.slice(0, 25).map((r) => (
          <tr key={String(r.key)} className="border-t border-line/50">
            <td className="py-1">{pnlKeyLabel(group, r)}</td>
            <td className="text-right tabular">{formatInt(r.qty)}</td>
            <td className="text-right">
              <GoldAmount copper={r.proceeds} />
            </td>
            <td className="text-right">
              <GoldAmount copper={r.profit} signed />
            </td>
          </tr>
        ))}
      </tbody>
      {rows.length > 0 && (
        <tfoot>
          <tr className="border-t font-medium">
            <td className="py-1">Total{rows.length > 25 ? ` (${rows.length} rows, 25 shown)` : ''}</td>
            <td />
            <td />
            <td className="text-right">
              <GoldAmount copper={q.data?.total} signed />
            </td>
          </tr>
        </tfoot>
      )}
    </Table>
  )
}

function ProfitCard({ user }: { user?: number }) {
  const [days, setDays] = useState(30)
  const from = useMemo(() => rangeStart(days), [days])
  const byDay = usePnl('day', from, user)
  const rows = byDay.data?.rows ?? []
  return (
    <Card id="inv-profit" data-testid="profit" className="scroll-mt-28">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-1">
          <CardTitle infoTo="/help/inventory" info="Sales minus the first-in, first-out cost of the units sold, less lost deposits.">
            Realized profit
          </CardTitle>
          <p className="text-label text-muted">
            Total <GoldAmount copper={byDay.data?.total} signed /> since {byDay.data?.from ?? from}.
          </p>
        </div>
        <Select className="w-32" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Range">
          {RANGES.map((d) => (
            <option key={d} value={d}>
              {d} days
            </option>
          ))}
        </Select>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        {rows.length === 0 ? (
          <p className="text-sm text-muted">No sales in this range.</p>
        ) : (
          <Chart
            height={220}
            option={{
              tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? formatGold(Math.round(v * 10_000)) : '–') },
              grid: { left: 60, right: 16, top: 16, bottom: 28 },
              xAxis: { type: 'category', data: rows.map((r) => String(r.key)) },
              yAxis: { type: 'value', name: 'gold' },
              series: [
                {
                  name: 'Profit',
                  type: 'bar',
                  data: rows.map((r) => ({ value: r.profit / 10_000, itemStyle: { color: r.profit >= 0 ? CHART_COLORS[2] : CHART_COLORS[3] } })),
                },
              ],
            }}
          />
        )}
        <div className="grid gap-6 lg:grid-cols-2">
          <div>
            <h3 className="mb-2 text-sm font-medium">By item</h3>
            <PnlTable group="item" from={from} user={user} />
          </div>
          <div>
            <h3 className="mb-2 text-sm font-medium">By strategy</h3>
            <PnlTable group="strategy" from={from} user={user} />
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

function ScoresCard({ user }: { user?: number }) {
  const q = useAdviceScores(user)
  const rows = q.data?.items ?? []
  const columns = useMemo<ColumnDef<AdviceScore, unknown>[]>(
    () => [
      {
        id: 'item',
        header: 'Item',
        accessorFn: (r) => r.name ?? '',
        cell: ({ row: { original: r } }) =>
          r.sku_id != null ? <ItemLink skuId={r.sku_id} name={r.name ?? `sku ${r.sku_id}`} quality={r.quality} icon={r.icon} /> : '–',
      },
      { id: 'strategy', header: 'Strategy', accessorFn: (r) => STRATEGY_LABEL[r.strategy] ?? r.strategy },
      { id: 'ts', header: 'Bought', accessorKey: 'ts', cell: (c) => formatTime(c.getValue() as string | null) },
      { id: 'sold', header: 'Sold', accessorFn: (r) => r.sold, meta: { numeric: true }, cell: ({ row: { original: r } }) => `${formatInt(r.sold)} of ${formatInt(r.bought)}` },
      { id: 'pred', header: 'Predicted', accessorKey: 'pred_profit', meta: { numeric: true, label: 'Predicted profit of the units sold' }, cell: (c) => <GoldAmount copper={c.getValue() as number} signed /> },
      { id: 'real', header: 'Realized', accessorKey: 'realized', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number} signed /> },
      { id: 'err', header: 'Difference', accessorKey: 'error', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number} signed /> },
      {
        id: 'days',
        header: 'Days (pred. / real)',
        accessorFn: (r) => r.days,
        meta: { numeric: true },
        cell: ({ row: { original: r } }) => `${r.pred_days != null ? r.pred_days.toFixed(1) : '–'} / ${r.days != null ? r.days.toFixed(1) : '–'}`,
      },
      { id: 'state', header: '', accessorKey: 'done', cell: (c) => (c.getValue() ? <Badge variant="outline">done</Badge> : <Badge>open</Badge>) },
    ],
    [],
  )
  return (
    <Card id="inv-advice" data-testid="advice-scores" className="scroll-mt-28">
      <CardHeader>
        <CardTitle
          infoTo="/help/inventory"
          info="Opportunities you logged with “I bought this”: the profit the plan predicted for the units sold so far, against what they made."
        >
          Advice against outcome
        </CardTitle>
        {rows.some((r) => r.sold > 0) && (
          <p className="text-label text-muted">
            Together: predicted <GoldAmount copper={q.data?.totals.pred_profit} signed />, realized{' '}
            <GoldAmount copper={q.data?.totals.realized} signed />.
          </p>
        )}
      </CardHeader>
      <CardContent>
        <DataTable columns={columns} data={rows} showFilter={false} pageSize={10} empty="No trade logged from an opportunity yet." />
      </CardContent>
    </Card>
  )
}

const SIDES_FILTER: (TradeSide | '')[] = ['', 'buy', 'sell', 'vendor_sell', 'craft_in', 'craft_out', 'deposit_lost', 'adjust', 'move']

/** The edit form of a stored trade. The time field shows the stored time to the minute;
 * `when_stored` lets the form send no time while that text is unchanged, so saving an edit
 * does not move the trade inside its minute. */
export function editInit(t: Trade): TradeFormInit {
  const when = toLocalInput(t.ts)
  return {
    trade_id: t.trade_id,
    item: { sku_id: t.sku_id, name: t.name ?? null, quality: t.quality, icon: t.icon, suffix_name: t.suffix_name },
    sku_id: t.sku_id,
    side: t.side,
    house_id: t.house_id,
    to_house: t.to_house,
    qty: String(t.qty),
    price_mode: 'total',
    price: formatGold(t.total),
    cut: editCut(t),
    when,
    when_stored: when,
    strategy: t.strategy ?? '',
    note: t.note,
  }
}

export function LedgerTable({ user, sku, onEdit }: { user?: number; sku?: number; onEdit?: (init: TradeFormInit) => void }) {
  const [side, setSide] = useState<TradeSide | ''>('')
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: 25 })
  const params = new URLSearchParams({ limit: String(pagination.pageSize), offset: String(pagination.pageIndex * pagination.pageSize) })
  if (side) params.set('side', side)
  if (sku != null) params.set('sku', String(sku))
  const q = useTrades(params.toString(), user)
  // Only `mutate` goes into the columns: it is the same function on every render, while the
  // mutation's result object is a new one each time. With the object as a dependency the
  // columns were rebuilt on every render and React replaced every cell, the buttons a user
  // was about to click (or had the focus on) included.
  const { mutate: remove } = useLedgerWrite((id: number) => api(`/trades/${id}`, { method: 'DELETE' }))
  const columns = useMemo<ColumnDef<Trade, unknown>[]>(
    () => [
      { id: 'ts', header: 'Time', accessorKey: 'ts', cell: (c) => formatTime(c.getValue() as string) },
      ...(sku == null
        ? [
            {
              id: 'item',
              header: 'Item',
              meta: { lead: true },
              cell: ({ row: { original: t } }) => (
                <ItemLink skuId={t.sku_id} name={t.name ?? `sku ${t.sku_id}`} quality={t.quality} icon={t.icon} suffix={t.suffix_name} />
              ),
            } as ColumnDef<Trade, unknown>,
          ]
        : []),
      {
        id: 'side',
        header: 'Type',
        cell: ({ row: { original: t } }) => (
          <span>
            {SIDE_LABEL[t.side]}
            {t.side === 'move' && t.to_house != null && <span className="text-muted"> → {HOUSE_NAMES[t.to_house]}</span>}
          </span>
        ),
      },
      { id: 'house', header: 'House', accessorFn: (t) => HOUSE_NAMES[t.house_id] ?? t.house_id },
      { id: 'qty', header: 'Qty', accessorKey: 'qty', meta: { numeric: true }, cell: (c) => formatInt(c.getValue() as number) },
      { id: 'unit', header: 'Each', accessorKey: 'unit_price', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number} /> },
      { id: 'total', header: 'Total', accessorKey: 'total', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number} /> },
      { id: 'cut', header: 'Cut', accessorKey: 'cut', meta: { numeric: true }, cell: (c) => <GoldAmount copper={(c.getValue() as number) || null} /> },
      {
        id: 'result',
        header: 'Profit / cost',
        meta: { numeric: true, label: 'Realized profit (sales) or crafted cost' },
        cell: ({ row: { original: t } }) =>
          t.realized != null ? <GoldAmount copper={t.realized} signed /> : t.craft_cost != null ? <GoldAmount copper={t.craft_cost} /> : null,
      },
      { id: 'strategy', header: 'Strategy', accessorFn: (t) => (t.strategy ? STRATEGY_LABEL[t.strategy] : '') },
      { id: 'note', header: 'Note', accessorKey: 'note', meta: { wide: true } },
      ...(onEdit
        ? [
            {
              id: 'act',
              header: '',
              cell: ({ row: { original: t } }) => (
                <span className="flex justify-end gap-1">
                  {t.side !== 'craft_in' && t.side !== 'craft_out' && (
                    <Button size="icon" variant="ghost" aria-label="Edit trade" onClick={() => onEdit(editInit(t))}>
                      <Pencil className="size-4" />
                    </Button>
                  )}
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label="Delete trade"
                    onClick={() => {
                      const what = t.batch != null ? 'this whole craft (every reagent and the product)' : 'this trade'
                      if (window.confirm(`Delete ${what}? Profit and positions after it are recomputed.`))
                        remove(t.trade_id, { onSuccess: () => toast.success('Deleted') })
                    }}
                  >
                    <Trash2 className="size-4" />
                  </Button>
                </span>
              ),
            } as ColumnDef<Trade, unknown>,
          ]
        : []),
    ],
    [sku, onEdit, remove],
  )
  return (
    <DataTable
      columns={columns.map((c) => ({ ...c, enableSorting: false }))}
      data={q.data?.items ?? []}
      server={{
        rowCount: q.data?.total ?? 0,
        pagination,
        onPaginationChange: setPagination,
        sorting: [],
        onSortingChange: () => {},
      }}
      initialHidden={{ cut: true, note: true }}
      empty="No trades yet."
      toolbar={
        <Select
          className="w-44"
          value={side}
          aria-label="Type"
          onChange={(e) => {
            setSide(e.target.value as TradeSide | '')
            setPagination((p) => ({ ...p, pageIndex: 0 }))
          }}
        >
          {SIDES_FILTER.map((s) => (
            <option key={s} value={s}>
              {s ? SIDE_LABEL[s] : 'All types'}
            </option>
          ))}
        </Select>
      }
    />
  )
}

interface ImportResult {
  dry_run: boolean
  rows: number
  valid: number
  /** Rows of the file that the ledger already holds (same time, house, item, type, quantity and total). */
  duplicates?: number
  imported: number
  errors: { line: number | null; message: string }[]
}

/**
 * POST the CSV; a 400 with per-line errors is a result to show, not a failure. The request
 * goes through the API client like every other, so a 401 leads to the login page and an
 * answer that is not JSON (the proxy's 502 page) reads as its status.
 */
export async function postCsv(text: string, dry: boolean): Promise<ImportResult> {
  try {
    return await api<ImportResult>(`/trades/import?dry_run=${dry}`, { method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: text })
  } catch (e) {
    const body = e instanceof ApiError ? (e.body as Partial<ImportResult> | undefined) : undefined
    if (body && Array.isArray(body.errors)) return body as ImportResult
    throw e
  }
}

function CsvImport({ onClose }: { onClose: () => void }) {
  const file = useRef<HTMLInputElement>(null)
  const [text, setText] = useState<string | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const send = useLedgerWrite((dry: boolean) => postCsv(text ?? '', dry))
  const ok = result != null && result.errors.length === 0
  const repeats = result ? importDuplicates(result.valid, result.duplicates) : null
  const run = (dry: boolean) =>
    send.mutate(dry, {
      onSuccess: (r) => {
        setResult(r)
        if (!dry && r.errors.length === 0) {
          toast.success(`Imported ${r.imported} trades`)
          onClose()
        }
      },
    })
  return (
    <Modal title="Import trades (CSV)" onClose={onClose}>
      <p className="mb-3 text-sm text-muted">
        Columns: ts, house_id, sku_id or item_id, side, qty, unit_price or total (copper), and optionally cut, strategy, note. The export
        has the full layout. All rows are added, or none: check first. Rows are always added, also when they are in your ledger already;
        the check says how many are.
      </p>
      <input
        ref={file}
        type="file"
        accept=".csv,text/csv"
        className="mb-3 text-sm"
        aria-label="CSV file"
        onChange={async (e) => {
          setResult(null)
          setText((await e.target.files?.[0]?.text()) ?? null)
        }}
      />
      {result && (
        <div className="mb-3 text-sm" data-testid="import-result">
          {ok ? (
            <>
              <p className="text-pos">
                {result.valid} rows are fine{result.dry_run ? '; nothing written yet' : ''}.
              </p>
              {repeats && (
                <p className="mt-1 flex items-start gap-1.5 text-warn" data-testid="import-duplicates">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {repeats}
                </p>
              )}
            </>
          ) : (
            <ul className="max-h-48 overflow-auto text-neg">
              {result.errors.map((e, i) => (
                <li key={i}>
                  {e.line != null ? `Line ${e.line}: ` : ''}
                  {e.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="outline" disabled={!text || send.isPending} onClick={() => run(true)}>
          Check
        </Button>
        <Button disabled={!text || send.isPending || !ok} onClick={() => run(false)}>
          Import
        </Button>
      </div>
    </Modal>
  )
}

const SECTIONS = [
  { id: 'inv-totals', label: 'Totals' },
  { id: 'inv-positions', label: 'Positions' },
  { id: 'inv-networth', label: 'Net worth' },
  { id: 'inv-profit', label: 'Profit' },
  { id: 'inv-advice', label: 'Advice' },
  { id: 'inv-ledger', label: 'Ledger' },
]

/** Inventory (spec 09): positions with sell advice, the ledger, profit, net worth. With
 * `user` it is the admin's read-only view of another user (P09B decision 2). */
export function InventoryPage({ user, owner }: { user?: number; owner?: string } = {}) {
  const readOnly = user != null
  const addonTrial = useAddonTrial()
  const pos = usePositions(user)
  const [form, setForm] = useState<TradeFormInit | null>(null)
  // One function for the life of the page: the positions table builds its columns from it,
  // and a new one on every render made React replace every cell (see `LedgerTable`).
  const onSold = useCallback((p: PositionRow) => setForm(soldInit(p)), [])
  const [wallet, setWallet] = useState(false)
  const [csv, setCsv] = useState(false)
  const d = pos.data
  const unrealized = d ? d.totals.liquidation - d.totals.cost_basis : null
  // Positions without a price count at cost: the tiles say so instead of showing the cost
  // as a value (insufficient data means no number).
  const liq = valuedPart(d?.totals.liquidation_at_cost, d?.totals.cost_basis)
  const fair = valuedPart(d?.totals.fair_at_cost, d?.totals.cost_basis)
  return (
    <div className="flex flex-col gap-4" data-testid="inventory">
      <PageHeader title={owner ? `Inventory of ${owner}` : 'Inventory'}>
        {!readOnly && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => setForm({})}>
              Log trade
            </Button>
            <Button size="sm" variant="outline" onClick={() => setCsv(true)}>
              <Upload className="size-4" /> Import
            </Button>
            <Button size="sm" variant="outline" asChild>
              <a href="/api/trades/export" download>
                <Download className="size-4" /> Export
              </a>
            </Button>
            {addonTrial && (
              <Button size="sm" variant="outline" asChild>
                <a href="/api/addon/download" download>
                  <Puzzle className="size-4" /> Get the addon
                </a>
              </Button>
            )}
          </div>
        )}
      </PageHeader>
      <SectionBar sections={SECTIONS} />
      <Card id="inv-totals" className="scroll-mt-28">
        <CardContent className="flex flex-wrap items-end gap-x-10 gap-y-3 pt-6" data-testid="inventory-totals">
          <Total
            label="Net worth"
            hint="Wallet gold plus the positions at today's lowest price, after the cut"
            note={d && d.net_worth != null && liq !== 'all' ? <AtCost copper={d.totals.liquidation_at_cost} why="not listed now" /> : undefined}
          >
            <GoldAmount copper={d?.net_worth} />
          </Total>
          <Total label="Wallet (estimated)" hint="The last gold you entered, moved by the ledger's buys and sales since">
            <GoldAmount copper={d?.wallet.estimated} />
            {!readOnly && (
              <Button size="sm" variant="ghost" className="ml-1 h-auto px-1 py-0 text-xs underline" onClick={() => setWallet(true)}>
                {d?.wallet.set ? 'update' : 'enter'}
              </Button>
            )}
          </Total>
          <Total label="Positions, cost">
            <GoldAmount copper={d?.totals.cost_basis} />
          </Total>
          <Total
            label="If sold now"
            hint="Every position listed just under today's lowest price, after the cut"
            note={d && liq === 'part' ? <AtCost copper={d.totals.liquidation_at_cost} why="not listed now" /> : undefined}
          >
            {liq === 'none' ? <span className="text-sm font-normal text-muted">none of it is listed now</span> : <GoldAmount copper={d?.totals.liquidation} />}
          </Total>
          <Total
            label="At fair value"
            hint="Every position at its fair value, after the cut"
            note={d && fair === 'part' ? <AtCost copper={d.totals.fair_at_cost} why="not enough history" /> : undefined}
          >
            {fair === 'none' ? <NotEnoughHistory /> : <GoldAmount copper={d?.totals.fair} />}
          </Total>
          <Total label="Unrealized" hint="If sold now minus the cost; a position that is not listed counts 0">
            {liq === 'none' ? <span className="text-muted">–</span> : <GoldAmount copper={unrealized} signed />}
          </Total>
        </CardContent>
      </Card>
      <Card id="inv-positions" data-testid="positions" className="scroll-mt-28">
        <CardHeader>
          <CardTitle
            infoTo="/help/inventory"
            info={
              <p>
                What you hold per house, first in, first out, with the advisor's best way to sell it (spec 07 section 5). Sale chances and days
                are estimated <Estimated />. A row opens every option.
              </p>
            }
          >
            Positions
          </CardTitle>
          {d?.snapshots?.length ? (
            <div className="flex flex-wrap items-center gap-2" data-testid="positions-age">
              <SnapshotAges snapshots={d.snapshots} />
            </div>
          ) : null}
        </CardHeader>
        <CardContent>
          <PositionsTable rows={d?.items ?? []} onSold={readOnly ? undefined : onSold} />
        </CardContent>
      </Card>
      <Card id="inv-networth" className="scroll-mt-28">
        <CardHeader>
          <CardTitle infoTo="/help/inventory" info="Wallet plus positions at each day's last lowest price; positions without a price count at cost.">
            Net worth
          </CardTitle>
        </CardHeader>
        <CardContent>
          <NetWorthChart user={user} />
        </CardContent>
      </Card>
      <ProfitCard user={user} />
      <ScoresCard user={user} />
      <Card id="inv-ledger" data-testid="ledger" className="scroll-mt-28">
        <CardHeader>
          <CardTitle infoTo="/help/inventory" info="Every trade, newest first. Editing or deleting one recomputes everything after it.">
            Ledger
          </CardTitle>
        </CardHeader>
        <CardContent>
          <LedgerTable user={user} onEdit={readOnly ? undefined : setForm} />
        </CardContent>
      </Card>
      {form && <TradeDialog init={form} onClose={() => setForm(null)} />}
      {wallet && <WalletForm current={d?.wallet.estimated ?? null} onClose={() => setWallet(false)} />}
      {csv && <CsvImport onClose={() => setCsv(false)} />}
    </div>
  )
}

