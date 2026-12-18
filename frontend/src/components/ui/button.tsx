import { cva, type VariantProps } from 'class-variance-authority'
import { Slot } from 'radix-ui'
import type * as React from 'react'
import { cn } from '@/lib/utils'

// Spec 09 section 2a: radius 10, no border; the primary button is the accent with `bg` text.
export const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-table font-medium transition-[background-color,color,transform] duration-150 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        default: 'bg-accent font-semibold text-bg hover:bg-accent-hover',
        secondary: 'bg-surface-2 text-text hover:bg-surface-3',
        outline: 'bg-surface-2 text-text hover:bg-surface-3',
        ghost: 'text-muted hover:bg-surface-2 hover:text-text',
        destructive: 'bg-neg/15 font-semibold text-neg hover:bg-neg/25',
      },
      size: {
        default: 'h-9 px-3.5',
        sm: 'h-8 px-3 text-label',
        icon: 'size-9',
      },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
)

export function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<'button'> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : 'button'
  return <Comp className={cn(buttonVariants({ variant, size, className }))} {...props} />
}
