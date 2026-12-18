import type * as React from 'react'
import { useEffect, useRef } from 'react'
import { cn } from '@/lib/utils'

// Spec 09 section 2a: rows separated by `line` inside a card, column heads 11.5 px `faint`,
// cells 13.5 px.
// `cards`: under the phone breakpoint each row is a card (index.css `table.cards`): the
// first cell is its title, the others follow in two columns under their `label`.
export function Table({ className, cards, ...props }: React.ComponentProps<'table'> & { cards?: boolean }) {
  const ref = useRef<HTMLTableElement>(null)
  // A hand-written table names its cells from its column heads: the first cell of a row is
  // the card's title unless one is marked, and a cell without a label takes its head's text.
  useEffect(() => {
    const t = ref.current
    if (!cards || !t) return
    const heads = [...t.querySelectorAll(':scope > thead th')].map((h) => h.textContent?.trim() ?? '')
    for (const tr of t.querySelectorAll(':scope > tbody > tr')) {
      const cells = [...tr.children] as HTMLTableCellElement[]
      if (cells.some((c) => c.colSpan > 1)) continue
      if (!cells.some((c) => c.dataset.lead) && cells[0]) cells[0].dataset.lead = 'true'
      cells.forEach((c, i) => {
        if (!c.dataset.lead && !c.dataset.label && heads[i]) c.dataset.label = heads[i]
      })
    }
  })
  return (
    <div className={cn('relative w-full', cards ? 'md:overflow-x-auto' : 'overflow-x-auto')}>
      <table ref={ref} className={cn('w-full caption-bottom text-table', cards && 'cards', className)} {...props} />
    </div>
  )
}
export function TableHeader(props: React.ComponentProps<'thead'>) {
  return <thead {...props} className={cn(props.className)} />
}
export function TableBody(props: React.ComponentProps<'tbody'>) {
  return <tbody {...props} className={cn('[&_tr:last-child]:border-0', props.className)} />
}
export function TableRow({ className, ...props }: React.ComponentProps<'tr'>) {
  return <tr className={cn('border-b transition-colors duration-150 hover:bg-surface-2', className)} {...props} />
}
export function TableHead({ className, ...props }: React.ComponentProps<'th'>) {
  return (
    <th className={cn('h-9 px-2 text-left align-middle text-head font-medium whitespace-nowrap text-faint', className)} {...props} />
  )
}
/** In a phone card: `lead` is the card's title (the row's name), `label` names any other
 * cell (the column head is not shown there), `wide` gives a cell the card's full width. */
export function TableCell({
  className,
  label,
  wide,
  lead,
  ...props
}: React.ComponentProps<'td'> & {
  label?: string
  wide?: boolean
  lead?: boolean
}) {
  return (
    <td
      data-label={label || undefined}
      data-wide={wide || undefined}
      data-lead={lead || undefined}
      className={cn('px-2 py-2 align-middle whitespace-nowrap', className)}
      {...props}
    />
  )
}
