import type { ColumnDef } from '@tanstack/react-table'
import { ChevronRight } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ConfidenceMeter, Estimated } from '@/components/Confidence'
import { FilterSheet } from '@/components/FilterSheet'
import { InfoPopover } from '@/components/ui/popover'
import { PHONE } from '@/lib/phone'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemIcon, ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { ReadinessNote } from '@/components/Readiness'
import { CopyForTsm, CopyShoppingList, NewBadge, OpportunityPlan, OthersBadge, PlanSentence, SnapshotAges, StrategyBadge } from '@/components/OpportunityPlan'
import { SavedViews } from '@/components/SavedViews'
import { SparkCell, SparkContext } from '@/components/SparkCell'
import { Sparkline } from '@/components/Sparkline'
import { Card } from '@/components/ui/card'
import { Input, Label } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { BLACKWATER, HOUSE_NAMES, type Opportunity, type Strategy } from '@/lib/api'
import { mustWait, waitTexts } from '@/lib/crafting'
import { ageMinutes, formatDuration, formatGold, formatInt, formatPct, formatTime } from '@/lib/format'
import { STRATEGY_HELP, STRATEGY_LABEL, STRATEGY_TABS, firstSeen, formatDaysToSell, itemLabel } from '@/lib/opportunities'
import { useOpportunities, useSparks } from '@/lib/queries'
import { cn } from '@/lib/utils'

