// The Item page's hero: the price chart (spec 09 section 2a). The price line with a soft
// area; fair value as a line with a band down to the conservative value; the plan's buy
// limit and list price as dashed lines; the user's average cost and own trades as marks;
// sold and listed quantity in their own strip below, never over the price. The sold bar
// is units per hour over the minutes the row's flows cover, so the snapshot after the
// weekly maintenance (179 minutes) is not drawn three times as high as its neighbours.
import type { EChartsOption } from 'echarts'
import { useMemo, useState } from 'react'
import { Chart, GOLD_AXIS } from '@/components/Chart'
import { Estimated, NotEnoughHistory } from '@/components/Confidence'
import { Card } from '@/components/ui/card'
import { InfoPopover } from '@/components/ui/popover'
import { Skeleton } from '@/components/ui/skeleton'
import { Segmented } from '@/components/ui/tabs'
import { REALM_TZ } from '@/lib/analytics'
import type { HistoryPoint } from '@/lib/api'
import { formatGold, formatInt, formatPct, formatRate, formatTime, goldAxis } from '@/lib/format'
import { useNow } from '@/lib/hooks'
import { useSkuHistory } from '@/lib/queries'
import { areaFade, tok, type Token } from '@/lib/theme'

const RANGES = [
  { value: '24h', label: '24 h', hours: 24 },
  { value: '7d', label: '7 d', hours: 24 * 7 },
  { value: '30d', label: '30 d', hours: 24 * 30 },
  { value: 'all', label: 'All', hours: null },
] as const
type RangeKey = (typeof RANGES)[number]['value']

const NO_POINTS: HistoryPoint[] = []
const PHONE = typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 760px)').matches

/** The last price on its pill beside the plot: two units at most, `43g 72s`, or it is too wide. */
function lastPrice(copper: number): string {
  const unit = copper >= 10_000_000 ? 10_000 : copper >= 10_000 ? 100 : 1
  return goldAxis(Math.round(copper / unit) * unit)
}

export interface OwnTrade {
  ts: string
  side: 'buy' | 'sell'
  price: number
  qty: number
}

/** What is drawn on the price besides the price itself; every field is optional. */
export interface PriceMarks {
  fv?: number | null
  fvCons?: number | null
  /** The average cost of the units held on this house (P10). */
  avgCost?: number | null
  /** The buy limit and list price of the item's plan on this house (P08). */
  buyLimit?: number | null
  listPrice?: number | null
  trades?: OwnTrade[]
}

/** Units sold per hour over the minutes the row's flows cover (`gap_minutes`: the
 * snapshot before to this one, 60 as a rule, the sum of the rows in a bucket). Null
 * without flows or minutes (a first row, a long gap): no bar, never a division. */
export function soldPerHour(p: Pick<HistoryPoint, 'sold_qty' | 'gap_minutes'>): number | null {
  if (p.sold_qty == null || p.gap_minutes == null || p.gap_minutes <= 0) return null
  return (p.sold_qty * 60) / p.gap_minutes
}

const realmDate = new Intl.DateTimeFormat('en-GB', { timeZone: REALM_TZ, year: 'numeric', month: '2-digit', day: '2-digit' })

/** The realm day of a daily row, as a date with no hour. The row's time is the realm's
 * midnight, which in the browser's zone is the evening before for a viewer west of the
 * realm (23:00 in London): shown as a time, the value sat under the wrong day. */
export function realmDay(ts: string): string {
  const d = new Date(ts)
  return Number.isNaN(d.getTime()) ? '–' : realmDate.format(d)
}

function pill(text: string, token: Token, position: 'insideStartTop' | 'insideEndTop' | 'insideStartBottom') {
  return {
    show: true,
    position,
    formatter: text,
    color: tok(token),
    fontSize: 11,
    backgroundColor: tok('surface'),
    borderColor: tok(token, 0.6),
    borderWidth: 1,
    borderRadius: 9,
    padding: [3, 7] as [number, number],
  }
}

