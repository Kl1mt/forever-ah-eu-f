import { useId } from 'react'
import { sparkShape, tooThin, type Pt } from '@/lib/spark'
import { cn } from '@/lib/utils'

/** The small price line of a row (spec 09 section 2a): `neg` when the price ends below
 * its start and the chart's line colour otherwise, a soft area and an end dot. It draws in
 * once. `span` is the x range the box stands for (the buckets of the week). Nothing but a
 * dash when there are fewer than two points, or when the points cover less than a seventh
 * of the span (under a day of a week): a sliver at the edge would read as a trend. */
export function Sparkline({
  points,
  span,
  width = 96,
  height = 30,
  label = '7-day price',
  className,
}: {
  points: readonly Pt[] | undefined
  span?: readonly [number, number]
  width?: number
  height?: number
  label?: string
  className?: string
}) {
  const id = useId()
  const thin = !!points && !!span && tooThin(points, span)
  const s = points && !thin ? sparkShape(points, width, height, 3, span) : null
  if (!s)
    return (
      <span
        className={cn('inline-block text-center text-faint', className)}
        style={{ width }}
        title={thin ? 'not enough history for a 7-day line' : 'no price history in the last 7 days'}
        data-testid="spark-empty"
      >
        –
      </span>
    )
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      role="img"
      aria-label={`${label}: ${s.down ? 'down' : 'up or flat'}`}
      className={cn('block shrink-0', s.down ? 'text-neg' : 'text-chart-line', className)}
      data-testid="spark"
      data-down={s.down}
    >
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="currentColor" stopOpacity="0.3" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={s.area} fill={`url(#${id})`} className="animate-fade" />
      <path d={s.line} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" pathLength={1} className="spark-draw" />
      <circle cx={s.end[0]} cy={s.end[1]} r="2" fill="currentColor" className="animate-fade" />
    </svg>
  )
}

/** A larger line of the same kind with an area (net worth over time). */
export function AreaLine({ points, height = 120, label, className }: { points: readonly Pt[]; height?: number; label: string; className?: string }) {
  const id = useId()
  const w = 600
  const s = sparkShape(points, w, height, 2)
  if (!s) return null
  return (
    <svg viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" role="img" aria-label={label} className={cn('block w-full text-chart-line', className)} style={{ height }}>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="currentColor" stopOpacity="0.34" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={s.area} fill={`url(#${id})`} className="animate-fade" />
      <path d={s.line} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" pathLength={1} className="spark-draw" />
    </svg>
  )
}