const columns: ColumnDef<Opportunity, unknown>[] = [
  {
    id: 'expand',
    header: '',
    enableSorting: false,
    enableHiding: false,
    meta: { desktopOnly: true },
    cell: () => <ChevronRight className="size-4 text-muted" aria-hidden />,
  },
  {
    id: 'name',
    accessorFn: (o) => itemLabel(o),
    header: 'Item',
    enableHiding: false,
    cell: ({ row: { original: o } }) => (
      <div className="flex flex-col gap-0.5">
        <span className="flex items-center gap-1.5">
          <ItemLink skuId={o.sku_id} name={o.name ?? `item ${o.item_id}`} quality={o.quality} icon={o.icon} suffix={o.suffix_name} className="max-w-64" />
          <NewBadge o={o} />
        </span>
        <span className="flex flex-wrap gap-1">
          <StrategyBadge o={o} />
          <OthersBadge n={o.others} />
        </span>
      </div>
    ),
  },
  {
    id: 'spark',
    header: '7 days',
    enableSorting: false,
    meta: { label: '7-day price line' },
    // the price where the plan sells
    cell: ({ row: { original: o } }) => <SparkCell house={o.sell_house} sku={o.sku_id} />,
  },
  {
    id: 'qty',
    accessorKey: 'qty',
    header: 'Qty',
    meta: { numeric: true, label: 'Quantity' },
  },
  {
    id: 'max_buy_price',
    accessorKey: 'max_buy_price',
    header: 'Buy limit',
    meta: { numeric: true, label: 'Buy at or below' },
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
  {
    id: 'roi',
    accessorKey: 'roi',
    header: 'Return',
    meta: { numeric: true },
    cell: ({ row }) => formatPct(row.original.roi),
  },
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
  {
    id: 'confidence',
    accessorKey: 'confidence',
    header: 'Confidence',
    cell: ({ row }) => <ConfidenceMeter value={row.original.confidence} />,
  },
  {
    id: 'first_seen',
    accessorFn: (o) => firstSeen(o),
    header: 'Since',
    meta: { numeric: true, label: 'Recommended since' },
    cell: ({ row: { original: o } }) => (
      <span title={`First recommended ${formatTime(o.first_seen ?? o.generated_at)}`}>{formatDuration(ageMinutes(o.first_seen ?? o.generated_at) ?? 0)}</span>
    ),
  },
  {
    id: 'score',
    accessorKey: 'score',
    header: 'Score',
    meta: { numeric: true },
    cell: ({ row }) => row.original.score.toFixed(3),
  },
]

/** Hidden until the user shows them: return and score (both are in the row's full plan)
 * and "Since" (the New chip says what came since the last visit).
 * Phones start with item, quantity, buy price and conservative profit. */
const DEFAULT_HIDDEN = PHONE ? ['spark', 'buy_cost', 'sell_price', 'exp_profit', 'roi', 'days_to_sell', 'first_seen', 'score'] : ['roi', 'first_seen', 'score']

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

  const [hidden, setHidden] = useState<string[]>(DEFAULT_HIDDEN)
  const sparks = useSparks(useMemo(() => rows.slice(0, 200).map((o) => ({ house: o.sell_house, sku: o.sku_id })), [rows]))
  const best = rows[0]
  const { cooldowns = [], full = [] } = data.data ?? {}
  const held = data.data?.rows.length === 0 && mustWait(cooldowns, full)

  const counts = data.data?.counts ?? {}
  const total = Object.values(counts).reduce((s, n) => s + (n ?? 0), 0)
  const s = data.data?.settings
  // Warn when a house the listed plans buy or sell on has a snapshot 75 minutes old or more.
  // Without trades on Blackwater there is one house and no cross-house trade: neither is offered.
  const houses = data.data?.houses ?? []
  const tabs = STRATEGY_TABS.filter((t) => t !== 'route' || houses.length > 1 || strategy === t)
  const used = new Set(rows.flatMap((o) => [o.buy_house, o.sell_house]))
  const stale = data.data?.snapshots.some((x) => x.stale && used.has(x.house_id))

  return (
    <div>
      <PageHeader
        title="Flips"
        eyebrow={
          s ? (
            <span className="inline-flex flex-wrap items-center gap-x-2">
              {s.profile} profile · {formatInt(total)} {total === 1 ? 'opportunity' : 'opportunities'}
              {/* The API sends the best scores only when more than its limit matched. */}
              {data.data?.truncated && <span data-testid="flips-truncated">The best {formatInt(data.data.rows.length)} are shown.</span>}
              <InfoPopover label="The rules of your profile" to="/help/how-recommendations-work" linkText="How recommendations work">
                <p data-testid="profile-rules">
                  Profile <b className="text-text">{s.profile}</b>, tiers {s.tiers.join(', ')}, return at least {formatPct(s.min_roi, 0)}, profit at
                  least {formatGold(s.min_profit)} ({formatGold(s.vendor_min_profit)} for vendor flips),{' '}
                  {s.budget ? (
                    <>
                      budget {formatGold(s.budget)}, at most {formatPct(s.max_position_pct, 0)} in one item.
                    </>
                  ) : (
                    <>no budget set, so no size cap from it.</>
                  )}
                </p>
                <p>
                  A craft with a cooldown can earn less than that: the minimum profit counts what your characters can make in two days, the row what
                  they can make now.
                </p>
                <p>
                  Sorted by score: conservative profit per copper per day, weighted by confidence. A row opens the full plan. The 7-day line is the
                  market price where the plan sells. Every price is a limit: buy only what is listed at or below it.
                </p>
                <Link to="/settings" className="font-medium text-accent-ink hover:underline">
                  Change the profile or budget in Settings
                </Link>
              </InfoPopover>
            </span>
          ) : undefined
        }
      >
        <SnapshotAges snapshots={data.data?.snapshots} houses={houses} />
        <SavedViews
          page="flips"
          params={params}
          hidden={hidden}
          onApply={(v) => {
            setParams(new URLSearchParams(v.query), { replace: true })
            setHidden(v.hidden)
          }}
        />
      </PageHeader>
      {stale && (
        <p className="mb-3 rounded-md bg-warn/13 px-3 py-2 text-sm text-warn">
          The newest snapshot of a house these plans use is 75 minutes old or more: prices may have moved since these plans were made.
        </p>
      )}
      <div className="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Strategy">
        {(['', ...tabs] as const).map((t) => (
          <button
            key={t || 'all'}
            role="tab"
            aria-selected={strategy === t}
            title={t ? STRATEGY_HELP[t] : 'Every strategy'}
            onClick={() => update({ strategy: t })}
            className={cn(
              'inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-table font-medium',
              strategy === t ? 'bg-accent-soft text-accent-ink' : 'bg-surface-2 text-muted hover:text-text',
            )}
          >
            {t ? STRATEGY_LABEL[t] : 'All'} <span className="tabular text-xs opacity-70">{t ? (counts[t] ?? 0) : total}</span>
          </button>
        ))}
      </div>
      <FilterSheet active={[house, minConf, q].filter(Boolean).length} className="mb-3 flex flex-wrap items-end gap-3">
        {(houses.length > 1 || house) && (
          <div className="flex flex-col gap-1">
            <Label htmlFor="flips-house">House</Label>
            <Select id="flips-house" value={house} onChange={(e) => update({ house: e.target.value })}>
              <option value="">All</option>
              {[...new Set([...houses, ...(house ? [Number(house)] : [])])].map((id) => (
                <option key={id} value={String(id)}>
                  {HOUSE_NAMES[id] ?? id}
                </option>
              ))}
            </Select>
          </div>
        )}
        <div className="flex flex-col gap-1">
          <Label htmlFor="flips-conf">Confidence</Label>
          <Select id="flips-conf" value={minConf} onChange={(e) => update({ min_conf: e.target.value })}>
            <option value="">Any</option>
            <option value="0.4">Medium or high</option>
            <option value="0.7">High</option>
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="flips-q">Item</Label>
          <Input id="flips-q" value={q} onChange={(e) => update({ q: e.target.value })} placeholder="Name…" className="h-9 md:w-48" />
        </div>
      </FilterSheet>
      {data.isError ? (
        <p className="text-sm text-neg">Could not load opportunities: {String(data.error.message)}</p>
      ) : (
        <SparkContext.Provider value={sparks}>
          {best && <Best o={best} points={sparks.get(best.sell_house, best.sku_id)} span={sparks.span} />}
          <Card className="p-3">
            <DataTable
              columns={columns}
              data={rows}
              pageSize={50}
              showFilter={false}
              getRowId={(o) => String(o.opp_id)}
              renderExpanded={(o) => <OpportunityPlan o={o} />}
              hidden={hidden}
              onHiddenChange={setHidden}
              toolbar={
                <>
                  <CopyShoppingList rows={rows} />
                  <CopyForTsm rows={rows} />
                </>
              }
              empty={data.isPending ? 'Loading…' : held ? 'Nothing to do right now.' : 'No opportunity passes the rules right now.'}
            />
          </Card>
        </SparkContext.Provider>
      )}
      {held && (
        <p className="mt-2 text-sm text-muted" data-testid="flips-waits">
          A craft that passes the rules has to wait, and nothing else passes them. {waitTexts(cooldowns, full).join(' ')}
        </p>
      )}
      {data.data && total === 0 && !s?.trade_blackwater && s?.home_house !== BLACKWATER && (
        <p className="mt-2 text-sm text-muted" data-testid="blackwater-off">
          Trades on Blackwater are switched off.{' '}
          <Link to="/settings" className="font-medium text-accent-ink hover:underline">
            Switch them on in Settings
          </Link>
        </p>
      )}
      {!data.isPending && rows.length === 0 && <ReadinessNote house={house ? Number(house) : undefined} className="mt-2" />}
    </div>
  )
}

