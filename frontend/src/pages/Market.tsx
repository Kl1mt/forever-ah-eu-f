import type { ColumnDef, PaginationState, SortingState } from '@tanstack/react-table'
import { Activity, Eye, RotateCcw, TrendingDown, Waves } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { ChangePct } from '@/components/Change'
import { Estimated, GlossaryLink, NotEnoughHistory } from '@/components/Confidence'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { ItemSearch } from '@/components/ItemSearch'
import { PageHeader } from '@/components/Layout'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input, Label, NativeSelect } from '@/components/ui/input'
import { HOUSE_NAMES, QUALITY_NAMES, type MarketRow } from '@/lib/api'
import { TIER_HELP, zWord } from '@/lib/analytics'
import { formatDays, formatInt, formatPct, formatRate } from '@/lib/format'
import { useClasses, useMarket, useSettings } from '@/lib/queries'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 50
/** "Liquid commodities" preset: commodities selling at least this many units a day. */
const LIQUID_MIN_SOLD = 20
const DEFAULT_SORT = 'value'
/** Phones start with fewer columns (the column chooser brings the others back). */
const NARROW = typeof window !== 'undefined' && window.matchMedia('(max-width: 640px)').matches

/** The filter keys kept in the URL (the API's query names, plus sort, order, page). */
const FILTER_KEYS = ['house', 'class', 'subclass', 'quality', 'q', 'kind', 'min_sold', 'watch', 'max_z', 'tier', 'cycle'] as const
/** "Cheap against fair value" preset (spec 06): z under this, tier A or B. */
const CHEAP_Z = -1.5

/** A statistic of the row: "not enough history" when the job computed the row but the
 * value's sufficiency rule failed, a dash when the job has not seen the sku yet. */
function StatCell({ row, value }: { row: MarketRow; value: React.ReactNode | null }) {
  if (value != null) return <>{value}</>
  if (row.tier == null) return <span className="text-muted-foreground">–</span>
  return <NotEnoughHistory className="whitespace-normal leading-tight" />
}

function SoldPerDay({ row }: { row: MarketRow }) {
  if (row.sold_per_day == null) return <NotEnoughHistory className="whitespace-normal leading-tight" />
  return (
    <span className="tabular">
      {formatRate(row.sold_per_day)}
      <Estimated />
    </span>
  )
}

