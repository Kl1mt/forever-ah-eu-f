import type { ColumnDef } from '@tanstack/react-table'
import { Check, ChevronRight, ClipboardList, HelpCircle } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ConfidenceMeter, Estimated } from '@/components/Confidence'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { OpportunityPlan, SnapshotAges, StrategyBadge } from '@/components/OpportunityPlan'
import { Button } from '@/components/ui/button'
import { Input, Label, NativeSelect } from '@/components/ui/input'
import { HOUSE_NAMES, type Opportunity, type Strategy } from '@/lib/api'
import { formatGold, formatPct } from '@/lib/format'
import { STRATEGY_HELP, STRATEGY_LABEL, STRATEGY_TABS, formatDaysToSell, itemLabel, shoppingList } from '@/lib/opportunities'
import { useOpportunities } from '@/lib/queries'
import { cn } from '@/lib/utils'

const NARROW = typeof window !== 'undefined' && window.matchMedia('(max-width: 640px)').matches

const columns: ColumnDef<Opportunity, unknown>[] = [
  {
    id: 'expand',
    header: '',
    enableSorting: false,
    enableHiding: false,
    cell: () => <ChevronRight className="size-4 text-muted-foreground" aria-hidden />,
  },
  {
    id: 'name',
    accessorFn: (o) => itemLabel(o),
    header: 'Item',
    enableHiding: false,
    cell: ({ row: { original: o } }) => (
      <div className="flex flex-col gap-0.5">
        <ItemLink skuId={o.sku_id} name={o.name ?? `item ${o.item_id}`} quality={o.quality} icon={o.icon} suffix={o.suffix_name} className="max-w-64" />
        <span>
          <StrategyBadge o={o} />
        </span>
      </div>
    ),
  },
  { id: 'qty', accessorKey: 'qty', header: 'Qty', meta: { numeric: true, label: 'Quantity' } },
  {
    id: 'max_buy_price',
    accessorKey: 'max_buy_price',
    header: 'Buy at or below',
    meta: { numeric: true },
    cell: ({ row }) => <GoldAmount copper={row.original.max_buy_price} />,
  },
  { id: 'buy_cost', accessorKey: 'buy_cost', header: 'Cost', meta: { numeric: true }, cell: ({ row }) => <GoldAmount copper={row.original.buy_cost} /> },
  {
    id: 'sell_price',
    accessorKey: 'sell_price',
    header: 'List at',
    meta: { numeric: true },
    cell: ({ row: { original: o } }) =>
      o.strategy === 'vendor' ? (
        <span className="whitespace-nowrap">
          vendor <GoldAmount copper={o.sell_price} />
        </span>
      ) : (
        <GoldAmount copper={o.sell_price} />
      ),
  },
  {
    id: 'exp_profit',
    accessorKey: 'exp_profit',
    header: 'Expected',
    meta: { numeric: true, label: 'Expected profit' },
    cell: ({ row }) => <GoldAmount copper={row.original.exp_profit} signed />,
  },
  {
    id: 'cons_profit',
    accessorKey: 'cons_profit',
    header: 'Conservative',
    meta: { numeric: true, label: 'Conservative profit' },
    cell: ({ row }) => <GoldAmount copper={row.original.cons_profit} signed />,
  },
  { id: 'roi', accessorKey: 'roi', header: 'Return', meta: { numeric: true }, cell: ({ row }) => formatPct(row.original.roi) },
  {
    id: 'days_to_sell',
    accessorKey: 'days_to_sell',
    header: 'Sells in',
    meta: { numeric: true, label: 'Days to sell' },
    cell: ({ row: { original: o } }) => (
      <span className="whitespace-nowrap">
        {formatDaysToSell(o.days_to_sell)}
        {o.strategy !== 'vendor' && <Estimated />}
      </span>
    ),
  },
  { id: 'confidence', accessorKey: 'confidence', header: 'Confidence', cell: ({ row }) => <ConfidenceMeter value={row.original.confidence} /> },
  { id: 'score', accessorKey: 'score', header: 'Score', meta: { numeric: true }, cell: ({ row }) => row.original.score.toFixed(3) },
]

/** Phones start with item, quantity, buy price and conservative profit. */
const NARROW_HIDDEN = { buy_cost: true, sell_price: true, exp_profit: true, roi: true, days_to_sell: true, score: true }

function CopyShoppingList({ rows }: { rows: Opportunity[] }) {
  const [done, setDone] = useState(false)
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={rows.length === 0}
      title="Plain text: Item name; quantity; max price"
      onClick={async () => {
        await navigator.clipboard.writeText(shoppingList(rows))
        setDone(true)
        setTimeout(() => setDone(false), 2000)
      }}
    >
      {done ? <Check /> : <ClipboardList />} {done ? 'Copied' : 'Copy shopping list'}
    </Button>
  )
}

