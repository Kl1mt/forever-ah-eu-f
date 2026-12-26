// Small pieces that several parts of the import page use.
import { ChevronDown, Circle, CircleCheck } from 'lucide-react'
import { Fragment, useId, useState } from 'react'
import { Link } from 'react-router'
import { ItemLink } from '@/components/ItemLink'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { type Choices, costError, type Obstacle, type Standing } from '@/lib/addonImport'
import type { AddonInbox } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { reducedMotion } from '@/lib/motion'
import { cn } from '@/lib/utils'

export type Items = AddonInbox['items']

/** The server's list, what the user chose in it, and what follows from both. */
export interface List {
  inbox: AddonInbox
  items: Items
  choices: Choices
  standing: Standing
  change: (to: (now: Choices) => Choices) => void
}

/** What has just been done, said above the list. */
export interface Told {
  text: string
  /** The booking that was made: it can be undone at once. */
  booking?: number | null
  /** Stock corrections were in it, which "Undo" does not take back. */
  stock?: boolean
}

/** An item by its sku, with the look, link and tooltip it has everywhere. */
export function Item({ items, sku, link }: { items: Items; sku: number; link?: boolean }) {
  const it = items[sku]
  return (
    <ItemLink
      skuId={sku}
      name={it?.name ?? `item ${sku}`}
      quality={it?.quality}
      icon={it?.icon}
      suffix={it?.suffix_name}
      link={link}
      className={cn('align-middle', link !== false && 'max-md:min-h-10')}
    />
  )
}

/** A place on the user's disk. A narrow page breaks it behind a slash, not in the middle of a name. */
export const Path = ({ of }: { of: string }) =>
  of.split('/').map((part, i) => (
    <Fragment key={i}>
      {i > 0 && (
        <>
          /<wbr />
        </>
      )}
      {part}
    </Fragment>
  ))

/** One of a few answers. The mark keeps its place, so the row does not move when one is chosen. The
 * colour is the lighter one: `surface-2` cannot be told from the glow behind the first question. */
export function Choice({ chosen, onChoose, children }: { chosen: boolean; onChoose: () => void; children: React.ReactNode }) {
  const Mark = chosen ? CircleCheck : Circle
  return (
    <Button
      variant="secondary"
      aria-pressed={chosen}
      onClick={onChoose}
      className="bg-surface-3 hover:bg-accent-soft max-md:h-auto max-md:min-h-11 max-md:w-full max-md:justify-start max-md:py-1.5 max-md:text-left max-md:whitespace-normal aria-pressed:bg-accent-soft aria-pressed:text-accent-ink"
    >
      <Mark className={cn(!chosen && 'text-faint')} aria-hidden />
      {children}
    </Button>
  )
}

/** The cost of one unit, as the user types gold everywhere. Empty is right: it cost nothing. */
export function CostField({
  value,
  onChange,
  of,
  placeholder = 'Cost of one',
}: {
  value: string
  onChange: (text: string) => void
  /** The goods, for a screen reader. */
  of: string
  /** An example, where a heading says already what the field is. */
  placeholder?: string
}) {
  const error = costError(value)
  const id = useId()
  return (
    <div className="w-32 max-md:w-full">
      <Input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={`Cost of one ${of}`}
        aria-invalid={error != null}
        aria-describedby={error ? id : undefined}
        // On a phone it can stand on a card of the colour a field has.
        className="placeholder:text-muted max-md:h-11 max-md:bg-surface-3"
      />
      {error && (
        <p id={id} className="mt-1 text-xs whitespace-normal text-neg">
          {error}
        </p>
      )}
    </div>
  )
}

/** The beginning of a long list; the rest comes with the button. */
export function useMore<T>(rows: T[], page = 50): [rows: T[], more: React.ReactNode] {
  const [shown, setShown] = useState(page)
  const left = rows.length - shown
  return [
    rows.slice(0, shown),
    left > 0 && (
      <Button variant="ghost" className="mt-1 max-md:h-11" onClick={() => setShown((n) => n + page)}>
        Show more ({formatInt(left)} left)
      </Button>
    ),
  ]
}

/** A part of the page that opens and closes; its heading is the button. `start`: open at first. */
export function Fold({
  title,
  note,
  start = false,
  level: Heading = 'h2',
  children,
}: {
  title: string
  note?: React.ReactNode
  start?: boolean
  level?: 'h2' | 'h3'
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(start)
  const id = useId()
  return (
    <section>
      <Heading>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((o) => !o)}
          className="flex min-h-12 w-full items-center gap-x-3 rounded-lg px-3 py-2 text-left hover:bg-surface-2 md:px-4"
        >
          <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3">
            {/* The space takes no room here: it is for a screen reader. */}
            <span className={Heading === 'h2' ? 'text-h2' : 'text-sm font-semibold'}>{title}</span>{' '}
            {note && <span className="text-table font-normal tracking-normal text-muted">{note}</span>}
          </span>
          <ChevronDown className={cn('size-4 shrink-0 text-faint transition-transform duration-150', open && 'rotate-180')} aria-hidden />
        </button>
      </Heading>
      {open && (
        <div id={id} className="px-3 pt-1 pb-4 md:px-4">
          {children}
        </div>
      )}
    </section>
  )
}

/** Why something was refused; when a trade is in the way, with the way to it. */
export function Problem({ text, sku, className }: Obstacle & { className?: string }) {
  return (
    <p role="alert" className={cn('text-table text-neg', className)}>
      {text}
      {sku != null && (
        <>
          {' '}
          <Link to={`/item/${sku}#position`} className="font-medium text-accent-ink hover:underline">
            Go to this trade
          </Link>
        </>
      )}
    </p>
  )
}

/** Brings the user to what has just appeared, for the eye and for a screen reader. */
export function land(el: HTMLElement | null) {
  el?.focus({ preventScroll: true })
  el?.scrollIntoView({ block: 'start', behavior: reducedMotion() ? 'auto' : 'smooth' })
}

/** Leads to a question; its place exists once the list has asked it, so this waits for the page. */
export const toQuestion = (id: string | undefined) => requestAnimationFrame(() => land(document.getElementById(`ask-${id}`)))
