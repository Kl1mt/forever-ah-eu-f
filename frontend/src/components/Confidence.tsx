import { cn } from '@/lib/utils'

/** Confidence 0..1 as five bars with a label (low under 0.4, medium under 0.7, high). */
export function ConfidenceMeter({ value, className }: { value: number | null | undefined; className?: string }) {
  if (value == null || Number.isNaN(value)) return <span className="text-muted-foreground">–</span>
  const v = Math.min(1, Math.max(0, value))
  const filled = Math.round(v * 5)
  const level = v < 0.4 ? 'low' : v < 0.7 ? 'medium' : 'high'
  const colour = v < 0.4 ? 'bg-destructive' : v < 0.7 ? 'bg-warn' : 'bg-ok'
  return (
    <span
      className={cn('inline-flex items-center gap-1.5', className)}
      title={`confidence ${Math.round(v * 100)}%`}
      role="meter"
      aria-valuemin={0}
      aria-valuemax={1}
      aria-valuenow={v}
      aria-label="confidence"
    >
      <span className="inline-flex items-end gap-0.5">
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i} className={cn('w-1 rounded-sm', i < filled ? colour : 'bg-muted')} style={{ height: 6 + i * 2 }} />
        ))}
      </span>
      <span className="text-xs text-muted-foreground">{level}</span>
    </span>
  )
}

/** Marks a number derived from inferred sales (spec 09: on every sales-derived number). */
export function Estimated({ className }: { className?: string }) {
  return (
    <sup
      className={cn('ml-0.5 cursor-help text-[0.7em] text-muted-foreground', className)}
      title="Estimated: inferred from listings that disappeared, not from reported sales"
      aria-label="estimated"
    >
      est.
    </sup>
  )
}

/** Shown instead of a statistic whose sufficiency flag is false. */
export function NotEnoughHistory({ need, className }: { need?: string; className?: string }) {
  return (
    <span
      className={cn('inline-flex items-center gap-1 text-xs text-muted-foreground italic', className)}
      title={need ? `Needs ${need}` : undefined}
    >
      not enough history{need ? ` (needs ${need})` : ''}
    </span>
  )
}
