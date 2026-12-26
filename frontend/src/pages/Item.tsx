import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { Bell, Eye, EyeOff } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { AlertRuleDialog, type AlertRuleInit } from '@/components/AlertRuleDialog'
import { ChangePct } from '@/components/Change'
import { Chart, GOLD_AXIS } from '@/components/Chart'
import { ConfidenceMeter, Estimated, NotEnoughHistory } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { iconUrl, ItemTooltipHover, PLACEHOLDER_ICON, qualityTone } from '@/components/ItemLink'
import { ItemRecipes } from '@/components/ItemRecipes'
import { SectionBar } from '@/components/Layout'
import { Tick } from '@/components/Motion'
import { OpportunityPlan, SnapshotAges, StrategyBadge } from '@/components/OpportunityPlan'
import { ReadinessNote } from '@/components/Readiness'
import { SnapshotAge } from '@/components/SnapshotAge'
import { TradeDialog, type TradeFormInit } from '@/components/TradeForm'
import { Chip } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { InfoPopover } from '@/components/ui/popover'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { helpFor } from '@/help'
import { api, HOUSE_NAMES, type BookLevel, type Opportunity, type OpportunitiesResponse, type PositionRow, type SkuDetail, type SkuStats } from '@/lib/api'
import { formatDays, formatGold, formatInt, formatPct, formatRate, formatTime } from '@/lib/format'
import { adviceLabel } from '@/lib/ledger'
import { durationLabel } from '@/lib/opportunities'
import { useOpportunities, usePositions, useReadiness, useSettings, useSku, useSkuBook, useSkuHouses, useTrades } from '@/lib/queries'
import { areaFade, tok } from '@/lib/theme'
import { cn } from '@/lib/utils'
import { LedgerTable, soldInit } from '@/pages/Inventory'
import { AnalyticsChips, ForecastCard, SeasonalityCard } from '@/pages/ItemAnalytics'
import { PriceChart, type OwnTrade, type PriceMarks } from '@/pages/ItemChart'

/** Book levels in the depth chart: up to this multiple of the lowest price. */
const DEPTH_PRICE_SPAN = 3
const BOOK_ROWS = 25
const NO_LEVELS: BookLevel[] = []

const SECTIONS = [
  { id: 'chart', label: 'Chart' },
  { id: 'plan', label: 'Plan' },
  { id: 'pattern', label: 'Pattern' },
  { id: 'forecast', label: 'Forecast' },
  { id: 'book', label: 'Order book' },
  { id: 'houses', label: 'Houses' },
  { id: 'stats', label: 'Statistics' },
  { id: 'position', label: 'My position' },
  { id: 'crafting', label: 'Crafting' },
]

/** The buy limit the price chart and the order book mark: that of the first plan that
 * buys this item on this house. Not a craft plan's: it is stored under its product and
 * its limit is the dearest reagent's, a price nobody should buy the product at. */
export function buyLimitOn(rows: Opportunity[] | undefined, house: number | null): number | null {
  return rows?.find((o) => o.strategy !== 'craft' && o.buy_house === house)?.max_buy_price ?? null
}