export function FlipsPage() {
  const [params, setParams] = useSearchParams()
  const strategy = (params.get('strategy') ?? '') as Strategy | ''
  const house = params.get('house') ?? ''
  const minConf = params.get('min_conf') ?? ''
  const q = params.get('q') ?? ''

  const apiParams = new URLSearchParams()
  if (strategy) apiParams.set('strategy', strategy)
  if (house) apiParams.set('house', house)
  if (minConf) apiParams.set('min_conf', minConf)
  const data = useOpportunities(apiParams.toString())

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v)
      else next.delete(k)
    }
    setParams(next, { replace: true })
  }

  const rows = useMemo(() => {
    const all = data.data?.rows ?? []
    const needle = q.trim().toLowerCase()
    return needle ? all.filter((o) => itemLabel(o).toLowerCase().includes(needle)) : all
  }, [data.data, q])

  const counts = data.data?.counts ?? {}
  const total = Object.values(counts).reduce((s, n) => s + (n ?? 0), 0)
  const s = data.data?.settings
  const stale = data.data?.snapshots.some((x) => x.stale)

  return (
    <div>
      <PageHeader title="Flips">
        <SnapshotAges snapshots={data.data?.snapshots} />
      </PageHeader>
      {stale && (
        <p className="mb-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">
          A house's newest snapshot is 75 minutes old or more: prices may have moved since these plans were made.
        </p>
      )}
      {s && (
        <p className="mb-3 text-sm text-muted-foreground">
          Profile <b className="text-foreground">{s.profile}</b>, tiers {s.tiers.join(', ')}, return at least {formatPct(s.min_roi, 0)}, profit at
          least {formatGold(s.min_profit)} ({formatGold(s.vendor_min_profit)} for vendor flips),{' '}
          {s.budget ? (
            <>
              budget {formatGold(s.budget)}, at most {formatPct(s.max_position_pct, 0)} in one item.
            </>
          ) : (
            <>no budget set, so no size cap from it.</>
          )}{' '}
          <Link to="/settings" className="underline">
            Settings
          </Link>{' '}
          ·{' '}
          <Link to="/help/how-recommendations-work" className="inline-flex items-center gap-1 underline">
            <HelpCircle className="size-3.5" /> How recommendations work
          </Link>
        </p>
      )}
      <div className="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Strategy">
        {(['', ...STRATEGY_TABS] as const).map((t) => (
          <button
            key={t || 'all'}
            role="tab"
            aria-selected={strategy === t}
            title={t ? STRATEGY_HELP[t] : 'Every strategy'}
            onClick={() => update({ strategy: t })}
            className={cn(
              'rounded-md border px-3 py-1 text-sm',
              strategy === t ? 'border-primary bg-primary/15 text-foreground' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {t ? STRATEGY_LABEL[t] : 'All'} <span className="tabular text-xs text-muted-foreground">{t ? (counts[t] ?? 0) : total}</span>
          </button>
        ))}
      </div>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <Label htmlFor="flips-house">House</Label>
          <NativeSelect id="flips-house" value={house} onChange={(e) => update({ house: e.target.value })}>
            <option value="">All</option>
            {Object.entries(HOUSE_NAMES).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="flips-conf">Confidence</Label>
          <NativeSelect id="flips-conf" value={minConf} onChange={(e) => update({ min_conf: e.target.value })}>
            <option value="">Any</option>
            <option value="0.4">Medium or high</option>
            <option value="0.7">High</option>
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="flips-q">Item</Label>
          <Input id="flips-q" value={q} onChange={(e) => update({ q: e.target.value })} placeholder="Name…" className="h-9 w-48" />
        </div>
      </div>
      {data.isError ? (
        <p className="text-sm text-destructive">Could not load opportunities: {String(data.error.message)}</p>
      ) : (
        <DataTable
          columns={columns}
          data={rows}
          pageSize={50}
          showFilter={false}
          getRowId={(o) => String(o.opp_id)}
          renderExpanded={(o) => <OpportunityPlan o={o} />}
          initialHidden={NARROW ? NARROW_HIDDEN : {}}
          toolbar={<CopyShoppingList rows={rows} />}
          empty={
            data.isPending
              ? 'Loading…'
              : 'No opportunity passes the rules right now. Statistics need days of history; until then only vendor flips can appear.'
          }
        />
      )}
      <p className="mt-2 text-xs text-muted-foreground">
        Sorted by score: conservative profit per copper per day, weighted by confidence. Click a row for the full plan. Every price is a limit:
        buy only what is listed at or below it.
      </p>
    </div>
  )
}