const columns: ColumnDef<MarketRow, unknown>[] = [
  {
    id: 'name',
    accessorKey: 'name',
    header: 'Item',
    enableHiding: false,
    cell: ({ row: { original: r } }) => (
      <ItemLink skuId={r.sku_id} name={r.name ?? `item ${r.item_id}`} quality={r.quality} icon={r.icon} suffix={r.suffix_name} className="max-w-72" />
    ),
  },
  {
 id: 'min_price',
 accessorKey: 'min_price', header: 'Lowest', meta: { numeric: true }, cell: ({ row }) => <GoldAmount copper={row.original.min_price} /> },
  {
 id: 'mkt_price',
 accessorKey: 'mkt_price', header: 'Market', meta: { numeric: true }, cell: ({ row }) => <GoldAmount copper={row.original.mkt_price} /> },
  {
 id: 'qty',
 accessorKey: 'qty', header: 'Qty', meta: { numeric: true }, cell: ({ row }) => formatInt(row.original.qty) },
  {
    id: 'chg_24h',
    accessorKey: 'chg_24h',
    header: '24 h',
    meta: { numeric: true, label: 'Change 24 h' },
    cell: ({ row }) => <ChangePct value={row.original.chg_24h} />,
  },
  {
    id: 'chg_7d',
    accessorKey: 'chg_7d',
    header: '7 d',
    meta: { numeric: true, label: 'Change 7 d' },
    cell: ({ row }) => <ChangePct value={row.original.chg_7d} />,
  },
  {
 id: 'sold_per_day',
 accessorKey: 'sold_per_day', header: 'Sold / day', meta: { numeric: true }, cell: ({ row }) => <SoldPerDay row={row.original} /> },
  {
    id: 'days_supply',
    accessorKey: 'days_supply',
    header: 'Supply',
    meta: { numeric: true, label: 'Days of supply' },
    cell: ({ row: { original: r } }) =>
      r.sold_per_day == null ? (
        <span className="text-muted-foreground">–</span>
      ) : (
        <span className="tabular" title="listed quantity / sold per day">
          {formatDays(r.days_supply, r.sold_per_day)}
          <Estimated />
        </span>
      ),
  },
  {
    id: 'fv',
    accessorKey: 'fv',
    header: 'Fair value',
    meta: { numeric: true, label: 'Fair value (7 d)' },
    cell: ({ row: { original: r } }) => <StatCell row={r} value={r.fv != null ? <GoldAmount copper={r.fv} /> : null} />,
  },
  {
    id: 'z',
    accessorKey: 'z',
    header: 'z',
    meta: { numeric: true, label: 'z (cheap below 0)' },
    cell: ({ row: { original: r } }) => (
      <StatCell
        row={r}
        value={
          r.z != null ? (
            <span
              className={cn('tabular', r.z <= CHEAP_Z ? 'text-ok' : r.z >= -CHEAP_Z ? 'text-warn' : undefined)}
              title={`${zWord(r.z)} against the last 7 days`}
            >
              {r.z >= 0 ? '+' : ''}
              {r.z.toFixed(2)}
            </span>
          ) : null
        }
      />
    ),
  },
  {
    id: 'tier',
    accessorKey: 'tier',
    header: 'Tier',
    meta: { label: 'Liquidity tier' },
    cell: ({ row: { original: r } }) =>
      r.tier == null ? (
        <span className="text-muted-foreground">–</span>
      ) : (
        <span className="inline-flex items-center gap-1">
          <GlossaryLink term="tier" title={TIER_HELP[r.tier]}>
            <Badge variant={r.tier === 'A' || r.tier === 'B' ? 'ok' : 'outline'}>{r.tier}</Badge>
          </GlossaryLink>
          {r.tradable && (
            <span className="text-xs text-muted-foreground" title={`tradable ${r.seas_kind} cycle, swing ${formatPct(r.seas_amp)} (log), consistency ${formatPct(r.seas_consistency, 0)}`}>
              ∿
            </span>
          )}
        </span>
      ),
  },
  {
    id: 'seas_amp',
    accessorKey: 'seas_amp',
    header: 'Cycle',
    meta: { numeric: true, label: 'Cycle swing' },
    cell: ({ row: { original: r } }) =>
      r.seas_amp == null ? (
        <span className="text-muted-foreground">–</span>
      ) : (
        <span className={cn('tabular', r.tradable ? 'text-ok' : undefined)} title={`${r.seas_kind} pattern, consistency ${formatPct(r.seas_consistency, 0)}`}>
          {((Math.exp(r.seas_amp) - 1) * 100).toFixed(1)}%
        </span>
      ),
  },
  {
    id: 'item_level',
    accessorKey: 'item_level',
    header: 'iLvl',
    meta: { numeric: true, label: 'Item level' },
    cell: ({ row }) => formatInt(row.original.item_level),
  },
]