/** The first plan of the list (the best score under the filters), said in full. */
function Best({ o, points, span }: { o: Opportunity; points: [number, number][] | undefined; span: [number, number] }) {
  return (
    <Card data-testid="best-flip" className="mb-4 bg-(image:--plan-glow) p-4 md:p-5">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
        <div className="flex min-w-0 flex-1 basis-80 gap-3">
          <ItemIcon icon={o.icon} quality={o.quality} size="lg" />
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <span className="text-label font-medium text-muted">Best score right now</span>
              <NewBadge o={o} />
              <StrategyBadge o={o} />
            </div>
            <ItemLink skuId={o.sku_id} name={o.name ?? `item ${o.item_id}`} quality={o.quality} icon={o.icon} suffix={o.suffix_name} showIcon={false} className="text-h2" />
            <PlanSentence o={o} className="mt-1.5 max-w-2xl text-sm" />
          </div>
        </div>
        <Sparkline points={points} span={span} width={150} height={44} label="Market price, last 7 days" className="max-md:hidden" />
        <dl className="flex flex-wrap gap-x-7 gap-y-2">
          <div>
            <dt className="text-label text-muted">Expected profit</dt>
            <dd className="text-h2">
              <GoldAmount copper={o.exp_profit} signed />
            </dd>
          </div>
          <div>
            <dt className="text-label text-muted">Conservative</dt>
            <dd className="text-h2">
              <GoldAmount copper={o.cons_profit} signed />
            </dd>
          </div>
          <div>
            <dt className="text-label text-muted">Confidence</dt>
            <dd className="flex h-[26px] items-center">
              <ConfidenceMeter value={o.confidence} />
            </dd>
          </div>
        </dl>
      </div>
    </Card>
  )
}
