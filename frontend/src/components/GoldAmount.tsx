import { formatGold, goldParts } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Integer copper shown as `12g 34s 56c` with coloured units (spec 09 section 2). */
export function GoldAmount({
  copper,
  compact = false,
  signed = false,
  className,
}: {
  copper: number | null | undefined
  compact?: boolean
  /** Colour negatives red and prefix positives with + (profit columns). */
  signed?: boolean
  className?: string
}) {
  if (copper == null) return <span className={cn('text-muted-foreground', className)}>–</span>
  const p = goldParts(copper)
  const text = formatGold(copper, { compact })
  const tone = signed ? (p.negative ? 'text-destructive' : copper > 0 ? 'text-ok' : '') : ''
  // Render from the formatted string so display and tests share one rule.
  const parts = text.replace(/^-/, '').split(' ')
  return (
    <span className={cn('tabular whitespace-nowrap', tone, className)} title={`${copper.toLocaleString('en-US')} copper`}>
      {p.negative ? '-' : signed && copper > 0 ? '+' : ''}
      {parts.map((part, i) => {
        const unit = part.slice(-1)
        const colour = unit === 'g' ? 'text-gold' : unit === 's' ? 'text-silver' : 'text-copper'
        return (
          <span key={i}>
            {i > 0 && ' '}
            <span className={signed ? undefined : 'text-foreground'}>{part.slice(0, -1)}</span>
            <span className={cn(colour, 'text-[0.8em]')}>{unit}</span>
          </span>
        )
      })}
    </span>
  )
}
