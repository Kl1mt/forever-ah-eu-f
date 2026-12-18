import { oneShot, useChangeCount } from '@/lib/motion'
import { cn } from '@/lib/utils'

/** A number that ticks once when its value changes (a new snapshot changed it; spec 09
 * section 2a). `value` is what is compared; the children are what is shown. */
export function Tick({ value, children, className }: { value: unknown; children: React.ReactNode; className?: string }) {
  const n = useChangeCount(value)
  return (
    <span className={cn('inline-block', oneShot(n, 'animate-tick', 'animate-tick-b'), className)} data-ticks={n}>
      {children}
    </span>
  )
}

/** The blocks of a page rise in once on a page change (300 ms). */
export function Rise({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('animate-rise', className)}>{children}</div>
}
