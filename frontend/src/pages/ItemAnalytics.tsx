// P07 parts of the Item page: statistics in the header, the seasonal heat map and the
// forecast fan (spec 06, spec 09 section 2).
import { tok } from '@/lib/theme'
import type { EChartsOption } from 'echarts'
import { useMemo } from 'react'
import { Chart } from '@/components/Chart'
import { GlossaryLink, NotEnoughHistory } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { Chip } from '@/components/ui/badge'
import { InfoPopover } from '@/components/ui/popover'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
import { useSkuForecast, useSkuHistory, useSkuSeasonality } from '@/lib/queries'
import { useNow } from '@/lib/hooks'
import { cn } from '@/lib/utils'

// Diverging scale for the heat map: blue = cheaper than usual (buy), orange = dearer
// (sell), grey midpoint. Window outlines use the brighter step of the same hue.
const DIV_LOW = tok('buy')
const DIV_MID = tok('surface-3')
const DIV_HIGH = tok('sell')
const BUY_LINE = tok('buy')
const SELL_LINE = tok('sell')
const FAN = tok('chart-area')

const viewerTz = () => Intl.DateTimeFormat().resolvedOptions().timeZone

// ---------------------------------------------------------------- header statistics

/** The tier, z and regime chips of the header (spec 06 sections 1 to 3). A value whose
 * sufficiency rule failed reads "not enough history". Nothing without statistics. */
export function AnalyticsChips({ a }: { a: SkuAnalytics | null | undefined }) {
  if (a == null) return null
  return (
    <>
      <GlossaryLink term="tier" title={TIER_HELP[a.tier]}>
        <Chip variant={a.tier === 'A' || a.tier === 'B' ? 'ok' : 'default'} data-testid="chip-tier">
          tier {a.tier}
        </Chip>
      </GlossaryLink>
      <GlossaryLink term="z" title="z: distance of the market price from fair value in units of hourly volatility; negative is cheap">
        {a.z != null ? (
          <Chip variant={a.z <= -1.5 ? 'accent' : a.z >= 1.5 ? 'warn' : 'default'} data-testid="chip-z">
            z {a.z >= 0 ? '+' : ''}
            {a.z.toFixed(2)} · {zWord(a.z)}
          </Chip>
        ) : (
          <Chip data-testid="chip-z">z: not enough history</Chip>
        )}
      </GlossaryLink>
      <GlossaryLink term="regime" title={a.regime ? REGIME_HELP[a.regime] : undefined}>
        {a.regime ? (
          <Chip variant={a.regime === 'falling' ? 'bad' : a.regime === 'rising' ? 'ok' : 'default'} data-testid="chip-regime">
            {a.regime === 'falling' ? '↘' : a.regime === 'rising' ? '↗' : '→'} {a.regime}
            {a.slope_7d != null ? ` ${a.slope_7d >= 0 ? '+' : ''}${formatPct(a.slope_7d)}/day` : ''}
          </Chip>
        ) : (
          <Chip data-testid="chip-regime">trend: not enough history</Chip>
        )}
      </GlossaryLink>
    </>
  )
}

// ---------------------------------------------------------------- heat map

export function heatOption(cells: HeatCell[], maxAbs: number): EChartsOption {
  const hours = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, '0'))
  return {
    grid: { left: 4, right: 4, top: 4, bottom: 44, containLabel: true },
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
      itemHeight: 140,
      itemWidth: 6,
      text: [`+${maxAbs.toFixed(1)}%`, `-${maxAbs.toFixed(1)}%`],
      textStyle: { color: tok('muted') },
      inRange: { color: [DIV_LOW, DIV_MID, DIV_HIGH] },
    },
    series: [
      {
        type: 'heatmap',
        data: cells.map((c) => ({
          value: [c.hour, c.day, c.pct],
          cell: c,
          itemStyle: {
            // rounded cells with a gap; the windows are outlined in their colour
            borderRadius: 4,
            borderColor: c.window === 'buy' ? BUY_LINE : c.window === 'sell' ? SELL_LINE : tok('surface'),
            borderWidth: 2,
          },
        })),
        emphasis: { itemStyle: { borderColor: tok('text'), borderWidth: 2 } },
      },
    ],
  }
}

export function SeasonalityCard({ sku, house }: { sku: number; house: number }) {
  const q = useSkuSeasonality(sku, house)
  const s = q.data
  const cutPct = s ? (Math.exp(s.tradable_min_amp) - 1) * 100 : null
  return (
    <Card id="pattern" data-testid="seasonality" className="scroll-mt-28">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          {s?.kind === 'weekly' ? 'Weekly pattern' : s?.kind === 'daily' ? 'Daily pattern' : 'Price cycle'}
          <InfoPopover label="About the price pattern" to="/help/market#item-page">
            <p>
              How far the price sits above or below its trend by hour and weekday, as a share of the price. Outlined: the cheapest 3-hour window to{' '}
              <b>buy</b> (blue) and the dearest window to <b>sell</b> after it (orange).
            </p>
            {s && cutPct != null && (
              <p>
                A cycle is tradable when its swing is over {cutPct.toFixed(1)}% (the cut plus a margin) and its consistency is at least{' '}
                {formatPct(s.tradable_min_consistency, 0)}. Consistency is the share of past cycles in the last 30 days where selling in the sell window
                beat buying in the buy window by more than the cut.
              </p>
            )}
          </InfoPopover>
        </CardTitle>
        {s?.kind && (
          <Chip variant={s.tradable ? 'ok' : 'warn'} data-testid="tradable">
            {s.tradable ? 'tradable cycle' : 'not tradable'}
          </Chip>
        )}
      </CardHeader>
      <CardContent className="pt-3">{q.isPending ? <Skeleton className="h-64 w-full" /> : s && s.kind ? <SeasonalityBody s={s} /> : <SeasonalityEmpty s={s} />}</CardContent>
    </Card>
  )
}

