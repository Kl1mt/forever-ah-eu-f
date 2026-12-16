import { cn } from '@/lib/utils'

/** A price change share (0.05 = +5.0%): green up, red down, dash when unknown. */
export function ChangePct({ value, className }: { value: number | null | undefined; className?: string }) {
  if (value == null || Number.isNaN(value)) return <span className={cn('text-muted-foreground', className)}>–</span>
  const pct = value * 100
  const text = `${pct > 0 ? '+' : ''}${Math.abs(pct) >= 100 ? pct.toFixed(0) : pct.toFixed(1)}%`
  const tone = pct > 0.05 ? 'text-ok' : pct < -0.05 ? 'text-destructive' : 'text-muted-foreground'
  return <span className={cn('tabular whitespace-nowrap', tone, className)}>{text}</span>
}
