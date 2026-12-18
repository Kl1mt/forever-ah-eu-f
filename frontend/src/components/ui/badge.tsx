import { cva, type VariantProps } from 'class-variance-authority'
import type * as React from 'react'
import { cn } from '@/lib/utils'

// Pill badges (states: fresh, stale, error) and chips (strategy, tier, z, regime); spec 09
// section 2a. Colour never stands alone: the text says what the colour means.
const badgeVariants = cva('inline-flex items-center gap-1.5 whitespace-nowrap font-medium', {
  variants: {
    variant: {
      default: 'bg-surface-3 text-muted',
      ok: 'bg-pos/12 text-pos',
      warn: 'bg-warn/13 text-warn',
      bad: 'bg-neg/13 text-neg',
      accent: 'bg-accent-soft text-accent-ink',
      outline: 'bg-surface-2 text-muted',
    },
    shape: {
      pill: 'h-[26px] rounded-full px-2.5 text-label',
      chip: 'h-[22px] rounded-sm px-2 text-xs',
    },
  },
  defaultVariants: { variant: 'default', shape: 'pill' },
})

export function Badge({
  className,
  variant,
  shape,
  ...props
}: React.ComponentProps<'span'> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ variant, shape }), className)} {...props} />
}

/** A chip: the small square-ish label for strategy, tier, z and regime. */
export function Chip({ className, variant, ...props }: React.ComponentProps<'span'> & Pick<VariantProps<typeof badgeVariants>, 'variant'>) {
  return <span className={cn(badgeVariants({ variant, shape: 'chip' }), className)} {...props} />
}