function SeasonalityEmpty({ s }: { s: SeasonalityResponse | undefined }) {
  return (
    <div className="grid h-32 place-items-center text-center" data-testid="seasonality-empty">
      <NotEnoughHistory
        need={`${s?.min_days.daily ?? 10} covered days in the last 30 for a daily pattern, ${s?.min_days.weekly ?? 21} for a weekly one`}
      />
    </div>
  )
}

function Window({ tone, label, children }: { tone: 'buy' | 'sell'; label: string; children: React.ReactNode }) {
  return (
    <div className={cn('rounded-lg bg-surface-2 px-3.5 py-2.5 shadow-[inset_2px_0_0_currentColor]', tone === 'buy' ? 'text-buy' : 'text-sell')}>
      <div className="text-label font-medium text-muted">{label}</div>
      <div className="text-h2 text-text">{children}</div>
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
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3">
        <Window tone="buy" label={`Cheapest ${s.window_hours} hours · buy from`}>
          <span className="tabular" data-testid="buy-window">
            {s.buy_how != null ? howLabel(s.buy_how, cycle, shift) : '–'}
          </span>
          {every}
        </Window>
        <Window tone="sell" label={`Dearest ${s.window_hours} hours · sell from`}>
          <span className="tabular" data-testid="sell-window">
            {s.sell_how != null ? howLabel(s.sell_how, cycle, shift) : '–'}
          </span>
          {every}
        </Window>
      </div>
      <Chart option={option} height={260} />
      <div className="flex flex-wrap gap-x-8 gap-y-1 text-table">
        <span>
          <span className="text-muted">Swing </span>
          <span className="font-medium tabular">{ampPct != null ? `${ampPct.toFixed(1)}%` : '–'}</span>
        </span>
        <span>
          <span className="text-muted">Consistency </span>
          <span className="font-medium tabular" data-testid="consistency">
            {s.consistency != null ? formatPct(s.consistency, 0) : 'not enough cycles'}
          </span>
        </span>
        <span className="text-muted md:ml-auto">
          Hours in {zoneText}
          {cycle === 24 ? '; one daily profile, the same on every weekday' : ''}
          {s.as_of ? ` · computed ${formatTime(s.as_of)}` : ''}
        </span>
      </div>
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
    grid: { left: 4, right: 8, top: 36, bottom: 4 },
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
        lineStyle: { width: 2, color: tok('chart-line') },
        itemStyle: { color: tok('chart-line') },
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
  const mixed = new Set(fan.map((p) => p.source)).size > 1
  return (
    <Card id="forecast" data-testid="forecast" className="scroll-mt-28">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          Forecast
          <InfoPopover label="About the forecast" to="/help/market#item-page">
            <p>
              The market price in 6 hours and in 1, 3 and 7 days: the median with a 25-75% and a 10-90% band. Where the model has not beaten "the price
              stays where it is" on this item, that simple band is shown instead.
            </p>
          </InfoPopover>
        </CardTitle>
        {option && <Chip variant={skill ? 'accent' : 'default'}>{skill ? 'forecast' : 'naive band'}</Chip>}
      </CardHeader>
      <CardContent className="flex flex-col gap-3 pt-3">
        {fq.isPending ? (
          <Skeleton className="h-64 w-full" />
        ) : !option ? (
          <div className="grid h-32 place-items-center" data-testid="forecast-empty">
            <NotEnoughHistory need="12 prices in the last 24 hours and enough past forecast errors" />
          </div>
        ) : (
          <>
            {!skill && (
              <p className="text-table text-muted" data-testid="no-skill">
                No forecast skill for this item yet: the band is the range of "the price stays where it is", not a prediction of direction. Use the fair
                value instead.
              </p>
            )}
            <Chart option={option} height={260} />
            <div className="overflow-x-auto">
              <Table cards>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>In</TableHead>
                    <TableHead className="text-right">10%</TableHead>
                    <TableHead className="text-right">Median</TableHead>
                    <TableHead className="text-right">90%</TableHead>
                    {mixed && <TableHead>Band</TableHead>}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {fan.map((p) => {
                    return (
                      <TableRow key={p.ts}>
                        <TableCell className="tabular" title={formatTime(p.ts)}>
                          {p.h < 24 ? `${p.h} h` : `${p.h / 24} d`}
                        </TableCell>
                        <TableCell className="text-right">
                          <GoldAmount copper={p.q.p10} />
                        </TableCell>
                        <TableCell className="text-right">
                          <GoldAmount copper={p.q.p50} />
                        </TableCell>
                        <TableCell className="text-right">
                          <GoldAmount copper={p.q.p90} />
                        </TableCell>
                        {mixed && <TableCell className="text-label text-muted">{p.source === 'model' ? 'forecast' : 'naive'}</TableCell>}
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
