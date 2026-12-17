// P07 parts of the Item page: statistics in the header, the seasonal heat map and the
// forecast fan (spec 06, spec 09 section 2).
import type { EChartsOption } from 'echarts'
import { useMemo } from 'react'
import { Chart } from '@/components/Chart'
import { GlossaryLink, NotEnoughHistory } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import {
  DAYS,
  fanPoints,
  heatCells,
  howLabel,
  realmShiftHours,
  REGIME_HELP,
  TIER_HELP,
  zWord,
  type FanPoint,
  type HeatCell,
} from '@/lib/analytics'
import type { HistoryPoint, SeasonalityResponse, SkuAnalytics } from '@/lib/api'
import { formatGold, formatPct, formatTime } from '@/lib/format'
import { useReadiness, useSkuForecast, useSkuHistory, useSkuSeasonality } from '@/lib/queries'
import { useNow } from '@/lib/hooks'

// Diverging scale for the heat map: blue = cheaper than usual (buy), orange = dearer
// (sell), grey midpoint. Window outlines use the brighter step of the same hue.
const DIV_LOW = '#4f9dde'
const DIV_MID = '#2a2f3a'
const DIV_HIGH = '#d08a4f'
const BUY_LINE = '#9cc9f0'
const SELL_LINE = '#f0c08f'
const FAN = '#4f9dde'

const viewerTz = () => Intl.DateTimeFormat().resolvedOptions().timeZone

// ---------------------------------------------------------------- header statistics

/** Fair value, conservative value and the z, tier and regime chips (spec 06 sections
 * 1 to 3). A value whose sufficiency rule failed reads "not enough history". */
export function AnalyticsStats({ a }: { a: SkuAnalytics | null }) {
  // The sufficiency rules named below come from the analytics constants (P12).
  const rules = useReadiness().data?.rules
  if (a == null)
    return (
      <p className="text-xs text-muted-foreground" data-testid="analytics-none">
        No statistics yet: computed hourly for items in the newest snapshot.
      </p>
    )
  const lacks = new Set(a.insufficient)
  return (
    <div className="flex flex-col gap-3" data-testid="analytics">
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <GlossaryLink term="tier" title={TIER_HELP[a.tier]}>
          <Badge variant={a.tier === 'A' || a.tier === 'B' ? 'ok' : 'outline'} data-testid="chip-tier">
            tier {a.tier}
          </Badge>
        </GlossaryLink>
        {a.z != null ? (
          <Badge
            variant={a.z <= -1.5 ? 'ok' : a.z >= 1.5 ? 'warn' : 'outline'}
            title="z: distance of the market price from fair value in units of hourly volatility; negative is cheap"
            data-testid="chip-z"
          >
            z {a.z >= 0 ? '+' : ''}
            {a.z.toFixed(2)} · {zWord(a.z)}
          </Badge>
        ) : (
          <Badge variant="outline" data-testid="chip-z">
            z: not enough history
          </Badge>
        )}
        {a.regime ? (
          <Badge variant={a.regime === 'falling' ? 'bad' : a.regime === 'rising' ? 'ok' : 'outline'} title={REGIME_HELP[a.regime]} data-testid="chip-regime">
            {a.regime === 'falling' ? '↘' : a.regime === 'rising' ? '↗' : '→'} {a.regime}
            {a.slope_7d != null ? ` ${a.slope_7d >= 0 ? '+' : ''}${formatPct(a.slope_7d)}/day` : ''}
          </Badge>
        ) : (
          <Badge variant="outline" data-testid="chip-regime">
            trend: not enough history
          </Badge>
        )}
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <Stat
          label={rules ? `Fair value (${rules.fv_days} d)` : 'Fair value'}
          value={
            lacks.has('fv') ? (
              <NotEnoughHistory need={rules && `${rules.fv_min_days} covered days in the last ${rules.fv_days}`} />
            ) : (
              <GoldAmount copper={a.fv} />
            )
          }
        />
        <Stat
          label="Conservative value"
          value={a.fv_cons == null ? <NotEnoughHistory need={rules && `${rules.vol_min_points} hourly prices`} /> : <GoldAmount copper={a.fv_cons} />}
        />
        <Stat
          label="Hourly volatility"
          value={a.vol == null ? <NotEnoughHistory need={rules && `${rules.vol_min_points} hourly prices`} /> : formatPct(a.vol)}
        />
        <Stat label="Covered days (30 d)" value={a.days_seen ?? '–'} />
      </dl>
    </div>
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

// ---------------------------------------------------------------- heat map

export function heatOption(cells: HeatCell[], maxAbs: number): EChartsOption {
  const hours = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, '0'))
  return {
    grid: { left: 8, right: 8, top: 8, bottom: 48, containLabel: true },
    tooltip: {
      trigger: 'item',
      formatter: (raw: unknown) => {
        const p = raw as { data: { value: [number, number, number]; cell: HeatCell } }
        const c = p.data.cell
        const sign = c.pct >= 0 ? '+' : ''
        const w = c.window === 'buy' ? '<br/>buy window' : c.window === 'sell' ? '<br/>sell window' : ''
        return `${DAYS[c.day]} ${hours[c.hour]}:00<br/>${sign}${c.pct.toFixed(1)}% against the trend<br/>${c.n} priced hours${w}`
      },
    },
    xAxis: { type: 'category', data: hours, splitArea: { show: false }, axisLabel: { interval: 2 } },
    yAxis: { type: 'category', data: DAYS, inverse: true, splitArea: { show: false } },
    visualMap: {
      type: 'continuous',
      min: -maxAbs,
      max: maxAbs,
      calculable: false,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      itemHeight: 160,
      itemWidth: 10,
      text: [`+${maxAbs.toFixed(1)}%`, `-${maxAbs.toFixed(1)}%`],
      textStyle: { color: '#9aa3b2' },
      inRange: { color: [DIV_LOW, DIV_MID, DIV_HIGH] },
    },
    series: [
      {
        type: 'heatmap',
        data: cells.map((c) => ({
          value: [c.hour, c.day, c.pct],
          cell: c,
          itemStyle: {
            borderColor: c.window === 'buy' ? BUY_LINE : c.window === 'sell' ? SELL_LINE : '#171a21',
            borderWidth: c.window ? 2 : 1,
          },
        })),
        emphasis: { itemStyle: { borderColor: '#e6e8eb', borderWidth: 2 } },
      },
    ],
  }
}

