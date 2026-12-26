import { describe, expect, it } from 'vitest'
import { GOLD_AXIS, themed } from '@/components/Chart'
import { tok } from '@/lib/theme'

type Axis = { axisLabel: Record<string, unknown>; splitLine: unknown }

describe('the theme of the charts', () => {
  it('keeps the look of the axis labels when a page sets their text', () => {
    const say = (v: number) => `${v} g`
    const y = themed({ yAxis: { type: 'value', axisLabel: { formatter: say } } }).yAxis as unknown as Axis
    expect(y.axisLabel).toMatchObject({ formatter: say, color: tok('chart-axis'), fontSize: 11 })
    expect(y.splitLine).toEqual({ lineStyle: { color: tok('chart-grid') } })
  })

  it('does so for each of several axes, and a page can still hide or change them', () => {
    const x = themed({ xAxis: [{ axisLabel: { show: false } }, { axisLabel: { fontSize: 9 } }, {}] }).xAxis as unknown as Axis[]
    expect(x.map((a) => a.axisLabel)).toMatchObject([{ show: false, fontSize: 11 }, { fontSize: 9 }, { fontSize: 11 }])
    expect(x.every((a) => a.axisLabel.color === tok('chart-axis'))).toBe(true)
  })
})

describe('an axis of amounts', () => {
  it('writes short gold on the labels and the amount itself at the crosshair, never bare copper', () => {
    expect(GOLD_AXIS.axisLabel.formatter(465_606)).toBe('47g')
    const at = (value: unknown) => GOLD_AXIS.axisPointer.label.formatter({ value })
    // the pointer lies between two coppers
    expect([465_606, 465_605.7, -83.6, 20_882_345.2].map(at)).toEqual(['46g 56s 06c', '46g 56s 06c', '-84c', '2,088g'])
  })
})
