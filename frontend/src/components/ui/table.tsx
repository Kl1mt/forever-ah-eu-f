import type * as React from 'react'
import { cn } from '@/lib/utils'

// Spec 09 section 2a: rows separated by `line` inside a card, column heads 11.5 px `faint`,
// cells 13.5 px.
export function Table({ className, ...props }: React.ComponentProps<'table'>) {
  return (
    <div className="relative w-full overflow-x-auto">
      <table className={cn('w-full caption-bottom text-table', className)} {...props} />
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
    <th className={cn('h-9 px-2.5 text-left align-middle text-head font-medium whitespace-nowrap text-faint', className)} {...props} />
  )
}
export function TableCell({ className, ...props }: React.ComponentProps<'td'>) {
  return <td className={cn('px-2.5 py-2 align-middle whitespace-nowrap', className)} {...props} />
}