export function MarketPage() {
  const [params, setParams] = useSearchParams()
  const settings = useSettings()
  const home = settings.data?.settings.home_house ?? null
  const houseOptions = settings.data?.options.home_house ?? [111, 114, 117]
  const house = Number(params.get('house')) || home
  const classes = useClasses(house)

  // The name filter is typed into local state and written to the URL after a pause.
  const [qText, setQText] = useState(params.get('q') ?? '')
  const urlQ = params.get('q') ?? ''
  useEffect(() => {
    if (qText.trim() === urlQ) return
    const id = window.setTimeout(() => update({ q: qText.trim() || null }), 300)
    return () => window.clearTimeout(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- update is stable enough; urlQ re-syncs below
  }, [qText])
  // Presets and Reset change the URL: take its value (state adjusted during render).
  const [seenUrlQ, setSeenUrlQ] = useState(urlQ)
  if (urlQ !== seenUrlQ) {
    setSeenUrlQ(urlQ)
    if (urlQ !== qText.trim()) setQText(urlQ)
  }

  const sort = params.get('sort') ?? DEFAULT_SORT
  const order = params.get('order') === 'asc' ? 'asc' : 'desc'
  const pageIndex = Math.max(0, (Number(params.get('page')) || 1) - 1)

  /** Change URL keys (null removes); any filter change goes back to page 1. */
  function update(changes: Record<string, string | null>, keepPage = false) {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        for (const [k, v] of Object.entries(changes)) {
          if (v == null || v === '') next.delete(k)
          else next.set(k, v)
        }
        if (!keepPage) next.delete('page')
        return next
      },
      { replace: true },
    )
  }

  const apiQuery = useMemo(() => {
    const q = new URLSearchParams()
    for (const k of FILTER_KEYS) {
      const v = params.get(k)
      if (v) q.set(k, k === 'watch' ? 'true' : v)
    }
    if (house) q.set('house', String(house))
    q.set('sort', sort)
    q.set('order', order)
    q.set('limit', String(PAGE_SIZE))
    q.set('offset', String(pageIndex * PAGE_SIZE))
    return q.toString()
  }, [params, house, sort, order, pageIndex])

  const market = useMarket(apiQuery)
  const sorting: SortingState = sort === DEFAULT_SORT ? [] : [{ id: sort, desc: order === 'desc' }]
  const pagination: PaginationState = { pageIndex, pageSize: PAGE_SIZE }
  const classId = params.get('class')
  const subclasses = classes.data?.items.find((c) => String(c.class_id) === classId)?.subclasses ?? []
  const filtered = FILTER_KEYS.some((k) => k !== 'house' && params.get(k))

  return (
    <>
      <PageHeader title="Market">
        <SnapshotAge ts={market.data?.snapshot_ts} />
        <ItemSearch />
      </PageHeader>

      <div className="mb-3 flex flex-wrap gap-2">
        <Button
          size="sm"
          variant={params.get('kind') === 'commodity' && params.get('min_sold') ? 'default' : 'outline'}
          onClick={() =>
            setParams({ kind: 'commodity', min_sold: String(LIQUID_MIN_SOLD), sort: 'sold_per_day', order: 'desc', ...(params.get('house') ? { house: params.get('house')! } : {}) }, { replace: true })
          }
        >
          <Waves /> Liquid commodities
        </Button>
        <Button
          size="sm"
          variant={params.get('max_z') === String(CHEAP_Z) && params.get('tier') === 'AB' ? 'default' : 'outline'}
          onClick={() =>
            setParams({ max_z: String(CHEAP_Z), tier: 'AB', sort: 'z', order: 'asc', ...(params.get('house') ? { house: params.get('house')! } : {}) }, { replace: true })
          }
        >
          <TrendingDown /> Cheap against fair value
        </Button>
        <Button
          size="sm"
          variant={params.get('cycle') === 'weekly' ? 'default' : 'outline'}
          onClick={() => setParams({ cycle: 'weekly', sort: 'seas_amp', order: 'desc', ...(params.get('house') ? { house: params.get('house')! } : {}) }, { replace: true })}
        >
          <Activity /> Strong weekly cycle
        </Button>
        <Button
          size="sm"
          variant={params.get('watch') ? 'default' : 'outline'}
          onClick={() => setParams({ watch: '1', ...(params.get('house') ? { house: params.get('house')! } : {}) }, { replace: true })}
        >
          <Eye /> My watchlist
        </Button>
        {filtered && (
          <Button size="sm" variant="ghost" onClick={() => setParams(params.get('house') ? { house: params.get('house')! } : {}, { replace: true })}>
            <RotateCcw /> Reset
          </Button>
        )}
      </div>

      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-8">
        <Field label="House" id="f-house">
          <NativeSelect id="f-house" value={house ?? ''} onChange={(e) => update({ house: e.target.value })}>
            {houseOptions.map((h) => (
              <option key={h} value={h}>
                {HOUSE_NAMES[h] ?? h}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Name" id="f-q" className="col-span-2 sm:col-span-1">
          <Input id="f-q" value={qText} onChange={(e) => setQText(e.target.value)} placeholder="name, suffix or id" />
        </Field>
        <Field label="Type" id="f-kind">
          <NativeSelect id="f-kind" value={params.get('kind') ?? ''} onChange={(e) => update({ kind: e.target.value })}>
            <option value="">All</option>
            <option value="commodity">Commodities</option>
            <option value="gear">Gear and other</option>
          </NativeSelect>
        </Field>
        <Field label="Quality" id="f-quality">
          <NativeSelect id="f-quality" value={params.get('quality') ?? ''} onChange={(e) => update({ quality: e.target.value })}>
            <option value="">Any</option>
            {/* Forever items are Poor..Legendary (0-5); 6 Artifact and 7 Heirloom are retail-only. */}
            {QUALITY_NAMES.slice(0, 6).map((n, i) => (
              <option key={n} value={i}>
                {n}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Class" id="f-class">
          <NativeSelect id="f-class" value={classId ?? ''} onChange={(e) => update({ class: e.target.value, subclass: null })}>
            <option value="">Any</option>
            {classes.data?.items.map((c) => (
              <option key={c.class_id} value={c.class_id}>
                {c.name}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Subclass" id="f-subclass">
          <NativeSelect
            id="f-subclass"
            value={params.get('subclass') ?? ''}
            disabled={!subclasses.length}
            onChange={(e) => update({ subclass: e.target.value })}
          >
            <option value="">Any</option>
            {subclasses.map((s) => (
              <option key={s.subclass_id} value={s.subclass_id}>
                {s.name}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Tier" id="f-tier">
          <NativeSelect id="f-tier" value={params.get('tier') ?? ''} onChange={(e) => update({ tier: e.target.value })}>
            <option value="">Any</option>
            <option value="A">A</option>
            <option value="AB">A or B</option>
            <option value="ABC">A to C</option>
            <option value="D">D</option>
          </NativeSelect>
        </Field>
        <Field label="Min sold / day" id="f-min-sold">
          <Input
            id="f-min-sold"
            inputMode="decimal"
            value={params.get('min_sold') ?? ''}
            onChange={(e) => update({ min_sold: e.target.value.replace(/[^0-9.]/g, '') })}
            placeholder="0"
          />
        </Field>
      </div>

      {market.isError ? (
        <p className="text-sm text-destructive">Could not load the market: {market.error.message}</p>
      ) : (
        <DataTable
          key={params.get('cycle') ? 'cycle' : 'plain'}
          columns={columns}
          data={market.data?.items ?? []}
          pageSize={PAGE_SIZE}
          empty={market.isPending ? 'Loading…' : params.get('watch') ? 'Your watchlist on this house is empty.' : 'No item matches these filters.'}
          initialHidden={
            NARROW
              ? { item_level: true, min_price: true, qty: true, chg_7d: true, days_supply: true, fv: true, z: true, tier: true, seas_amp: true }
              : { item_level: true, seas_amp: params.get('cycle') == null }
          }
          server={{
            rowCount: market.data?.total ?? 0,
            pagination,
            onPaginationChange: (u) => {
              const next = typeof u === 'function' ? u(pagination) : u
              update({ page: next.pageIndex ? String(next.pageIndex + 1) : null }, true)
            },
            sorting,
            onSortingChange: (u) => {
              const next = typeof u === 'function' ? u(sorting) : u
              const s = next[0]
              update({ sort: s ? s.id : null, order: s ? (s.desc ? 'desc' : 'asc') : null })
            },
          }}
        />
      )}
      <p className="mt-3 text-xs text-muted-foreground">
        Default order: value listed (market price × quantity). Sold per day is inferred over the last 7 days and needs 48 observed hours.
        Prices are from the newest snapshot; changes compare the market price with the one nearest to 24 hours and 7 days earlier. Fair value is the median
        daily price of the last 7 days (needs 3 covered days); z is the distance of the market price from it in units of hourly volatility (below {CHEAP_Z}{' '}
        is cheap). Tier A to D ranks liquidity; ∿ marks a tradable price cycle.
      </p>
    </>
  )
}

function Field({ label, id, className, children }: { label: string; id: string; className?: string; children: React.ReactNode }) {
  return (
    <div className={cn('flex flex-col gap-1', className)}>
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  )
}