export function historyOption(points: HistoryPoint[], res: 'hour' | 'day', marks: PriceMarks = {}): EChartsOption {
  const { fv = null, fvCons = null, avgCost = null, buyLimit = null, listPrice = null, trades = [] } = marks
  const t = points.map((p) => p.ts)
  const gold = (v: unknown) => (typeof v === 'number' ? formatGold(Math.round(v)) : '–')
  const lines = []
  if (fv != null) lines.push({ yAxis: fv, lineStyle: { color: tok('pos'), type: 'solid' as const, width: 1.5 }, label: pill(`Fair value ${formatGold(fv)}`, 'pos', 'insideEndTop') })
  if (avgCost != null)
    lines.push({ yAxis: avgCost, lineStyle: { color: tok('muted'), type: 'dotted' as const, width: 1.5 }, label: pill(`Your avg cost ${formatGold(avgCost)}`, 'muted', 'insideStartBottom') })
  if (buyLimit != null)
    lines.push({ yAxis: buyLimit, lineStyle: { color: tok('buy'), type: 'dashed' as const, width: 1.5 }, label: pill(`Buy ≤ ${formatGold(buyLimit)}`, 'buy', 'insideStartTop') })
  if (listPrice != null)
    lines.push({ yAxis: listPrice, lineStyle: { color: tok('sell'), type: 'dashed' as const, width: 1.5 }, label: pill(`List ${formatGold(listPrice)}`, 'sell', 'insideStartTop') })

  // The price axis holds every mark, so a limit far from the price is still on the chart.
  const seen = [...points.flatMap((p) => [p.mkt_price, p.min_price]), fv, fvCons, avgCost, buyLimit, listPrice, ...trades.map((x) => x.price)].filter(
    (v): v is number => v != null,
  )
  const lo = seen.length ? Math.min(...seen) : 0
  const hi = seen.length ? Math.max(...seen) : 1
  const pad = Math.max((hi - lo) * 0.08, hi * 0.01, 1)
  const last = [...points].reverse().find((p) => p.mkt_price != null)

  return {
    legend: { top: 0, type: 'scroll', data: ['Market price', 'Lowest', ...(trades.length ? ['Your trades'] : []), 'Sold', 'Listed'] },
    // the price plot, and under it the strip of sold and listed on the same time axis
    grid: [
      { left: 4, right: 84, top: 40, bottom: 112 },
      { left: 4, right: 84, height: 58, bottom: 30 },
    ],
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    tooltip: {
      trigger: 'axis',
      formatter: (raw: unknown) => {
        const items = raw as { seriesName: string; value: [string, number | null, ...(number | null)[]]; marker: string }[]
        if (!items.length) return ''
        const by = new Map(items.map((i) => [i.seriesName, i.value[1]]))
        const sold = items.find((i) => i.seriesName === 'Sold')?.value
        const row = (label: string, value: string) =>
          `<div style="display:flex;justify-content:space-between;gap:20px"><span style="color:var(--muted)">${label}</span><b style="font-weight:500">${value}</b></div>`
        const mkt = by.get('Market price')
        const when = res === 'day' ? realmDay(items[0].value[0]) : formatTime(items[0].value[0])
        const out = [`<div style="color:var(--muted);margin-bottom:4px">${when}</div>`]
        if (by.has('Market price')) out.push(row('Market price', gold(mkt)))
        if (fv != null && typeof mkt === 'number') out.push(row('vs fair value', `${mkt >= fv ? '+' : ''}${formatPct((mkt - fv) / fv)}`))
        if (by.has('Lowest')) out.push(row('Lowest', gold(by.get('Lowest'))))
        if (sold && res === 'day') out.push(row('Sold that day (est.)', formatInt(sold[1])))
        else if (sold && sold[1] != null) {
          // the count and the minutes it was counted over, then the rate the bar shows
          out.push(row('Sold (est.)', `${formatInt(sold[2])} in ${formatInt(sold[3])} min`))
          out.push(row('Sold per hour', formatRate(sold[1])))
        } else if (sold) out.push(row('Sold (est.)', '–'))
        if (by.has('Listed')) out.push(row('Listed', formatInt(by.get('Listed'))))
        return out.join('')
      },
    },
    xAxis: [
      { type: 'time', gridIndex: 0, axisLabel: { show: false }, axisPointer: { label: { show: false } } },
      { type: 'time', gridIndex: 1, axisLabel: { hideOverlap: true }, splitLine: { show: false } },
    ],
    yAxis: [
      {
        ...GOLD_AXIS,
        gridIndex: 0,
        position: 'right',
        min: Math.max(0, Math.floor(lo - pad)),
        max: Math.ceil(hi + pad),
        axisLabel: { ...GOLD_AXIS.axisLabel, showMinLabel: false, showMaxLabel: false },
      },
      { type: 'value', gridIndex: 1, show: false },
      { type: 'value', gridIndex: 1, show: false, scale: true },
    ],
    series: [
      {
        name: 'Market price',
        type: 'line',
        showSymbol: false,
        z: 4,
        lineStyle: { color: tok('chart-line') },
        itemStyle: { color: tok('chart-line') },
        areaStyle: { color: areaFade('chart-area'), origin: 'start' },
        data: t.map((x, i) => [x, points[i].mkt_price]),
        connectNulls: false,
        // the last price: a dot, and a pill on the axis
        ...(last
          ? {
              markPoint: {
                symbol: 'circle',
                symbolSize: 7,
                silent: true,
                itemStyle: { color: tok('chart-line'), borderColor: tok('surface'), borderWidth: 2 },
                label: {
                  show: true,
                  position: 'right',
                  distance: 10,
                  formatter: lastPrice(last.mkt_price as number),
                  color: tok('bg'),
                  backgroundColor: tok('accent-ink'),
                  borderRadius: 9,
                  padding: [3, 7],
                  fontSize: 11,
                  fontWeight: 600,
                },
                data: [{ name: 'last price', coord: [last.ts, last.mkt_price as number] }],
              },
            }
          : {}),
        ...(lines.length ? { markLine: { symbol: 'none', silent: true, data: lines } } : {}),
        ...(fv != null && fvCons != null
          ? {
              markArea: {
                silent: true,
                itemStyle: { color: tok('pos', 0.1) },
                data: [[{ yAxis: fvCons }, { yAxis: fv }]] as [{ yAxis: number }, { yAxis: number }][],
              },
            }
          : {}),
      },
      {
        name: 'Lowest',
        type: 'line',
        showSymbol: false,
        z: 3,
        lineStyle: { type: 'dashed', width: 1, color: tok('muted', 0.7) },
        itemStyle: { color: tok('muted') },
        data: t.map((x, i) => [x, points[i].min_price]),
      },
      ...(trades.length
        ? [
            {
              name: 'Your trades',
              type: 'scatter' as const,
              z: 5,
              symbol: 'triangle',
              symbolSize: 11,
              itemStyle: { color: tok('buy') },
              tooltip: { show: false },
              // a buy points up (blue), a sale down (orange)
              data: trades.map((x) => ({
                value: [x.ts, x.price, x.qty],
                symbolRotate: x.side === 'sell' ? 180 : 0,
                itemStyle: { color: tok(x.side === 'sell' ? 'sell' : 'buy') },
              })),
            },
          ]
        : []),
      {
        name: 'Sold',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 1,
        barMaxWidth: res === 'day' ? 18 : 8,
        itemStyle: { color: tok('chart-sold'), borderRadius: [2, 2, 0, 0] },
        // hourly rows: units per hour, with the count and the minutes for the tooltip
        data: t.map((x, i) => (res === 'day' ? [x, points[i].sold_qty] : [x, soldPerHour(points[i]), points[i].sold_qty, points[i].gap_minutes ?? null])),
      },
      {
        name: 'Listed',
        type: 'line',
        xAxisIndex: 1,
        yAxisIndex: 2,
        showSymbol: false,
        lineStyle: { width: 1.2, color: tok('chart-listed') },
        itemStyle: { color: tok('chart-listed') },
        data: t.map((x, i) => [x, points[i].qty]),
      },
    ],
  }
}

