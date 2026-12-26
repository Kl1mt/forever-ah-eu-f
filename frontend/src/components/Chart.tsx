import type { EChartsOption } from 'echarts'
import { useEffect, useRef } from 'react'
import { formatGold, goldAxis } from '@/lib/format'
import { useReducedMotion } from '@/lib/motion'
import { CHART_COLORS, resolveTokens, tok } from '@/lib/theme'
import { cn } from '@/lib/utils'

export { CHART_COLORS }

// One theme for every chart (spec 09 section 2a), built from the tokens: no colour is
// written here or in a page's chart options (they use `tok()` from lib/theme).

const FONT = 'Geist, system-ui, sans-serif'

const base: EChartsOption = {
  backgroundColor: 'transparent',
  color: CHART_COLORS,
  textStyle: { color: tok('chart-axis'), fontFamily: FONT, fontSize: 11 },
  grid: { left: 4, right: 12, top: 48, bottom: 4, containLabel: true },
  legend: {
    top: 0,
    left: 0,
    icon: 'roundRect',
    itemWidth: 14,
    itemHeight: 3,
    itemGap: 18,
    textStyle: { color: tok('muted'), fontSize: 12.5, fontFamily: FONT },
    inactiveColor: tok('surface-3'),
  },
  tooltip: {
    trigger: 'axis',
    confine: true,
    backgroundColor: tok('surface-3'),
    borderWidth: 0,
    padding: [10, 12],
    textStyle: { color: tok('text'), fontSize: 12.5, fontFamily: FONT },
    // the tooltip is HTML, so the overlay tokens apply directly
    extraCssText: 'border-radius:12px;box-shadow:var(--shadow-overlay);font-variant-numeric:tabular-nums',
    // crosshair: a line on the hovered time and on the value under the pointer
    axisPointer: {
      type: 'cross',
      lineStyle: { color: tok('muted', 0.5), type: 'dashed', width: 1 },
      crossStyle: { color: tok('muted', 0.5), type: 'dashed', width: 1 },
      label: { backgroundColor: tok('surface-3'), color: tok('text'), fontSize: 11, fontFamily: FONT, padding: [4, 6], borderRadius: 6 },
    },
  },
  // draw-in: the line draws once in about 0.9 s; later updates move quickly
  animationDuration: 900,
  animationEasing: 'cubicOut',
  animationDurationUpdate: 250,
}

const axis = {
  axisLine: { show: false },
  axisTick: { show: false },
  splitLine: { lineStyle: { color: tok('chart-grid') } },
  axisLabel: { color: tok('chart-axis'), fontSize: 11, fontFamily: FONT, hideOverlap: true },
  nameTextStyle: { color: tok('chart-axis'), fontSize: 11, fontFamily: FONT },
}

/** A value axis of copper amounts: short gold at the steps, and where the crosshair meets the
 * axis the amount (from 1,000 gold up whole gold), not the bare copper number of ECharts. An
 * axis that sets its own `min` or `max` hides that end's label: it is no step, but an odd
 * amount beside one. */
export const GOLD_AXIS = {
  type: 'value' as const,
  minInterval: 1,
  axisLabel: { formatter: goldAxis },
  axisPointer: { label: { formatter: (at: { value: unknown }) => formatGold(Math.round(Number(at.value)), { compact: true }) } },
}
/** The `valueFormatter` of the tooltip that goes with it. */
export const goldTip = (v: unknown) => (typeof v === 'number' ? formatGold(Math.round(v)) : '–')

// Lines are smooth (monotone: a curve never overshoots its points, so it shows no price
// that was not there) and 2 px unless a page says otherwise.
function seriesDefaults(s: unknown): unknown {
  const one = (x: Record<string, unknown>) =>
    x.type === 'line' ? { smooth: x.step ? false : 0.35, smoothMonotone: 'x', ...x, lineStyle: { width: 2, ...(x.lineStyle as object) } } : x
  return Array.isArray(s) ? s.map((x) => one(x as Record<string, unknown>)) : s ? one(s as Record<string, unknown>) : s
}

/** Wheel and drag zoom on the x axis (a time axis: the Item price chart, net worth). */
const ZOOM: EChartsOption['dataZoom'] = [{ type: 'inside', xAxisIndex: 'all', filterMode: 'none', zoomOnMouseWheel: true, moveOnMouseMove: true }]

export function themed(option: EChartsOption, opts: { zoom?: boolean; animate?: boolean } = {}): EChartsOption {
  // a page that sets the text of the labels keeps their look
  const one = (a: { axisLabel?: object }) => ({ ...axis, ...a, axisLabel: { ...axis.axisLabel, ...a.axisLabel } })
  const withAxis = (a: unknown) => (Array.isArray(a) ? a.map(one) : a ? one(a) : a)
  const tip = option.tooltip as Record<string, unknown> | undefined
  const merged: EChartsOption = {
    ...base,
    ...(opts.zoom ? { dataZoom: ZOOM } : {}),
    ...option,
    grid: Array.isArray(option.grid) ? option.grid : { ...(base.grid as object), ...(option.grid as object) },
    tooltip: {
      ...(base.tooltip as object),
      ...tip,
      // an item tooltip (heat map, bars by category) has no crosshair
      ...(tip?.trigger === 'item' ? { axisPointer: { type: 'none' } } : {}),
    },
    legend: { ...(base.legend as object), ...(option.legend as object) },
    xAxis: withAxis(option.xAxis) as EChartsOption['xAxis'],
    yAxis: withAxis(option.yAxis) as EChartsOption['yAxis'],
    series: seriesDefaults(option.series) as EChartsOption['series'],
    ...(opts.animate === false ? { animation: false } : {}),
  }
  return merged
}

/** ECharts with the app theme. Loads echarts lazily (its own chunk) and resizes with
 * its container. `zoom` adds wheel and drag zoom on the x axis. */
export function Chart({
  option,
  height = 280,
  className,
  zoom = false,
}: {
  option: EChartsOption
  height?: number
  className?: string
  zoom?: boolean
}) {
  const el = useRef<HTMLDivElement>(null)
  const chart = useRef<import('echarts').ECharts | null>(null)
  const reduced = useReducedMotion()
  const build = () => resolveTokens(themed(option, { zoom, animate: !reduced }))
  // the newest option, for the first draw: echarts may finish loading after the option changed
  const latest = useRef(build)
  useEffect(() => {
    latest.current = build
  })

  useEffect(() => {
    let disposed = false
    let ro: ResizeObserver | null = null
    void import('echarts').then((echarts) => {
      if (disposed || !el.current) return
      chart.current = echarts.init(el.current, undefined, { renderer: 'canvas' })
      chart.current.setOption(latest.current())
      ro = new ResizeObserver(() => chart.current?.resize())
      ro.observe(el.current)
    })
    return () => {
      disposed = true
      ro?.disconnect()
      chart.current?.dispose()
      chart.current = null
    }
    // The chart is created once; option changes are applied by the effect below.
  }, [])

  useEffect(() => {
    chart.current?.setOption(build(), { notMerge: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [option, zoom, reduced])

  return <div ref={el} className={cn('w-full', className)} style={{ height }} />
}
