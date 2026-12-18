import type * as React from 'react'
import { cn } from '@/lib/utils'

// Spec 09 section 2a: controls are `surface-2`, radius 10, no border; the focus ring is global.
export const fieldClass =
  'h-9 w-full rounded-md bg-surface-2 px-3 text-sm text-text placeholder:text-faint hover:bg-surface-3 focus:bg-surface-3 disabled:pointer-events-none disabled:opacity-50'

export function Input({ className, ...props }: React.ComponentProps<'input'>) {
  return <input className={cn(fieldClass, className)} {...props} />
}

export function Textarea({ className, ...props }: React.ComponentProps<'textarea'>) {
  return <textarea className={cn(fieldClass, 'h-auto min-h-20 py-2', className)} {...props} />
}

export function Label({ className, ...props }: React.ComponentProps<'label'>) {
  return <label className={cn('text-label leading-none font-medium text-muted', className)} {...props} />
}

/** A tick box in the accent (the action lists' "done" box; settings switches). */
export function Checkbox({ className, ...props }: Omit<React.ComponentProps<'input'>, 'type'>) {
  return (
    <input
      type="checkbox"
      className={cn(
        'relative grid size-5 shrink-0 cursor-pointer appearance-none place-items-center rounded-sm bg-surface-3 shadow-[inset_0_0_0_1.5px_var(--line)] hover:shadow-[inset_0_0_0_1.5px_var(--accent)]',
        'checked:bg-accent checked:shadow-none checked:after:mb-0.5 checked:after:h-[5px] checked:after:w-[9px] checked:after:-rotate-45 checked:after:border-b-2 checked:after:border-l-2 checked:after:border-bg checked:after:content-[""]',
        'disabled:pointer-events-none disabled:opacity-50',
        className,
      )}
      {...props}
    />
  )
}