export function PriceChart({ sku, house, marks }: { sku: number; house: number; marks: PriceMarks }) {
  const [range, setRange] = useState<RangeKey>('7d')
  const hours = RANGES.find((r) => r.value === range)?.hours ?? null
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
  const option = useMemo(() => {
    const first = data?.points[0]?.ts
    const inRange = (marks.trades ?? []).filter((x) => first != null && x.ts >= first)
    return historyOption(data?.points ?? NO_POINTS, data?.res ?? 'hour', { ...marks, trades: inRange })
  }, [data, marks])
  const daily = data?.res === 'day'
  const bucket = daily ? 'Daily values.' : data && data.bucket_hours > 1 ? `${data.bucket_hours}-hour buckets.` : null
  return (
    <Card id="chart" data-testid="price-chart" className="scroll-mt-28 max-md:-mx-4 max-md:rounded-none">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-4 md:px-6 md:pt-5">
        <h2 className="flex items-center gap-2 text-h2">
          Price
          <InfoPopover label="About the price chart" to="/help/market#item-page">
            <p>
              The <b>market price</b> and the lowest listing. <b>Fair value</b> is the green line, with a band down to the conservative value. A plan's{' '}
              <b>buy limit</b> and <b>list price</b> are dashed; triangles are your own buys (up) and sales (down).
            </p>
            <p>
              Below: units sold {daily ? 'per day' : 'per hour'}
              <Estimated /> as bars and the listed quantity as a line.{' '}
              {daily ? null : 'A bar spreads its sales over the time since the snapshot before it, so the hours of the weekly maintenance do not stand out. '}
              Drag or use the wheel to zoom. {bucket}
            </p>
          </InfoPopover>
        </h2>
        <Segmented label="Range" value={range} onChange={setRange} options={RANGES} />
      </div>
      <div className="px-2 pt-2 pb-3 md:px-5 md:pb-4">
        {history.isPending ? (
          <Skeleton className="h-80 w-full" />
        ) : pts.filter((p) => p.mkt_price != null).length < 2 ? (
          <div className="grid h-40 place-items-center">
            <NotEnoughHistory need="two priced snapshots in this range" />
          </div>
        ) : (
          <Chart option={option} height={PHONE ? 340 : 440} zoom />
        )}
      </div>
    </Card>
  )
}
