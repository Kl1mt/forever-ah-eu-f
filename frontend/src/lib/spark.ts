// Geometry of the small lines drawn as SVG (the 7-day line of a row, the net worth line
// of the Dashboard): pure, so it is unit-tested and needs no chart library.

export type Pt = readonly [number, number]

/** A smooth path through `pts` (x ascending) that never overshoots its points: monotone
 * cubic interpolation (Fritsch and Carlson), so the curve shows no price that was not
 * there (spec 09 section 2a). */
export function monotonePath(pts: readonly Pt[]): string {
  const n = pts.length
  if (n === 0) return ''
  const f = (v: number) => String(Math.round(v * 100) / 100)
  if (n === 1) return `M${f(pts[0][0])},${f(pts[0][1])}`
  const dx: number[] = []
  const slope: number[] = []
  for (let i = 0; i < n - 1; i++) {
    dx.push(pts[i + 1][0] - pts[i][0])
    slope.push(dx[i] === 0 ? 0 : (pts[i + 1][1] - pts[i][1]) / dx[i])
  }
  const m: number[] = [slope[0]]
  for (let i = 1; i < n - 1; i++) m.push(slope[i - 1] * slope[i] <= 0 ? 0 : (slope[i - 1] + slope[i]) / 2)
  m.push(slope[n - 2])
  for (let i = 0; i < n - 1; i++) {
    if (slope[i] === 0) {
      m[i] = 0
      m[i + 1] = 0
      continue
    }
    const a = m[i] / slope[i]
    const b = m[i + 1] / slope[i]
    const s = a * a + b * b
    if (s > 9) {
      const t = 3 / Math.sqrt(s)
      m[i] = t * a * slope[i]
      m[i + 1] = t * b * slope[i]
    }
  }
  let d = `M${f(pts[0][0])},${f(pts[0][1])}`
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3
    d += `C${f(pts[i][0] + h)},${f(pts[i][1] + m[i] * h)} ${f(pts[i + 1][0] - h)},${f(pts[i + 1][1] - m[i + 1] * h)} ${f(pts[i + 1][0])},${f(pts[i + 1][1])}`
  }
  return d
}

export interface SparkShape {
  line: string
  /** The line closed down to the bottom edge: the soft area under it. */
  area: string
  /** The last point (the end dot). */
  end: Pt
  /** True when the series ends below its start. */
  down: boolean
}

/** `series` (`[x, value]`, x ascending) scaled into a `w` x `h` box with `pad` px free at
 * every edge; null with fewer than two points (no line to draw). `span` fixes the x range
 * (the 42 buckets of a week), so a short history sits at the right of the box. */
export function sparkShape(series: readonly Pt[], w: number, h: number, pad = 3, span?: readonly [number, number]): SparkShape | null {
  if (series.length < 2) return null
  const x0 = span ? span[0] : series[0][0]
  const x1 = span ? span[1] : series[series.length - 1][0]
  let lo = Infinity
  let hi = -Infinity
  for (const [, v] of series) {
    if (v < lo) lo = v
    if (v > hi) hi = v
  }
  const sx = x1 === x0 ? 0 : (w - 2 * pad) / (x1 - x0)
  const sy = hi === lo ? 0 : (h - 2 * pad) / (hi - lo)
  const pts = series.map(([x, v]) => [pad + (x - x0) * sx, hi === lo ? h / 2 : h - pad - (v - lo) * sy] as const)
  const line = monotonePath(pts)
  const first = pts[0]
  const end = pts[pts.length - 1]
  const f = (v: number) => String(Math.round(v * 100) / 100)
  return {
    line,
    area: `${line}L${f(end[0])},${h}L${f(first[0])},${h}Z`,
    end,
    down: series[series.length - 1][1] < series[0][1],
  }
}

/** True when a series covers less than a seventh of the span (under a day of a week): too
 * little to draw as a week's line. */
export function tooThin(series: readonly Pt[], span: readonly [number, number]): boolean {
  return series.length >= 2 && (series[series.length - 1][0] - series[0][0]) * 7 < span[1] - span[0]
}
