import type * as React from 'react'
import { cn } from '@/lib/utils'

// A still placeholder: nothing loops (spec 09 section 2a, motion).
export function Skeleton({ className, ...props }: React.ComponentProps<'div'>) {
  return <div className={cn('rounded-md bg-surface-2', className)} {...props} />
}
