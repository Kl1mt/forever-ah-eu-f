import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { Bell, Eye, EyeOff } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { ChangePct } from '@/components/Change'
import { Chart } from '@/components/Chart'
import { Estimated, NotEnoughHistory } from '@/components/Confidence'
import { ReadinessNote } from '@/components/Readiness'
import { GoldAmount } from '@/components/GoldAmount'
import { iconUrl, ItemTooltipHover, PLACEHOLDER_ICON, QUALITY_CLASS } from '@/components/ItemLink'
import { ItemRecipes } from '@/components/ItemRecipes'
import { ItemSearch } from '@/components/ItemSearch'
import { OpportunityPlan, SnapshotAges, StrategyBadge } from '@/components/OpportunityPlan'
import { PageHeader } from '@/components/Layout'
import { AlertRuleDialog, type AlertRuleInit } from '@/components/AlertRuleDialog'
import { TradeDialog, type TradeFormInit } from '@/components/TradeForm'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { NativeSelect } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, HOUSE_NAMES, QUALITY_NAMES, type PositionRow, type BookLevel, type HistoryPoint, type OpportunitiesResponse, type SkuDetail, type SkuStats } from '@/lib/api'
import { formatDays, formatGold, formatInt, formatPct, formatRate, formatTime } from '@/lib/format'
import { useNow } from '@/lib/hooks'
import { useOpportunities, usePositions, useSettings, useSku, useSkuBook, useSkuHistory, useSkuHouses } from '@/lib/queries'
import { cn } from '@/lib/utils'
import { LedgerTable, PositionsTable, soldInit } from '@/pages/Inventory'
import { AnalyticsStats, ForecastCard, SeasonalityCard } from '@/pages/ItemAnalytics'

const RANGES = [
  { key: '24h', label: '24 h', hours: 24 },
  { key: '7d', label: '7 d', hours: 24 * 7 },
  { key: '30d', label: '30 d', hours: 24 * 30 },
  { key: 'all', label: 'All', hours: null },
] as const
type RangeKey = (typeof RANGES)[number]['key']

/** Book levels in the depth chart: up to this multiple of the lowest price. */
const DEPTH_PRICE_SPAN = 3
const BOOK_ROWS = 25
const NO_POINTS: HistoryPoint[] = []
const NO_LEVELS: BookLevel[] = []

function qualityClass(q: number | null | undefined): string {
  const name = q == null ? 'COMMON' : (QUALITY_NAMES[q] ?? 'Common').toUpperCase()
  return QUALITY_CLASS[name] ?? 'text-q-common'
}

export function ItemPage() {
  const { skuId } = useParams()
  const sku = Number(skuId)
  const [params, setParams] = useSearchParams()
  const settings = useSettings()
  const house = Number(params.get('house')) || settings.data?.settings.home_house || null
  const detail = useSku(sku, house)
  const opps = useOpportunities(`sku=${sku}`, Number.isInteger(sku) && sku > 0)
  const positions = usePositions()

  if (!Number.isInteger(sku) || sku <= 0) return <p className="text-sm text-destructive">Not an item id: {skuId}</p>
  if (detail.isError)
    return (
      <>
        <PageHeader title="Item">
          <ItemSearch />
        </PageHeader>
        <p className="text-sm text-destructive">{detail.error.message}</p>
      </>
    )
  if (!detail.data) return <Skeleton className="h-96 w-full" />
  const d = detail.data
  const setHouse = (h: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        next.set('house', h)
        return next
      },
      { replace: true },
    )

  return (
    <div className="flex min-w-0 flex-col gap-4 [&>*]:min-w-0">
      <Header d={d} house={d.house.house_id} onHouse={setHouse} houseOptions={settings.data?.options.home_house ?? [111, 114, 117]} />
      {d.variants.length > 1 && <Variants d={d} />}
      <PriceChart
        sku={sku}
        house={d.house.house_id}
        fv={d.analytics?.fv ?? null}
        fvCons={d.analytics?.fv_cons ?? null}
        avgCost={positions.data?.items.find((p) => p.sku_id === sku && p.house_id === d.house.house_id)?.avg_cost ?? null}
      />
      <ItemOpportunities data={opps.data} pending={opps.isPending} />
      <div className="grid gap-4 xl:grid-cols-2 [&>*]:min-w-0">
        <SeasonalityCard sku={sku} house={d.house.house_id} />
        <ForecastCard sku={sku} house={d.house.house_id} lastPrice={d.latest?.mkt_price ?? null} />
      </div>
      <Houses sku={sku} current={d.house.house_id} />
      <div className="grid gap-4 xl:grid-cols-2 [&>*]:min-w-0">
        <OrderBook
          sku={sku}
          house={d.house.house_id}
          limit={opps.data?.rows.find((o) => o.buy_house === d.house.house_id)?.max_buy_price ?? null}
        />
        <RawStats d={d} />
      </div>
      <MyPosition d={d} rows={positions.data?.items.filter((p) => p.sku_id === sku) ?? []} />
      <ItemRecipes itemId={d.sku.item_id} house={d.house.house_id} />
    </div>
  )
}

