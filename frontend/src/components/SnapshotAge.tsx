import { Badge } from '@/components/ui/badge'
import { ageMinutes, formatDuration, formatTime } from '@/lib/format'
import { useNow } from '@/lib/hooks'

export const FRESH_MINUTES = 75

/** Age of the market data a view is based on: green under 75 minutes, amber at 75 or
 * more (spec 09 section 2); grey when there is no snapshot. */
export function SnapshotAge({ ts, label = 'data' }: { ts: string | null | undefined; label?: string }) {
  const now = useNow()
  const age = ageMinutes(ts, now)
  if (age == null) return <Badge variant="outline">no {label} yet</Badge>
  const fresh = age < FRESH_MINUTES
  return (
    <Badge variant={fresh ? 'ok' : 'warn'} title={`snapshot ${formatTime(ts)}`}>
      <span className={fresh ? 'size-1.5 rounded-full bg-ok' : 'size-1.5 rounded-full bg-warn'} />
      {label ? `${label} ` : ''}
      {formatDuration(age)} old
    </Badge>
  )
}
