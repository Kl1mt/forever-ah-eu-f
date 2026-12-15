import type { EChartsOption } from 'echarts'
import { useEffect, useRef } from 'react'
import { cn } from '@/lib/utils'

// One theme for every chart: colours from index.css, muted axes, no animation spam.
export const CHART_COLORS = ['#f2c94c', '#4f9dde', '#3fb950', '#e5484d', '#a335ee', '#d08a4f', '#9aa3b2']

const base: EChartsOption = {
  backgroundColor: 'transparent',
  color: CHART_COLORS,
  textStyle: { color: '#9aa3b2', fontFamily: 'ui-sans-serif, system-ui, sans-serif' },
  grid: { left: 8, right: 16, top: 32, bottom: 8, containLabel: true },
  legend: { textStyle: { color: '#c0c6cf' }, top: 0 },
  tooltip: {
    trigger: 'axis',
    backgroundColor: '#171a21',
    borderColor: '#2a2f3a',
    textStyle: { color: '#e6e8eb' },
  },
  animationDuration: 300,
}

const axis = {
  axisLine: { lineStyle: { color: '#2a2f3a' } },
  splitLine: { lineStyle: { color: '#1e222b' } },
  axisLabel: { color: '#9aa3b2' },
}

function themed(option: EChartsOption): EChartsOption {
  const withAxis = (a: unknown) =>
    Array.isArray(a) ? a.map((x) => ({ ...axis, ...x })) : a ? { ...axis, ...(a as object) } : a
  return {
    ...base,
    ...option,
    grid: { ...(base.grid as object), ...(option.grid as object) },
    tooltip: { ...(base.tooltip as object), ...(option.tooltip as object) },
    legend: { ...(base.legend as object), ...(option.legend as object) },
    xAxis: withAxis(option.xAxis) as EChartsOption['xAxis'],
    yAxis: withAxis(option.yAxis) as EChartsOption['yAxis'],
  }
}

/** ECharts with the app theme. Loads echarts lazily (its own chunk) and resizes with
 * its container. */
export function Chart({ option, height = 280, className }: { option: EChartsOption; height?: number; className?: string }) {
  const el = useRef<HTMLDivElement>(null)
  const chart = useRef<import('echarts').ECharts | null>(null)

  useEffect(() => {
    let disposed = false
    let ro: ResizeObserver | null = null
    void import('echarts').then((echarts) => {
      if (disposed || !el.current) return
      chart.current = echarts.init(el.current, undefined, { renderer: 'canvas' })
      chart.current.setOption(themed(option))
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    chart.current?.setOption(themed(option), { notMerge: true })
  }, [option])

  return <div ref={el} className={cn('w-full', className)} style={{ height }} />
}
