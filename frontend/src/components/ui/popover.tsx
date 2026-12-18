import { Popover as P } from 'radix-ui'
import type * as React from 'react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'

export const Popover = P.Root
export const PopoverTrigger = P.Trigger
export const PopoverAnchor = P.Anchor
export const PopoverClose = P.Close

/** The one overlay look: `surface-3`, radius 12, the overlay shadow (spec 09 section 2a). */
export const overlayClass = 'z-50 rounded-lg bg-surface-3 text-text shadow-overlay outline-none motion-safe:animate-pop'

export function PopoverContent({ className, sideOffset = 6, collisionPadding = 8, ...props }: React.ComponentProps<typeof P.Content>) {
  return (
    <P.Portal>
      <P.Content
        sideOffset={sideOffset}
        collisionPadding={collisionPadding}
        className={cn(overlayClass, 'w-80 max-w-[calc(100vw-16px)] p-3.5 text-label leading-relaxed', className)}
        {...props}
      />
    </P.Portal>
  )
}

/** The "i" that replaces a paragraph under a title: a short explanation in a popover,
 * with a link to the help article (`to`). Rows that expand on click do not see the click. */
export function InfoPopover({
  label,
  to,
  linkText = 'More in the help',
  children,
  className,
}: {
  /** What the popover explains, for screen readers ("About fair value"). */
  label: string
  to?: string
  linkText?: string
  children: React.ReactNode
  className?: string
}) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={label}
          onClick={(e) => e.stopPropagation()}
          className={cn(
            'inline-grid size-4 shrink-0 cursor-help place-items-center rounded-full bg-surface-3 text-[10px] leading-none font-semibold text-muted hover:bg-accent-soft hover:text-text',
            className,
          )}
        >
          i
        </button>
      </PopoverTrigger>
      <PopoverContent side="top" onClick={(e) => e.stopPropagation()}>
        <div className="space-y-2 text-muted [&_b]:font-medium [&_b]:text-text">{children}</div>
        {to && (
          <Link to={to} className="mt-2 inline-block font-medium text-accent-ink hover:underline">
            {linkText}
          </Link>
        )}
      </PopoverContent>
    </Popover>
  )
}
