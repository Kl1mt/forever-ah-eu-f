import type * as React from 'react'
import { InfoPopover } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

// Spec 09 section 2a: surfaces are separated by tone, not borders; radius 16; padding 24
// (16 on phones); no shadow.
export function Card({ className, ...props }: React.ComponentProps<'div'>) {
  return <div className={cn('rounded-xl bg-surface text-text', className)} {...props} />
}

export function CardHeader({ className, ...props }: React.ComponentProps<'div'>) {
  return <div className={cn('flex flex-col gap-1 px-4 pt-4 md:px-6 md:pt-6', className)} {...props} />
}

/** `info` moves the card's explanation into an "i" popover beside the title (spec 09
 * section 2a: no paragraph under a title); `infoTo` links its help article. */
export function CardTitle({ className, info, infoTo, children, ...props }: React.ComponentProps<'h3'> & { info?: React.ReactNode; infoTo?: string }) {
  if (!info) {
    return (
      <h3 className={cn('text-h2', className)} {...props}>
        {children}
      </h3>
    )
  }
  return (
    <h3 className={cn('flex items-center gap-2 text-h2', className)} {...props}>
      <span>{children}</span>
      <InfoPopover label={typeof children === 'string' ? `About ${children}` : 'About this card'} to={infoTo} className="font-normal tracking-normal">
        {info}
      </InfoPopover>
    </h3>
  )
}

export function CardDescription({ className, ...props }: React.ComponentProps<'p'>) {
  return <p className={cn('text-label text-muted', className)} {...props} />
}

export function CardContent({ className, ...props }: React.ComponentProps<'div'>) {
  return <div className={cn('p-4 md:p-6', className)} {...props} />
}