export function ItemPage() {
  const { skuId } = useParams()
  const { hash } = useLocation()
  const sku = Number(skuId)
  const [params, setParams] = useSearchParams()
  const settings = useSettings()
  const house = Number(params.get('house')) || settings.data?.settings.home_house || null
  const valid = Number.isInteger(sku) && sku > 0
  const detail = useSku(sku, house)
  const opps = useOpportunities(`sku=${sku}`, valid)
  const positions = usePositions()
  const shown = detail.data?.house.house_id ?? null
  const trades = useTrades(`sku=${valid ? sku : 0}&house=${shown ?? 0}&limit=200`)
  const rows = opps.data?.rows
  const plan = rows?.find((o) => o.buy_house === shown || o.sell_house === shown)
  const avgCost = positions.data?.items.find((p) => p.sku_id === sku && p.house_id === shown)?.avg_cost ?? null
  const a = detail.data?.analytics
  const own = trades.data?.items
  const marks = useMemo<PriceMarks>(
    () => ({
      fv: a?.fv ?? null,
      fvCons: a?.fv_cons ?? null,
      avgCost,
      buyLimit: buyLimitOn(rows, shown),
      listPrice: plan && plan.strategy !== 'vendor' && plan.sell_house === shown ? plan.sell_price : null,
      trades: (own ?? [])
        .filter((x) => (x.side === 'buy' || x.side === 'sell') && x.house_id === shown)
        .map((x): OwnTrade => ({ ts: x.ts, side: x.side as 'buy' | 'sell', price: x.unit_price, qty: x.qty })),
    }),
    [a, avgCost, plan, rows, shown, own],
  )

  // A link can name a place on the page (`#position`), which is there once the item is loaded.
  const ready = detail.data != null && !positions.isPending
  useEffect(() => {
    if (ready && hash) document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [ready, hash, sku])

  if (!valid) return <p className="text-sm text-neg">Not an item id: {skuId}</p>
  if (detail.isError) return <p className="text-sm text-neg">{detail.error.message}</p>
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
    <div className="flex min-w-0 flex-col gap-5 [&>*]:min-w-0">
      <Header d={d} house={d.house.house_id} onHouse={setHouse} houseOptions={settings.data?.options.home_house ?? [111, 114, 117]} />
      {d.variants.length > 1 && <Variants d={d} />}
      <div>
        <PriceChart sku={sku} house={d.house.house_id} marks={marks} />
        <SectionBar sections={SECTIONS} />
        <ItemOpportunities data={opps.data} pending={opps.isPending} />
      </div>
      <div className="grid gap-5 xl:grid-cols-2 [&>*]:min-w-0">
        <SeasonalityCard sku={sku} house={d.house.house_id} />
        <ForecastCard sku={sku} house={d.house.house_id} lastPrice={d.latest?.mkt_price ?? null} />
      </div>
      <div className="grid items-start gap-5 xl:grid-cols-2 [&>*]:min-w-0">
        <OrderBook sku={sku} house={d.house.house_id} limit={buyLimitOn(rows, d.house.house_id)} />
        <div className="flex flex-col gap-5 [&>*]:min-w-0">
          <Houses sku={sku} current={d.house.house_id} />
          <RawStats d={d} />
        </div>
      </div>
      <MyPosition d={d} rows={positions.data?.items.filter((p) => p.sku_id === sku) ?? []} />
      <div id="crafting" className="scroll-mt-28">
        <ItemRecipes itemId={d.sku.item_id} house={d.house.house_id} />
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- header

function Fact({ label, children }: { label: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="flex items-center gap-1.5 text-label font-medium whitespace-nowrap text-muted">{label}</dt>
      <dd className="mt-0.5 text-[15px] font-semibold tracking-[-0.01em] whitespace-nowrap tabular">{children}</dd>
    </div>
  )
}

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
  const a = d.analytics
  const rules = useReadiness().data?.rules
  const src = iconUrl(it.icon, it.icon_status)
  const name = `${it.name ?? `item ${it.item_id}`}${it.suffix_name ? ` ${it.suffix_name}` : ''}`
  const enough = l?.sold_per_day != null
  const lacks = new Set(a?.insufficient ?? [])
  const tone = qualityTone(it.quality)
  const about = [
    it.class_name ? `${it.class_name}${it.subclass_name ? ` · ${it.subclass_name}` : ''}` : null,
    d.kind === 'commodities' || it.is_commodity ? 'commodity' : 'gear / other',
    it.item_level ? `item level ${it.item_level}` : null,
    it.required_level ? `requires level ${it.required_level}` : null,
    `id ${it.item_id}`,
    it.bonus_key ? `bonus ${it.bonus_key}` : null,
  ].filter(Boolean)
  const help = helpFor('/item')
  return (
    <section className="hero-glow">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <ItemTooltipHover skuId={it.sku_id}>
          <img
            src={src}
            alt=""
            width={52}
            height={52}
            className={cn(tone, 'size-[52px] shrink-0 rounded-lg bg-surface-3 ring-[1.5px] ring-current/55')}
            onError={(e) => {
              if (!e.currentTarget.src.endsWith(PLACEHOLDER_ICON)) e.currentTarget.src = PLACEHOLDER_ICON
            }}
          />
        </ItemTooltipHover>
        <div className="min-w-0 flex-1 basis-64">
          <h1 className="flex items-center gap-2.5 text-[25px] leading-[1.15] font-semibold tracking-[-0.03em] md:text-h1">
            <ItemTooltipHover skuId={it.sku_id}>
              <span data-testid="item-title" className={cn('min-w-0 break-words', tone)}>
                {name}
              </span>
            </ItemTooltipHover>
            {help && (
              <Link
                to={help}
                className="grid size-5 shrink-0 place-items-center rounded-full bg-surface-3 text-[11px] font-semibold tracking-normal text-muted hover:bg-accent-soft hover:text-text"
                aria-label="Help: the Item page"
                title="Help for this page"
                data-testid="page-help"
              >
                ?
              </Link>
            )}
          </h1>
          <p className="mt-0.5 text-table text-muted">{about.join(' · ')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select aria-label="House" value={house} onChange={(e) => onHouse(e.target.value)} className="w-auto">
            {houseOptions.map((h) => (
              <option key={h} value={h}>
                {HOUSE_NAMES[h] ?? h}
              </option>
            ))}
          </Select>
          <WatchButton sku={it.sku_id} house={house} watched={d.watched} />
          <AlertMeButton d={d} house={house} />
          <SnapshotAge ts={d.snapshot_ts} label="" />
        </div>
      </div>

      {l == null ? (
        <p className="mt-6 text-sm text-muted">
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
        <div className="mt-6 grid items-end gap-x-10 gap-y-6 xl:grid-cols-[auto_1fr]">
          <div>
            <div className="text-label font-medium text-muted">Market price</div>
            <Tick value={l.mkt_price}>
              <GoldAmount copper={l.mkt_price} className="text-[36px] leading-[1.05] font-semibold tracking-[-0.035em] md:text-display" />
            </Tick>
            <div className="mt-2.5 flex flex-wrap items-center gap-1.5" data-testid="analytics">
              {l.chg_24h != null && (
                <Chip>
                  <ChangePct value={l.chg_24h} /> 24 h
                </Chip>
              )}
              {l.chg_7d != null && (
                <Chip>
                  <ChangePct value={l.chg_7d} /> 7 d
                </Chip>
              )}
              <AnalyticsChips a={a} />
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4 xl:flex xl:flex-wrap xl:justify-end">
            <Fact label="Lowest">
              <GoldAmount copper={l.min_price} />
            </Fact>
            {a && (
              <>
                <Fact
                  label={
                    <>
                      Fair value
                      <InfoPopover label="About fair value" to="/help/glossary#fair-value" linkText="Fair value in the glossary">
                        <p>
                          What the item usually sells for{rules ? `: the median of the daily market prices over the last ${rules.fv_days} days` : ''}. The{' '}
                          <b>conservative</b> value is fair value lowered by the item's volatility: a cautious price to expect.
                        </p>
                      </InfoPopover>
                    </>
                  }
                >
                  {lacks.has('fv') ? <NotEnoughHistory short need={rules && `${rules.fv_min_days} covered days in the last ${rules.fv_days}`} /> : <GoldAmount copper={a.fv} />}
                </Fact>
                <Fact label="Conservative">
                  {a.fv_cons == null ? <NotEnoughHistory short need={rules && `${rules.vol_min_points} hourly prices`} /> : <GoldAmount copper={a.fv_cons} />}
                </Fact>
              </>
            )}
            <Fact label="Sold per day">
              {enough ? (
                <>
                  {formatRate(l.sold_per_day)}
                  <Estimated />
                </>
              ) : (
                <NotEnoughHistory short need="48 h" />
              )}
            </Fact>
            <Fact label="Listed">
              {formatInt(l.qty)} <span className="text-label font-medium text-muted">{formatInt(l.n_auctions)} auctions</span>
            </Fact>
            <Fact label="Supply">
              {enough ? (
                <>
                  {formatDays(l.days_supply, l.sold_per_day)}
                  <Estimated />
                </>
              ) : (
                <NotEnoughHistory short />
              )}
            </Fact>
            <Fact label="Vendor pays">
              {it.vendor_refuses ? 'not taken at the moment' : <GoldAmount copper={it.vendor_sell} />}
            </Fact>
            {it.vendor_buy != null && (
              <Fact label="Vendors sell it for">
                <span title="Without limit, so the tool plans no flip and no craft that sells it at this price or above.">
                  <GoldAmount copper={it.vendor_buy} />
                </span>
              </Fact>
            )}
          </dl>
        </div>
      )}
      {a == null && (
        <p className="mt-3 text-label text-muted" data-testid="analytics-none">
          No statistics yet: computed hourly for items in the newest snapshot.
        </p>
      )}
    </section>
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
    <Button variant="secondary" aria-pressed={watched} className={watched ? 'text-accent-ink' : undefined} onClick={() => toggle.mutate()} disabled={toggle.isPending}>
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
      <Button variant="secondary" onClick={open}>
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
        <Select
          aria-label="Variant"
          value={d.sku.sku_id}
          onChange={(e) => navigate(`/item/${e.target.value}${qs ? `?${qs}` : ''}`)}
          className="w-auto max-w-full"
        >
          {d.variants.map((v) => (
            <option key={v.sku_id} value={v.sku_id}>
              {label(v)}
            </option>
          ))}
        </Select>
      </CardHeader>
      <CardContent className="overflow-x-auto pt-2">
        <Table cards>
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
              <TableRow key={v.sku_id} className={v.sku_id === d.sku.sku_id ? 'bg-surface-2/50' : undefined}>
                <TableCell>
                  <Link to={`/item/${v.sku_id}${qs ? `?${qs}` : ''}`} className={cn('hover:underline', qualityTone(d.sku.quality))}>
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
    grid: { left: 4, right: inView.length ? 36 : 8, top: 28, bottom: 4 },
    tooltip: {
      trigger: 'axis',
      formatter: (raw: unknown) => {
        const p = (raw as { value: [number, number] }[])[0]
        if (!p) return ''
        return `${formatGold(p.value[0])}<br/>${formatInt(p.value[1])} units at or below`
      },
    },
    xAxis: {
      ...GOLD_AXIS,
      scale: true,
      // a mark past the dearest level shown still gets drawn
      ...(inView.length
        ? { max: Math.ceil(Math.max(top, ...inView.map((m) => m.price)) * 1.03), axisLabel: { ...GOLD_AXIS.axisLabel, showMaxLabel: false } }
        : {}),
    },
    yAxis: { type: 'value', axisLabel: { formatter: (v: number) => formatInt(v) } },
    series: [
      {
        type: 'line',
        step: 'end',
        showSymbol: false,
        lineStyle: { color: tok('chart-line') },
        itemStyle: { color: tok('chart-line') },
        areaStyle: { color: areaFade('chart-area') },
        data: shown.map((l) => [l.unit_price, l.cum_qty]),
        markLine: inView.length
          ? {
              symbol: 'none',
              silent: true,
              data: inView.map((m) => ({
                xAxis: m.price,
                lineStyle: { color: m.colour, type: 'dashed' },
                label: { formatter: m.label, color: m.colour, position: 'end', fontSize: 11 },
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
    if (data?.break_even != null) marks.push({ price: data.break_even, label: 'break-even', colour: tok('sell') })
    if (limit != null) marks.push({ price: limit, label: 'buy limit', colour: tok('buy') })
    return depthOption(data?.items ?? NO_LEVELS, marks)
  }, [data, limit])
  return (
    <Card id="book" className="scroll-mt-28">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <CardTitle className="flex items-center gap-2">
          Order book
          <InfoPopover label="About the order book" to="/help/glossary#break-even" linkText="Break-even in the glossary">
            <p>
              How many units are listed at each price in the newest snapshot; the chart shows the depth up to {DEPTH_PRICE_SPAN}× the lowest price.
            </p>
            {book.data?.break_even != null && (
              <p data-testid="break-even-help">
                Break-even <GoldAmount copper={book.data.break_even} />: the lowest price that gets back what the cheapest unit costs, after the{' '}
                {(book.data.cut_bps ?? 0) / 100}% cut (deposit not included).
              </p>
            )}
          </InfoPopover>
        </CardTitle>
        {book.data && (
          <span className="text-label text-muted">
            {formatInt(book.data.total_qty)} units in {formatInt(book.data.total)} price levels
            {book.data.break_even != null && (
              <>
                {' '}
                · break-even <GoldAmount copper={book.data.break_even} />
              </>
            )}
          </span>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {book.isPending ? (
          <Skeleton className="h-48 w-full" />
        ) : levels.length === 0 ? (
          <p className="text-sm text-muted">Nothing listed in the newest snapshot.</p>
        ) : (
          <>
            {levels.length > 1 && <Chart option={option} height={220} />}
            <div className="overflow-x-auto">
              <Table className="max-md:[&_td:nth-child(3)]:hidden max-md:[&_td:nth-child(4)]:hidden max-md:[&_th:nth-child(3)]:hidden max-md:[&_th:nth-child(4)]:hidden">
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
              <p className="text-label text-muted">First {BOOK_ROWS} of {formatInt(book.data.total)} levels.</p>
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
    <div id="plan" data-testid="item-opportunities" className="flex scroll-mt-28 flex-col gap-5">
      {pending ? (
        <Skeleton className="h-24" />
      ) : rows.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col gap-1.5">
            <h2 className="text-h2">Plan</h2>
            <p className="text-sm text-muted">No opportunity for this item right now.</p>
            <ReadinessNote className="text-label" />
          </CardContent>
        </Card>
      ) : (
        rows.map((o) => (
          <Card key={o.opp_id} className="bg-(image:--plan-glow)">
            <div className="flex flex-wrap items-center gap-2.5 px-4 pt-4 md:px-6 md:pt-5">
              <h2 className="text-h2">Plan</h2>
              <StrategyBadge o={o} />
              <InfoPopover label="About plans" to="/help/how-recommendations-work" linkText="How recommendations work">
                <p>
                  A plan is a <b>limit order</b>: buy only what is listed at or below the price, then list at the price named. Snapshots are up to an hour
                  old when you act.
                </p>
              </InfoPopover>
              <span className="ml-auto flex flex-wrap items-center gap-2 text-label text-muted">
                <SnapshotAges snapshots={data?.snapshots} houses={[...new Set([o.buy_house, o.sell_house])]} />
                Confidence <ConfidenceMeter value={o.confidence} />
              </span>
            </div>
            <div className="px-1 pb-1 md:px-2 md:pb-2">
              <OpportunityPlan o={o} showItemLink={false} hero />
            </div>
          </Card>
        ))
      )}
    </div>
  )
}

// ---------------------------------------------------------------- houses

function Houses({ sku, current }: { sku: number; current: number }) {
  const houses = useSkuHouses(sku)
  return (
    <Card id="houses" data-testid="houses" className="scroll-mt-28">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          On all three houses
          <InfoPopover label="About the three houses" to="/help/glossary#cut" linkText="The cut in the glossary">
            <p>
              The same item on each auction house. <b>Net</b> is what one unit brings after that house's cut (the share beside its name).
            </p>
          </InfoPopover>
        </CardTitle>
      </CardHeader>
      <CardContent className="overflow-x-auto pt-2">
        {houses.isPending ? (
          <Skeleton className="h-28 w-full" />
        ) : (
          <Table cards>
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
                <TableRow key={h.house_id} className={h.house_id === current ? 'bg-surface-2/50' : undefined}>
                  <TableCell>
                    {h.name}
                    <span className="ml-1.5 text-label text-muted">{h.cut_bps / 100}%</span>
                  </TableCell>
                  {h.mkt_price == null && h.min_price == null ? (
                    <TableCell colSpan={6} className="text-right text-muted">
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
    <Card id="stats" className="scroll-mt-28">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          Statistics
          <InfoPopover label="About the statistics" to="/help/glossary#estimated" linkText="Estimated sales in the glossary">
            <p>
              Inferred from snapshot to snapshot on {d.house.name}. Rates need 48 observed hours in the window; until then they read "not enough
              history".
            </p>
          </InfoPopover>
        </CardTitle>
      </CardHeader>
      <CardContent className="overflow-x-auto pt-2">
        {d.latest && (
          <dl className="mb-3 flex flex-wrap gap-x-10 gap-y-3">
            <Fact label="Median price">
              <GoldAmount copper={d.latest.median_price} />
            </Fact>
            {d.analytics && (
              <>
                <Fact label="Hourly volatility">{d.analytics.vol == null ? <NotEnoughHistory short /> : formatPct(d.analytics.vol)}</Fact>
                <Fact label="Covered days (30 d)">{d.analytics.days_seen ?? '–'}</Fact>
              </>
            )}
          </dl>
        )}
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
                  <TableCell className="text-muted">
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
    <Card id="position" data-testid="my-position" className="scroll-mt-28">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          My position
          <InfoPopover label="About my position" to="/help/inventory#advice" linkText="Sell advice in the help">
            <p>What you hold of this item (from your logged trades), the advice on selling it, and your trades in it.</p>
          </InfoPopover>
        </CardTitle>
        <Button size="sm" variant="secondary" onClick={() => setForm({ item, sku_id: it.sku_id, house_id: d.house.house_id })}>
          Log trade
        </Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        {rows.length === 0 ? (
          <p className="text-sm text-muted">You hold none of this item.</p>
        ) : (
          rows.map((p) => (
            <div key={p.house_id} className="flex flex-wrap items-end gap-x-10 gap-y-4" data-testid="position-row">
              <dl className="flex flex-wrap gap-x-10 gap-y-4">
                <Fact label={`Held on ${HOUSE_NAMES[p.house_id] ?? p.house_id}`}>{formatInt(p.qty)}</Fact>
                <Fact label="Average cost">
                  <GoldAmount copper={p.avg_cost} />
                </Fact>
                <Fact label="Unrealized">
                  <GoldAmount copper={p.unrealized} signed />
                </Fact>
                <Fact label="Advice">
                  {p.advice?.option ? (
                    <span title={p.advice.reason}>
                      {adviceLabel(p.advice)} <GoldAmount copper={p.advice.option.price} />
                      {p.advice.option.duration != null && <> · {durationLabel(p.advice.option.duration)}</>}
                    </span>
                  ) : (
                    <span className="font-medium text-muted">{p.advice?.reason ?? '–'}</span>
                  )}
                </Fact>
                {p.advice?.profit != null && (
                  <Fact label="Expected profit">
                    <GoldAmount copper={p.advice.profit} signed />
                  </Fact>
                )}
              </dl>
              <Button size="sm" className="ml-auto" onClick={() => setForm(soldInit(p))}>
                Sold
              </Button>
            </div>
          ))
        )}
        <LedgerTable sku={it.sku_id} onEdit={setForm} />
      </CardContent>
      {form && <TradeDialog init={form} onClose={() => setForm(null)} />}
    </Card>
  )
}
