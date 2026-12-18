import { Link } from 'react-router'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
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

/** Confidence 0..1 as five bars and the percentage (spec 09 section 2a). */
export function ConfidenceMeter({ value, className }: { value: number | null | undefined; className?: string }) {
  if (value == null || Number.isNaN(value)) return <span className="text-muted">–</span>
  const v = Math.min(1, Math.max(0, value))
  const filled = Math.round(v * 5)
  const pct = Math.round(v * 100)
  return (
    <GlossaryLink term="confidence" title={`confidence ${pct}%: what it means`}>
      <span
        className={cn('inline-flex items-center gap-1.5', className)}
        role="meter"
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={v}
        aria-label="confidence"
      >
        <span className="inline-flex items-center gap-0.5">
          {[0, 1, 2, 3, 4].map((i) => (
            <span key={i} className={cn('h-3 w-[5px] rounded-[2px]', i < filled ? 'bg-accent' : 'bg-surface-3')} />
          ))}
        </span>
        <span className="text-xs text-muted">{pct}%</span>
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
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className={cn('ml-0.5 cursor-help align-super text-[0.7em] text-muted underline decoration-dotted hover:text-text', className)}
          aria-label="estimated: how sales are inferred"
          onClick={(e) => e.stopPropagation()}
        >
          est.
        </button>
      </PopoverTrigger>
      <PopoverContent side="top" align="center" onClick={(e) => e.stopPropagation()}>
        <p className="mb-2 font-medium text-text">Estimated from snapshots</p>
        <p className="mb-2 text-muted">
          The game does not report sales. Listings that disappear between two hourly snapshots are classed as sold, cancelled,
          expired or ambiguous from their time left and price. Known biases:
        </p>
        <ul className="list-disc space-y-1 pl-4 text-muted">
          {SALES_BIASES.map((b) => (
            <li key={b}>{b}</li>
          ))}
        </ul>
        <Link to="/help/glossary#estimated" className="mt-2 inline-block font-medium text-accent-ink hover:underline">
          More in the glossary
        </Link>
      </PopoverContent>
    </Popover>
  )
}

/** Shown instead of a statistic whose sufficiency flag is false: a hatched muted pill. */
export function NotEnoughHistory({ need, short = false, className }: { need?: string; /** The need only as the hover title (a narrow figure). */ short?: boolean; className?: string }) {
  return (
    <span
      className={cn('hatched inline-block max-w-full rounded-[8px] px-2.5 py-0.5 text-label font-medium text-muted', className)}
      title={need ? `Needs ${need}` : undefined}
    >
      not enough history{need && !short ? ` (needs ${need})` : ''}
    </span>
  )
}
