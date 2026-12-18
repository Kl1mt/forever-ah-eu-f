import { Tabs as T } from 'radix-ui'
import type * as React from 'react'
import { cn } from '@/lib/utils'

export const Tabs = T.Root
export const TabsContent = T.Content

/** The segmented control of spec 09 section 2a (range tabs, strategy tabs). */
export function TabsList({ className, ...props }: React.ComponentProps<typeof T.List>) {
  return <T.List className={cn('inline-flex max-w-full gap-0.5 overflow-x-auto rounded-md bg-surface-2 p-[3px] [scrollbar-width:none]', className)} {...props} />
}

export const segmentClass =
  'inline-flex h-7 items-center gap-1.5 rounded-[8px] px-3 text-[13px] font-medium whitespace-nowrap text-muted hover:text-text data-[state=active]:bg-surface-3 data-[state=active]:text-text aria-pressed:bg-surface-3 aria-pressed:text-text'

export function TabsTrigger({ className, ...props }: React.ComponentProps<typeof T.Trigger>) {
  return <T.Trigger className={cn(segmentClass, className)} {...props} />
}

/** The same control without panels: one value of a few (a chart's range, a grouping). */
export function Segmented<V extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: V
  onChange: (v: V) => void
  options: readonly { value: V; label: React.ReactNode }[]
  label: string
  className?: string
}) {
  return (
    <div role="group" aria-label={label} className={cn('inline-flex max-w-full gap-0.5 overflow-x-auto rounded-md bg-surface-2 p-[3px] [scrollbar-width:none]', className)}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)} className={segmentClass}>
          {o.label}
        </button>
      ))}
    </div>
  )
}
