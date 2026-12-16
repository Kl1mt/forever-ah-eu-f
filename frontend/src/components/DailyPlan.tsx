import type { ColumnDef } from '@tanstack/react-table'
import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { CopyShoppingList, OpportunityPlan, SnapshotAges, StrategyBadge } from '@/components/OpportunityPlan'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import type { Opportunity } from '@/lib/api'
import { formatInt, formatPct } from '@/lib/format'
import { itemLabel } from '@/lib/opportunities'
import { usePlan } from '@/lib/queries'

const NARROW = typeof window !== 'undefined' && window.matchMedia('(max-width: 640px)').matches

const buyColumns: ColumnDef<Opportunity, unknown>[] = [
  { id: 'expand', header: '', enableSorting: false, enableHiding: false, cell: () => <ChevronRight className="size-4 text-muted-foreground" aria-hidden /> },
  {
    id: 'name',
    accessorFn: (o) => itemLabel(o),
    header: 'Buy',
    enableHiding: false,
    cell: ({ row: { original: o } }) => (
      <div className="flex flex-col gap-0.5">
        <ItemLink skuId={o.sku_id} name={o.name ?? `item ${o.item_id}`} quality={o.quality} icon={o.icon} suffix={o.suffix_name} className="max-w-64" />
        <span className="flex flex-wrap gap-1">
          <StrategyBadge o={o} />
          {o.replanned && (
            <Badge variant="warn" title="Re-planned with a smaller quantity to fit the budget">
              resized
            </Badge>
          )}
        </span>
      </div>
    ),
  },
  { id: 'qty', accessorKey: 'qty', header: 'Qty', meta: { numeric: true } },
  { id: 'max_buy_price', accessorKey: 'max_buy_price', header: 'At or below', meta: { numeric: true }, cell: ({ row }) => <GoldAmount copper={row.original.max_buy_price} /> },
  { id: 'buy_cost', accessorKey: 'buy_cost', header: 'Cost', meta: { numeric: true }, cell: ({ row }) => <GoldAmount copper={row.original.buy_cost} /> },
  { id: 'exp_profit', accessorKey: 'exp_profit', header: 'Expected', meta: { numeric: true, label: 'Expected profit' }, cell: ({ row }) => <GoldAmount copper={row.original.exp_profit} signed /> },
  { id: 'cons_profit', accessorKey: 'cons_profit', header: 'Conservative', meta: { numeric: true, label: 'Conservative profit' }, cell: ({ row }) => <GoldAmount copper={row.original.cons_profit} signed /> },
]

function Total({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-lg font-semibold">{children}</span>
    </div>
  )
}

/** The dashboard's daily plan (spec 07 section 6): buys that fit the budget, with totals.
 * Craft and sell lists arrive with P09 and P10. */
export function DailyPlan() {
  const plan = usePlan()
  const p = plan.data
  const skipped = p ? Object.entries(p.skipped).filter(([, n]) => n > 0) : []
  return (
    <Card data-testid="daily-plan">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Daily plan</CardTitle>
          <div className="flex flex-wrap gap-2">
            <SnapshotAges snapshots={p?.snapshots} />
          </div>
        </div>
        <CardDescription>
          The best opportunities that fit your budget, each item bought once and no item class over half the budget. Limit orders: buy only
          what is listed at or below the price.{' '}
          <Link to="/help/how-recommendations-work" className="underline">
            How this works
          </Link>
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {!p ? (
          plan.isError ? (
            <p className="text-sm text-destructive">Could not load the plan: {plan.error.message}</p>
          ) : (
            <Skeleton className="h-32" />
          )
        ) : p.needs_budget ? (
          <p className="text-sm">
            Set a budget in{' '}
            <Link to="/settings" className="underline">
              Settings
            </Link>{' '}
            to get a plan. Meanwhile the{' '}
            <Link to="/flips" className="underline">
              Flips page
            </Link>{' '}
            lists every opportunity.
          </p>
        ) : (
          <>
            {p.totals && (
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <Total label="Budget">
                  <GoldAmount copper={p.totals.budget} />
                </Total>
                <Total label={`Capital used (${formatPct(p.totals.budget ? p.totals.capital / p.totals.budget : 0, 0)})`}>
                  <GoldAmount copper={p.totals.capital} />
                </Total>
                <Total label="Expected profit">
                  <GoldAmount copper={p.totals.exp_profit} signed />
                </Total>
                <Total label="Conservative profit">
                  <GoldAmount copper={p.totals.cons_profit} signed />
                </Total>
              </div>
            )}
            <DataTable
              columns={buyColumns}
              data={p.buys}
              showFilter={false}
              pageSize={20}
              getRowId={(o) => `${o.opp_id}`}
              renderExpanded={(o) => <OpportunityPlan o={o} />}
              initialHidden={NARROW ? { max_buy_price: true, exp_profit: true } : {}}
              toolbar={<CopyShoppingList rows={p.buys} />}
              empty="Nothing to buy right now: no opportunity passes the rules, or none fits the budget."
            />
            {skipped.length > 0 && (
              <p className="text-xs text-muted-foreground">
                Left out: {skipped.map(([why, n]) => `${formatInt(n)} ${why}`).join(', ')}.
              </p>
            )}
            <div className="grid gap-2 text-sm text-muted-foreground sm:grid-cols-2">
              <p className="rounded-md border border-dashed px-3 py-2">Craft list: arrives with crafting (P09).</p>
              <p className="rounded-md border border-dashed px-3 py-2">Sell list: arrives with the inventory (P10).</p>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
