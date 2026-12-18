import { CheckCircle2, Circle } from 'lucide-react'
import { Link } from 'react-router'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { HOUSE_NAMES } from '@/lib/api'
import { useReadiness } from '@/lib/queries'
import { daysLeft, formatHistoryDays, MILESTONE_TEXT, readinessSentence } from '@/lib/readiness'
import { cn } from '@/lib/utils'

const houseName = (h: number) => HOUSE_NAMES[h] ?? `House ${h}`

/** Dashboard card (P12): how much history the home house has and what it unlocks. The
 * day counts come from the analytics constants through `GET /api/readiness`. */
export function DataReadiness() {
  const r = useReadiness().data
  if (!r) return <Skeleton className="h-40" />
  return (
    <Card data-testid="readiness">
      <CardHeader>
        <CardTitle
          infoTo="/help/faq#history"
          info={
            <p>
              Statistics need days of history; each item needs its own (a day counts when the item was priced in at least {r.covered_min} hourly
              snapshots), so a rarely listed item takes longer.
            </p>
          }
        >
          Price history
        </CardTitle>
        <p className="text-label text-muted">
          {houseName(r.house)} has {formatHistoryDays(r.days)} of history.
        </p>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col gap-1.5">
          {r.milestones.map((m) => (
            <li key={m.id} className="flex items-start gap-2 text-sm" data-milestone={m.id} data-reached={m.reached}>
              {m.reached ? (
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-pos" aria-label="ready" />
              ) : (
                <Circle className="mt-0.5 size-4 shrink-0 text-muted" aria-label="not yet" />
              )}
              <span className={cn(!m.reached && 'text-muted')}>
                <span className="tabular-nums">{m.days === 0 ? 'From the start' : `${m.days} days`}</span>: {MILESTONE_TEXT[m.id]}
                {!m.reached && <span className="text-xs"> (in about {daysLeft(r, m.days)} more)</span>}
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

/** One line for an empty or thin list (Flips, Crafting, Item): what history is missing.
 * Renders nothing once every milestone is reached. */
export function ReadinessNote({ house, className }: { house?: number; className?: string }) {
  const r = useReadiness(house).data
  if (!r || r.next == null) return null
  return (
    <p className={cn('text-sm text-muted', className)} data-testid="readiness-note">
      {readinessSentence(r, houseName(r.house))}{' '}
      <Link to="/help/faq#history" className="underline">
        What arrives when
      </Link>
    </p>
  )
}