// ---------------------------------------------------------------- header

function Header({
  d,
  house,
  onHouse,
  houseOptions,
}: {
  d: SkuDetail
  house: number
  onHouse: (h: string) => void
  houseOptions: number[]
}) {
  const it = d.sku
  const l = d.latest
  const src = iconUrl(it.icon, it.icon_status)
  const name = `${it.name ?? `item ${it.item_id}`}${it.suffix_name ? ` ${it.suffix_name}` : ''}`
  const enough = l?.sold_per_day != null
  return (
    <>
      <PageHeader title="Item">
        <ItemSearch />
      </PageHeader>
      <Card>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap items-start gap-3">
            <ItemTooltipHover skuId={it.sku_id}>
              <img
                src={src}
                alt=""
                width={48}
                height={48}
                className="size-12 shrink-0 rounded-md border border-black/60 bg-muted"
                onError={(e) => {
                  if (!e.currentTarget.src.endsWith(PLACEHOLDER_ICON)) e.currentTarget.src = PLACEHOLDER_ICON
                }}
              />
            </ItemTooltipHover>
            <div className="min-w-0 flex-1">
              <h2 className={cn('text-lg font-semibold break-words', qualityClass(it.quality))}>
                <ItemTooltipHover skuId={it.sku_id}>
                  <span data-testid="item-title">{name}</span>
                </ItemTooltipHover>
              </h2>
              <div className="mt-1 flex flex-wrap gap-1.5 text-xs">
                <Badge variant="outline">{d.kind === 'commodities' || it.is_commodity ? 'commodity' : 'gear / other'}</Badge>
                {it.class_name && (
                  <Badge variant="outline">
                    {it.class_name}
                    {it.subclass_name ? ` · ${it.subclass_name}` : ''}
                  </Badge>
                )}
                {it.item_level ? <Badge variant="outline">item level {it.item_level}</Badge> : null}
                {it.required_level ? <Badge variant="outline">requires level {it.required_level}</Badge> : null}
                <Badge variant="outline">id {it.item_id}</Badge>
                {it.bonus_key && <Badge variant="outline">bonus {it.bonus_key}</Badge>}
              </div>
            </div>
            <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
              <NativeSelect aria-label="House" value={house} onChange={(e) => onHouse(e.target.value)} className="h-8 w-auto">
                {houseOptions.map((h) => (
                  <option key={h} value={h}>
                    {HOUSE_NAMES[h] ?? h}
                  </option>
                ))}
              </NativeSelect>
              <SnapshotAge ts={d.snapshot_ts} />
              <WatchButton sku={it.sku_id} house={house} watched={d.watched} />
              <AlertMeButton d={d} house={house} />
            </div>
          </div>
          {l == null ? (
            <p className="text-sm text-muted-foreground">
              Not listed on {d.house.name} in the newest snapshot.
              {d.last_seen ? (
                <>
                  {' '}
                  Last seen {formatTime(d.last_seen.ts)}: {formatInt(d.last_seen.qty)} listed, lowest <GoldAmount copper={d.last_seen.min_price} />.
                </>
              ) : (
                ' Never seen on this house.'
              )}
            </p>
          ) : (
            <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4 lg:grid-cols-8">
              <Stat label="Lowest" value={<GoldAmount copper={l.min_price} />} />
              <Stat label="Market price" value={<GoldAmount copper={l.mkt_price} />} />
              <Stat label="Median" value={<GoldAmount copper={l.median_price} />} />
              <Stat label="Listed" value={`${formatInt(l.qty)} (${formatInt(l.n_auctions)} auctions)`} />
              <Stat
                label="Change 24 h / 7 d"
                value={
                  <>
                    <ChangePct value={l.chg_24h} /> / <ChangePct value={l.chg_7d} />
                  </>
                }
              />
              <Stat
                label="Sold per day"
                value={
                  enough ? (
                    <>
                      {formatRate(l.sold_per_day)}
                      <Estimated />
                    </>
                  ) : (
                    <NotEnoughHistory need="48 h" />
                  )
                }
              />
              <Stat
                label="Days of supply"
                value={
                  enough ? (
                    <>
                      {formatDays(l.days_supply, l.sold_per_day)}
                      <Estimated />
                    </>
                  ) : (
                    <NotEnoughHistory />
                  )
                }
              />
              <Stat label="Vendor sells for" value={<GoldAmount copper={it.vendor_sell} />} />
            </dl>
          )}
          <AnalyticsStats a={d.analytics} />
        </CardContent>
      </Card>
    </>
  )
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm font-medium tabular">{value}</dd>
    </div>
  )
}

