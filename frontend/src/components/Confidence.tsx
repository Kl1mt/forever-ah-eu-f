import { Popover } from 'radix-ui'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'

/** A marker that opens its glossary entry (P12). Rows that expand or navigate on click do
 * not see the click. */
export function GlossaryLink({
  term,
  title,
  className,
  children,
}: {
  term: 'tier' | 'confidence' | 'estimated' | 'z' | 'regime' | 'fair-value'
  title?: string
  className?: string
  children: React.ReactNode
}) {
  return (
    <Link
      to={`/help/glossary#${term}`}
      title={title}
      className={cn('cursor-help no-underline', className)}
      onClick={(e) => e.stopPropagation()}
      data-glossary={term}
    >
      {children}
    </Link>
  )
}

/** Confidence 0..1 as five bars with a label (low under 0.4, medium under 0.7, high). */
export function ConfidenceMeter({ value, className }: { value: number | null | undefined; className?: string }) {
  if (value == null || Number.isNaN(value)) return <span className="text-muted-foreground">–</span>
  const v = Math.min(1, Math.max(0, value))
  const filled = Math.round(v * 5)
  const level = v < 0.4 ? 'low' : v < 0.7 ? 'medium' : 'high'
  const colour = v < 0.4 ? 'bg-destructive' : v < 0.7 ? 'bg-warn' : 'bg-ok'
  return (
    <GlossaryLink term="confidence" title={`confidence ${Math.round(v * 100)}%: what it means`}>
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
    </GlossaryLink>
  )
}

/** The known biases of inferred sales (spec 04 section 8), shown by every "est." marker. */
export const SALES_BIASES = [
  'Auctions posted and bought inside one hour are never seen, so sales are undercounted, most for fast-moving cheap commodities.',
  'A seller who cancels the cheapest listing is counted as a sale.',
  'Listings that vanish in their last hour may have sold or expired; these "ambiguous" units are left out of sales, so a real sale in an auction\'s last hour is missed.',
  'Thin markets with only a few listings give noisy estimates.',
  'Later, the Inventory page compares these estimates with your own recorded sales to measure the bias.',
]

/** Marks a number derived from inferred sales (spec 09: on every sales-derived number).
 * Click (or tap) for a short explanation of how sales are inferred and their biases. */
export function Estimated({ className }: { className?: string }) {
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          type="button"
          className={cn('ml-0.5 cursor-help align-super text-[0.7em] text-muted-foreground underline decoration-dotted hover:text-foreground', className)}
          aria-label="estimated: how sales are inferred"
          onClick={(e) => e.stopPropagation()}
        >
          est.
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="center"
          sideOffset={6}
          collisionPadding={8}
          className="z-50 w-80 max-w-[calc(100vw-16px)] rounded-md border bg-card p-3 text-xs leading-relaxed text-card-foreground shadow-lg"
        >
          <p className="mb-2 font-medium text-foreground">Estimated from snapshots</p>
          <p className="mb-2 text-muted-foreground">
            The game does not report sales. Listings that disappear between two hourly snapshots are classed as sold, cancelled,
            expired or ambiguous from their time left and price. Known biases:
          </p>
          <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
            {SALES_BIASES.map((b) => (
              <li key={b}>{b}</li>
            ))}
          </ul>
          <Link to="/help/glossary#estimated" className="mt-2 inline-block underline" onClick={(e) => e.stopPropagation()}>
            More in the glossary
          </Link>
          <Popover.Arrow className="fill-border" />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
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