export function SeasonalityCard({ sku, house }: { sku: number; house: number }) {
  const q = useSkuSeasonality(sku, house)
  const s = q.data
  return (
    <Card data-testid="seasonality">
      <CardHeader>
        <CardTitle>{s?.kind === 'weekly' ? 'Weekly pattern' : s?.kind === 'daily' ? 'Daily pattern' : 'Price cycle'}</CardTitle>
        <CardDescription>
          How far the price sits above or below its trend by hour and weekday, as a share of the price. Outlined: the cheapest 3-hour window to buy (blue) and
          the dearest window to sell after it (orange).
        </CardDescription>
      </CardHeader>
      <CardContent>
        {q.isPending ? <Skeleton className="h-64 w-full" /> : s && s.kind ? <SeasonalityBody s={s} /> : <SeasonalityEmpty s={s} />}
      </CardContent>
    </Card>
  )
}

function SeasonalityEmpty({ s }: { s: SeasonalityResponse | undefined }) {
  return (
    <div className="grid h-32 place-items-center rounded-md border border-dashed text-center" data-testid="seasonality-empty">
      <NotEnoughHistory
        need={`${s?.min_days.daily ?? 10} covered days in the last 30 for a daily pattern, ${s?.min_days.weekly ?? 21} for a weekly one`}
      />
    </div>
  )
}