function WatchButton({ sku, house, watched }: { sku: number; house: number; watched: boolean }) {
  const qc = useQueryClient()
  const toggle = useMutation({
    mutationFn: () =>
      watched
        ? api(`/watchlist?sku_id=${sku}&house=${house}`, { method: 'DELETE' })
        : api('/watchlist', { method: 'PUT', json: { sku_id: sku, house_id: house } }),
    onSuccess: () => {
      toast.success(watched ? 'Removed from the watchlist' : `Watching on ${HOUSE_NAMES[house] ?? house}`)
      void qc.invalidateQueries({ queryKey: ['sku', sku] })
      void qc.invalidateQueries({ queryKey: ['market'] })
    },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Button size="sm" variant={watched ? 'default' : 'outline'} onClick={() => toggle.mutate()} disabled={toggle.isPending}>
      {watched ? <EyeOff /> : <Eye />} {watched ? 'Unwatch' : 'Watch'}
    </Button>
  )
}

// ---------------------------------------------------------------- variants

/** "Alert me" (P11): a price or z rule for this item on this house, starting from today's
 * lowest price. */
function AlertMeButton({ d, house }: { d: SkuDetail; house: number }) {
  const [init, setInit] = useState<AlertRuleInit | null>(null)
  const it = d.sku
  const item = { sku_id: it.sku_id, name: it.name, quality: it.quality, icon: it.icon, suffix_name: it.suffix_name }
  const min = d.latest?.min_price ?? d.last_seen?.min_price ?? null
  const mkt = d.latest?.mkt_price ?? d.last_seen?.mkt_price ?? null
  const at = (price: number | null) => (price != null ? { price } : {})
  const open = () =>
    setInit({
      kind: 'price_below',
      item,
      params: { house_id: house, sku_id: it.sku_id, ...at(min) },
      presets: { price_below: at(min), price_above: at(mkt), z_below: { z: -2 } },
      context: `Now on ${d.house.name}: lowest ${min != null ? formatGold(min) : '–'}, market ${mkt != null ? formatGold(mkt) : '–'}.`,
    })
  return (
    <>
      <Button size="sm" variant="outline" onClick={open}>
        <Bell /> Alert me
      </Button>
      {init && <AlertRuleDialog init={init} onClose={() => setInit(null)} />}
    </>
  )
}

function Variants({ d }: { d: SkuDetail }) {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const qs = params.toString()
  const label = (v: SkuDetail['variants'][number]) => v.suffix_name ?? (v.bonus_key ? `bonus ${v.bonus_key}` : 'no suffix')
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle>Variants ({d.variants.length})</CardTitle>
        <NativeSelect
          aria-label="Variant"
          value={d.sku.sku_id}
          onChange={(e) => navigate(`/item/${e.target.value}${qs ? `?${qs}` : ''}`)}
          className="h-8 w-auto max-w-full"
        >
          {d.variants.map((v) => (
            <option key={v.sku_id} value={v.sku_id}>
              {label(v)}
            </option>
          ))}
        </NativeSelect>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Variant</TableHead>
              <TableHead className="text-right">Lowest</TableHead>
              <TableHead className="text-right">Market</TableHead>
              <TableHead className="text-right">Qty</TableHead>
              <TableHead className="text-right">Sold / day</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {d.variants.map((v) => (
              <TableRow key={v.sku_id} className={v.sku_id === d.sku.sku_id ? 'bg-accent/50' : undefined}>
                <TableCell>
                  <Link to={`/item/${v.sku_id}${qs ? `?${qs}` : ''}`} className={cn('hover:underline', qualityClass(d.sku.quality))}>
                    {label(v)}
                  </Link>
                </TableCell>
                <TableCell className="text-right">
                  <GoldAmount copper={v.min_price} />
                </TableCell>
                <TableCell className="text-right">
                  <GoldAmount copper={v.mkt_price} />
                </TableCell>
                <TableCell className="text-right tabular">{v.qty == null ? 'not listed' : formatInt(v.qty)}</TableCell>
                <TableCell className="text-right tabular">
                  {v.sold_per_day == null ? (
                    v.qty == null ? (
                      '–'
                    ) : (
                      <NotEnoughHistory />
                    )
                  ) : (
                    <>
                      {formatRate(v.sold_per_day)}
                      <Estimated />
                    </>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------- price chart

/** Axis labels: whole gold from 10 gold up (labels only; values stay exact in tooltips). */
function goldAxis(v: number): string {
  if (Math.abs(v) >= 100_000) return `${Math.round(v / 10_000).toLocaleString('en-US')}g`
  return formatGold(Math.round(v), { compact: true })
}

/** Fair value as a line and the band down to the conservative value (spec 06 section 1),
 * drawn across the chart on the market price series. */
function fvMarks(fv: number | null, fvCons: number | null, avgCost: number | null = null) {
  if (fv == null && avgCost == null) return {}
  const label = (name: string) => ({ show: true, position: 'insideEndTop' as const, formatter: name, color: '#c0c6cf', fontSize: 11 })
  const lines = []
  if (fv != null) lines.push({ yAxis: fv, label: label('fair value') })
  // P10: the average cost of the units you hold on this house
  if (avgCost != null)
    lines.push({ yAxis: avgCost, label: { ...label('your avg cost'), position: 'insideStartTop' as const }, lineStyle: { color: '#f2c94c', type: 'dashed' as const, width: 1.5 } })
  return {
    markLine: {
      symbol: 'none',
      silent: true,
      lineStyle: { color: '#3fb950', type: 'solid' as const, width: 1.5 },
      data: lines,
    },
    ...(fv != null && fvCons != null
      ? {
          markArea: {
            silent: true,
            itemStyle: { color: 'rgba(63,185,80,0.10)' },
            data: [[{ yAxis: fvCons }, { yAxis: fv }]] as [{ yAxis: number }, { yAxis: number }][],
          },
        }
      : {}),
  }
}

export function historyOption(
  points: HistoryPoint[],
  res: 'hour' | 'day',
  fv: number | null = null,
  fvCons: number | null = null,
  avgCost: number | null = null,
): EChartsOption {
  const t = points.map((p) => p.ts)
  const tip = (v: unknown) => (typeof v === 'number' ? formatGold(Math.round(v)) : '–')
  return {
    legend: { top: 0, type: 'scroll', data: ['Market price', 'Lowest', 'Sold', 'Listed'] },
    grid: { left: 8, right: 8, top: 40, bottom: 8 },
    tooltip: {
      trigger: 'axis',
      valueFormatter: undefined,
      formatter: (raw: unknown) => {
        const items = raw as { seriesName: string; value: [string, number | null]; marker: string }[]
        if (!items.length) return ''
        const head = formatTime(items[0].value[0])
        const lines = items.map((i) => {
          const v = i.value[1]
          const text = i.seriesName === 'Sold' || i.seriesName === 'Listed' ? formatInt(v) : tip(v)
          return `${i.marker}${i.seriesName}: ${text}${i.seriesName === 'Sold' ? ' (est.)' : ''}`
        })
        return [head, ...lines].join('<br/>')
      },
    },
    xAxis: { type: 'time', axisLabel: { hideOverlap: true } },
    yAxis: [
      { type: 'value', scale: true, axisLabel: { formatter: goldAxis } },
      { type: 'value', splitLine: { show: false }, axisLabel: { formatter: (v: number) => formatInt(v) } },
    ],
    series: [
      {
        name: 'Market price',
        type: 'line',
        showSymbol: points.length < 40,
        data: t.map((x, i) => [x, points[i].mkt_price]),
        connectNulls: false,
        ...fvMarks(fv, fvCons, avgCost),
      },
      {
        name: 'Lowest',
        type: 'line',
        showSymbol: false,
        lineStyle: { type: 'dashed', width: 1 },
        data: t.map((x, i) => [x, points[i].min_price]),
      },
      {
        name: 'Sold',
        type: 'bar',
        yAxisIndex: 1,
        barMaxWidth: res === 'day' ? 18 : 8,
        itemStyle: { color: '#3fb950' },
        data: t.map((x, i) => [x, points[i].sold_qty]),
      },
      {
        name: 'Listed',
        type: 'bar',
        yAxisIndex: 1,
        barMaxWidth: res === 'day' ? 18 : 8,
        barGap: '-100%',
        z: 1,
        itemStyle: { color: 'rgba(79,157,222,0.25)' },
        data: t.map((x, i) => [x, points[i].qty]),
      },
    ],
  }
}

function PriceChart({ sku, house, fv, fvCons, avgCost }: { sku: number; house: number; fv: number | null; fvCons: number | null; avgCost: number | null }) {
  const [range, setRange] = useState<RangeKey>('7d')
  const hours = RANGES.find((r) => r.key === range)?.hours ?? null
  // Rounded to the hour so the query key is stable between renders.
  const now = useNow(5 * 60_000)
  const from = useMemo(() => {
    if (hours == null) return null
    const t = new Date(now - hours * 3600_000)
    t.setUTCMinutes(0, 0, 0)
    return t.toISOString()
  }, [hours, now])
  const history = useSkuHistory(sku, house, from)
  const data = history.data
  const pts = data?.points ?? NO_POINTS
  const option = useMemo(() => historyOption(data?.points ?? NO_POINTS, data?.res ?? 'hour', fv, fvCons, avgCost), [data, fv, fvCons, avgCost])
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>Price history</CardTitle>
          <CardDescription>
            Market price, lowest price{fv != null ? ', fair value (green line) down to the conservative value (band)' : ''}; sold<Estimated /> and listed quantity on
            the right axis
            {history.data && history.data.res === 'day' ? ' (daily)' : history.data && history.data.bucket_hours > 1 ? ` (${history.data.bucket_hours}-hour buckets)` : ''}
          </CardDescription>
        </div>
        <div className="flex gap-1" role="group" aria-label="Range">
          {RANGES.map((r) => (
            <Button key={r.key} size="sm" variant={range === r.key ? 'default' : 'outline'} onClick={() => setRange(r.key)} aria-pressed={range === r.key}>
              {r.label}
            </Button>
          ))}
        </div>
      </CardHeader>
      <CardContent>
        {history.isPending ? (
          <Skeleton className="h-72 w-full" />
        ) : pts.filter((p) => p.mkt_price != null).length < 2 ? (
          <div className="grid h-40 place-items-center rounded-md border border-dashed">
            <NotEnoughHistory need="two priced snapshots in this range" />
          </div>
        ) : (
          <Chart option={option} height={300} />
        )}
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------- order book

/** Vertical marks on the depth chart: the break-even of the cheapest unit, an
 * opportunity's buy limit. */
export interface DepthMark {
  price: number
  label: string
  colour: string
}

export function depthOption(levels: BookLevel[], marks: DepthMark[] = []): EChartsOption {
  const low = levels[0]?.unit_price ?? 0
  const shown = levels.filter((l, i) => i === 0 || l.unit_price <= low * DEPTH_PRICE_SPAN)
  const top = shown.length ? shown[shown.length - 1].unit_price : 0
  const inView = marks.filter((m) => m.price >= low && m.price <= Math.max(top, low * DEPTH_PRICE_SPAN))
  return {
    grid: { left: 8, right: inView.length ? 28 : 8, top: 16, bottom: 8 },
    tooltip: {
      trigger: 'axis',
      formatter: (raw: unknown) => {
        const p = (raw as { value: [number, number] }[])[0]
        if (!p) return ''
        return `${formatGold(p.value[0])}<br/>${formatInt(p.value[1])} units at or below`
      },
    },
    xAxis: {
      type: 'value',
      scale: true,
      // a mark past the dearest level shown still gets drawn
      max: inView.length ? Math.ceil(Math.max(top, ...inView.map((m) => m.price)) * 1.03) : undefined,
      axisLabel: { formatter: goldAxis, hideOverlap: true },
    },
    yAxis: { type: 'value', axisLabel: { formatter: (v: number) => formatInt(v) } },
    series: [
      {
        type: 'line',
        step: 'end',
        showSymbol: false,
        areaStyle: { opacity: 0.25 },
        data: shown.map((l) => [l.unit_price, l.cum_qty]),
        markLine: inView.length
          ? {
              symbol: 'none',
              silent: true,
              data: inView.map((m) => ({
                xAxis: m.price,
                lineStyle: { color: m.colour, type: 'dashed' },
                label: { formatter: `${m.label}\n${formatGold(m.price)}`, color: m.colour, position: 'insideEndTop' },
              })),
            }
          : undefined,
      },
    ],
  }
}

function OrderBook({ sku, house, limit }: { sku: number; house: number; limit: number | null }) {
  const book = useSkuBook(sku, house)
  const data = book.data
  const levels = data?.items ?? NO_LEVELS
  const option = useMemo(() => {
    const marks: DepthMark[] = []
    if (data?.break_even != null) marks.push({ price: data.break_even, label: 'break-even', colour: '#f59e0b' })
    if (limit != null) marks.push({ price: limit, label: 'buy at or below', colour: '#22c55e' })
    return depthOption(data?.items ?? NO_LEVELS, marks)
  }, [data, limit])
  return (
    <Card>
      <CardHeader>
        <CardTitle>Order book</CardTitle>
        <CardDescription>
          {book.data
            ? `${formatInt(book.data.total_qty)} units in ${formatInt(book.data.total)} price levels; depth up to ${DEPTH_PRICE_SPAN}× the lowest price`
            : 'Newest snapshot'}
          {book.data?.break_even != null && (
            <>
              . Break-even <GoldAmount copper={book.data.break_even} />: the lowest price that gets back what the cheapest unit costs, after
              the {(book.data.cut_bps ?? 0) / 100}% cut (deposit not included)
            </>
          )}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {book.isPending ? (
          <Skeleton className="h-48 w-full" />
        ) : levels.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing listed in the newest snapshot.</p>
        ) : (
          <>
            {levels.length > 1 && <Chart option={option} height={200} />}
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="text-right">Unit price</TableHead>
                    <TableHead className="text-right">Qty</TableHead>
                    <TableHead className="text-right">Auctions</TableHead>
                    <TableHead className="text-right">Cum. qty</TableHead>
                    <TableHead className="text-right">Cum. cost</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {levels.slice(0, BOOK_ROWS).map((l) => (
                    <TableRow key={l.unit_price}>
                      <TableCell className="text-right">
                        <GoldAmount copper={l.unit_price} />
                      </TableCell>
                      <TableCell className="text-right tabular">{formatInt(l.qty)}</TableCell>
                      <TableCell className="text-right tabular">{formatInt(l.n_auctions)}</TableCell>
                      <TableCell className="text-right tabular">{formatInt(l.cum_qty)}</TableCell>
                      <TableCell className="text-right">
                        <GoldAmount copper={l.cum_cost} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            {book.data && book.data.total > BOOK_ROWS && (
              <p className="text-xs text-muted-foreground">First {BOOK_ROWS} of {formatInt(book.data.total)} levels.</p>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------- opportunities (P08)

function ItemOpportunities({ data, pending }: { data: OpportunitiesResponse | undefined; pending: boolean }) {
  const rows = data?.rows ?? []
  return (
    <Card data-testid="item-opportunities">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Opportunities</CardTitle>
          {rows.length > 0 && (
            <div className="flex flex-wrap gap-2">
              <SnapshotAges snapshots={data?.snapshots} houses={[...new Set(rows.flatMap((o) => [o.buy_house, o.sell_house]))]} />
            </div>
          )}
        </div>
        <CardDescription>
          Current plans for this item, best first.{' '}
          <Link to="/help/how-recommendations-work" className="underline">
            How they are made
          </Link>
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {pending ? (
          <Skeleton className="h-16" />
        ) : rows.length === 0 ? (
          <>
            <p className="text-sm text-muted-foreground">No opportunity for this item right now.</p>
            <ReadinessNote className="text-xs" />
          </>
        ) : (
          rows.map((o) => (
            <div key={o.opp_id} className="rounded-md border">
              <div className="flex flex-wrap items-center gap-2 px-3 pt-3">
                <StrategyBadge o={o} />
                <span className="text-xs text-muted-foreground">score {o.score.toFixed(3)}</span>
              </div>
              <OpportunityPlan o={o} showItemLink={false} />
            </div>
          ))
        )}
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------- houses

function Houses({ sku, current }: { sku: number; current: number }) {
  const houses = useSkuHouses(sku)
  return (
    <Card>
      <CardHeader>
        <CardTitle>On all three houses</CardTitle>
        <CardDescription>Net: what one unit brings after that house's cut (5% faction, 15% Blackwater; spec 05).</CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        {houses.isPending ? (
          <Skeleton className="h-28 w-full" />
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>House</TableHead>
                <TableHead className="text-right">Lowest</TableHead>
                <TableHead className="text-right">Market</TableHead>
                <TableHead className="text-right">Net lowest</TableHead>
                <TableHead className="text-right">Net market</TableHead>
                <TableHead className="text-right">Qty</TableHead>
                <TableHead className="text-right">Sold / day</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {houses.data?.items.map((h) => (
                <TableRow key={h.house_id} className={h.house_id === current ? 'bg-accent/50' : undefined}>
                  <TableCell>
                    {h.name}
                    <span className="ml-1 text-xs text-muted-foreground">{h.cut_bps / 100}%</span>
                  </TableCell>
                  {h.mkt_price == null && h.min_price == null ? (
                    <TableCell colSpan={6} className="text-right text-muted-foreground">
                      not listed
                    </TableCell>
                  ) : (
                    <>
                      <TableCell className="text-right">
                        <GoldAmount copper={h.min_price} />
                      </TableCell>
                      <TableCell className="text-right">
                        <GoldAmount copper={h.mkt_price} />
                      </TableCell>
                      <TableCell className="text-right">
                        <GoldAmount copper={h.net_min_price} />
                      </TableCell>
                      <TableCell className="text-right">
                        <GoldAmount copper={h.net_mkt_price} />
                      </TableCell>
                      <TableCell className="text-right tabular">{formatInt(h.qty)}</TableCell>
                      <TableCell className="text-right tabular">
                        {h.sold_per_day == null ? (
                          <NotEnoughHistory />
                        ) : (
                          <>
                            {formatRate(h.sold_per_day)}
                            <Estimated />
                          </>
                        )}
                      </TableCell>
                    </>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------- statistics

function RawStats({ d }: { d: SkuDetail }) {
  const rows: { label: string; render: (s: SkuStats) => React.ReactNode; est?: boolean; rate?: boolean }[] = [
    { label: 'Observed hours', render: (s) => (s.covered_hours == null ? '–' : Math.round(s.covered_hours).toLocaleString('en-US')) },
    { label: 'Sold units', render: (s) => formatInt(s.sold_qty), est: true },
    { label: 'Sold value', render: (s) => <GoldAmount copper={s.sold_value} />, est: true },
    { label: 'Sold per day', render: (s) => formatRate(s.sold_per_day), est: true, rate: true },
    { label: 'Gold per day', render: (s) => <GoldAmount copper={s.gold_per_day == null ? null : Math.round(s.gold_per_day)} />, est: true, rate: true },
    { label: 'Average sale price', render: (s) => <GoldAmount copper={s.avg_sale_price} />, est: true, rate: true },
    { label: 'Sell-through', render: (s) => formatPct(s.sell_through), est: true, rate: true },
    { label: 'Expired units', render: (s) => formatInt(s.expired_qty), est: true },
    { label: 'Cancelled units', render: (s) => formatInt(s.cancelled_qty), est: true },
    { label: 'Ambiguous units', render: (s) => formatInt(s.ambiguous_qty), est: true },
    { label: 'Newly listed units', render: (s) => formatInt(s.new_qty) },
  ]
  return (
    <Card>
      <CardHeader>
        <CardTitle>Statistics</CardTitle>
        <CardDescription>
          Inferred from snapshot to snapshot on {d.house.name}. Rates need 48 observed hours in the window.
        </CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        {d.stats.length === 0 ? (
          <NotEnoughHistory />
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead />
                {d.stats.map((s) => (
                  <TableHead key={s.days} className="text-right">
                    {s.days} days
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.label}>
                  <TableCell className="text-muted-foreground">
                    {r.label}
                    {r.est && <Estimated />}
                  </TableCell>
                  {d.stats.map((s) => (
                    <TableCell key={s.days} className="text-right tabular">
                      {r.rate && !s.sufficient ? <NotEnoughHistory /> : r.render(s)}
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------- my position (P10)

/** Your position in this item per house, its sell advice and your trades in it. */
function MyPosition({ d, rows }: { d: SkuDetail; rows: PositionRow[] }) {
  const [form, setForm] = useState<TradeFormInit | null>(null)
  const it = d.sku
  const item = { sku_id: it.sku_id, name: it.name, quality: it.quality, icon: it.icon, suffix_name: it.suffix_name }
  return (
    <Card data-testid="my-position">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>My position</CardTitle>
          <CardDescription>What you hold of this item, the advice on selling it, and your trades in it.</CardDescription>
        </div>
        <Button size="sm" onClick={() => setForm({ item, sku_id: it.sku_id, house_id: d.house.house_id })}>
          Log trade
        </Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">You hold none of this item.</p>
        ) : (
          <PositionsTable rows={rows} onSold={(p) => setForm(soldInit(p))} />
        )}
        <LedgerTable sku={it.sku_id} onEdit={setForm} />
      </CardContent>
      {form && <TradeDialog init={form} onClose={() => setForm(null)} />}
    </Card>
  )
}
