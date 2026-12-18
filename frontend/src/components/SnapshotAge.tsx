import { Badge } from '@/components/ui/badge'
import { ageMinutes, formatDuration, formatTime } from '@/lib/format'
import { useNow } from '@/lib/hooks'

export const FRESH_MINUTES = 75

/** Age of the market data a view is based on: a pill with a dot, `pos` under 75 minutes and
 * `warn` from 75 (spec 09 sections 2 and 2a); muted when there is no snapshot. */
export function SnapshotAge({ ts, label = 'data' }: { ts: string | null | undefined; label?: string }) {
  const now = useNow()
  const age = ageMinutes(ts, now)
  if (age == null) return <Badge variant="outline">no {label} yet</Badge>
  const fresh = age < FRESH_MINUTES
  return (
    <Badge variant={fresh ? 'ok' : 'warn'} title={`snapshot ${formatTime(ts)}`}>
      <span className="size-1.5 rounded-full bg-current shadow-[0_0_0_3px_color-mix(in_srgb,currentColor_18%,transparent)]" />
      {label ? `${label} ` : ''}
      {formatDuration(age)} old
    </Badge>
  )
}