function SeasonalityBody({ s }: { s: SeasonalityResponse }) {
  const tz = viewerTz()
  const shift = realmShiftHours(tz) ?? 0
  const zoneText = realmShiftHours(tz) == null ? 'realm time (Europe/Paris)' : `your time (${tz})`
  const cycle = s.cycle_hours ?? 168
  const cells = useMemo(
    () => heatCells(s.effects, s.n, cycle, s.buy_how, s.sell_how, s.window_hours, shift),
    [s, cycle, shift],
  )
  const maxAbs = Math.max(0.5, ...cells.map((c) => Math.abs(c.pct)))
  const option = useMemo(() => heatOption(cells, maxAbs), [cells, maxAbs])
  const every = cycle === 24 ? ' every day' : ''
  const ampPct = s.amp != null ? (Math.exp(s.amp) - 1) * 100 : null
  const cutPct = (Math.exp(s.tradable_min_amp) - 1) * 100
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
        <span>
          <span className="text-muted-foreground">Buy from </span>
          <span className="font-medium tabular" data-testid="buy-window">
            {s.buy_how != null ? howLabel(s.buy_how, cycle, shift) : '–'}
          </span>
          {every}
        </span>
        <span>
          <span className="text-muted-foreground">Sell from </span>
          <span className="font-medium tabular" data-testid="sell-window">
            {s.sell_how != null ? howLabel(s.sell_how, cycle, shift) : '–'}
          </span>
          {every}
        </span>
        <span>
          <span className="text-muted-foreground">Swing </span>
          <span className="font-medium tabular">{ampPct != null ? `${ampPct.toFixed(1)}%` : '–'}</span>
        </span>
        <span title="Share of past cycles in the last 30 days where selling in the sell window beat buying in the buy window by more than the auction house cut">
          <span className="text-muted-foreground">Consistency </span>
          <span className="font-medium tabular" data-testid="consistency">
            {s.consistency != null ? formatPct(s.consistency, 0) : 'not enough cycles'}
          </span>
        </span>
        <Badge variant={s.tradable ? 'ok' : 'outline'} data-testid="tradable">
          {s.tradable ? 'tradable cycle' : 'not tradable'}
        </Badge>
      </div>
      <Chart option={option} height={260} />
      <p className="text-xs text-muted-foreground">
        Hours in {zoneText}. Tradable needs a swing over {cutPct.toFixed(1)}% (the cut plus a margin) and consistency of at least{' '}
        {formatPct(s.tradable_min_consistency, 0)}.
        {cycle === 24 ? ' Fewer than 21 covered days: one daily profile, the same on every weekday.' : ''}
        {s.as_of ? ` Computed ${formatTime(s.as_of)}.` : ''}
      </p>
    </div>
  )
}

// ---------------------------------------------------------------- forecast fan

export function fanOption(hist: HistoryPoint[], lastTs: string, lastPrice: number, fan: FanPoint[]): EChartsOption {
  const anchor = { p10: lastPrice, p25: lastPrice, p50: lastPrice, p75: lastPrice, p90: lastPrice }
  const pts = [{ ts: lastTs, q: anchor }, ...fan]
  const at = (f: (q: FanPoint['q']) => number) => pts.map((p) => [p.ts, f(p.q)])
  const band = (name: string, f: (q: FanPoint['q']) => number, opacity: number) => ({
    name,
    type: 'line' as const,
    stack: 'fan',
    symbol: 'none',
    lineStyle: { opacity: 0 },
    areaStyle: { color: FAN, opacity },
    itemStyle: { color: FAN, opacity: Math.max(opacity * 2, 0.3) },
    data: at(f),
    tooltip: { show: false },
  })
  const tip = (v: number) => formatGold(Math.round(v))
  return {
    legend: { top: 0, data: ['Market price', 'Median', '25-75%', '10-90%'] },
    grid: { left: 8, right: 8, top: 36, bottom: 8 },
    tooltip: {
      trigger: 'axis',
      formatter: (raw: unknown) => {
        const items = raw as { axisValue: string | number; seriesName: string; value: [string, number] }[]
        if (!items.length) return ''
        const ts = new Date(items[0].axisValue).toISOString()
        const f = fan.find((p) => new Date(p.ts).toISOString() === ts)
        const head = formatTime(ts)
        if (f) {
          const src = f.source === 'model' ? 'forecast' : 'naive band (no skill)'
          return `${head}<br/>${src}<br/>10%: ${tip(f.q.p10)}<br/>25%: ${tip(f.q.p25)}<br/>median: ${tip(f.q.p50)}<br/>75%: ${tip(f.q.p75)}<br/>90%: ${tip(f.q.p90)}`
        }
        const m = items.find((i) => i.seriesName === 'Market price')
        return m ? `${head}<br/>Market price: ${tip(m.value[1])}` : head
      },
    },
    xAxis: { type: 'time', axisLabel: { hideOverlap: true } },
    yAxis: {
      type: 'value',
      scale: true,
      axisLabel: { formatter: (v: number) => (Math.abs(v) >= 100_000 ? `${Math.round(v / 10_000).toLocaleString('en-US')}g` : formatGold(Math.round(v), { compact: true })) },
    },
    series: [
      { ...band('base', (q) => q.p10, 0), legendHoverLink: false },
      band('10-90%', (q) => q.p25 - q.p10, 0.18),
      band('25-75%', (q) => q.p75 - q.p25, 0.38),
      band('10-90%', (q) => q.p90 - q.p75, 0.18),
      {
        name: 'Median',
        type: 'line',
        symbol: 'circle',
        symbolSize: 6,
        lineStyle: { type: 'dashed', width: 2, color: FAN },
        itemStyle: { color: FAN },
        data: at((q) => q.p50),
      },
      {
        name: 'Market price',
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 2, color: '#f2c94c' },
        itemStyle: { color: '#f2c94c' },
        data: hist.filter((p) => p.mkt_price != null).map((p) => [p.ts, p.mkt_price]),
      },
    ],
  }
}

const NO_HIST: HistoryPoint[] = []

export function ForecastCard({ sku, house, lastPrice }: { sku: number; house: number; lastPrice: number | null }) {
  const fq = useSkuForecast(sku, house)
  const now = useNow(5 * 60_000)
  const from = useMemo(() => {
    const t = new Date(now - 72 * 3600_000)
    t.setUTCMinutes(0, 0, 0)
    return t.toISOString()
  }, [now])
  const hq = useSkuHistory(sku, house, from)
  const f = fq.data
  const fan = useMemo(() => (f ? fanPoints(f) : []), [f])
  const hist = hq.data?.points ?? NO_HIST
  const option = useMemo(
    () => (f?.as_of && lastPrice != null && fan.length ? fanOption(hist, f.as_of, lastPrice, fan) : null),
    [hist, f, lastPrice, fan],
  )
  const skill = f?.any_skill ?? false
  return (
    <Card data-testid="forecast">
      <CardHeader>
        <CardTitle>Forecast</CardTitle>
        <CardDescription>Market price in 6 hours, 1, 3 and 7 days: median, 25-75% and 10-90% bands.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {fq.isPending ? (
          <Skeleton className="h-64 w-full" />
        ) : !option ? (
          <div className="grid h-32 place-items-center rounded-md border border-dashed" data-testid="forecast-empty">
            <NotEnoughHistory need="12 prices in the last 24 hours and enough past forecast errors" />
          </div>
        ) : (
          <>
            {!skill && (
              <p className="rounded-md border border-dashed px-3 py-2 text-sm text-muted-foreground" data-testid="no-skill">
                No forecast skill for this item yet: the model has not beaten "the price stays where it is". The band below is that naive forecast&apos;s range, not
                a prediction of direction; use the fair value instead.
              </p>
            )}
            <Chart option={option} height={260} />
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>In</TableHead>
                    <TableHead>At</TableHead>
                    <TableHead className="text-right">10%</TableHead>
                    <TableHead className="text-right">Median</TableHead>
                    <TableHead className="text-right">90%</TableHead>
                    <TableHead>Band</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {fan.map((p) => {
                    return (
                      <TableRow key={p.ts}>
                        <TableCell className="tabular">{p.h < 24 ? `${p.h} h` : `${p.h / 24} d`}</TableCell>
                        <TableCell className="tabular">{formatTime(p.ts)}</TableCell>
                        <TableCell className="text-right">
                          <GoldAmount copper={p.q.p10} />
                        </TableCell>
                        <TableCell className="text-right">
                          <GoldAmount copper={p.q.p50} />
                        </TableCell>
                        <TableCell className="text-right">
                          <GoldAmount copper={p.q.p90} />
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">{p.source === 'model' ? 'forecast' : 'naive'}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
