import { X } from 'lucide-react'
import { Dialog as D } from 'radix-ui'
import type * as React from 'react'
import { useState } from 'react'
import { cn } from '@/lib/utils'

/** A centred dialog over a dimmed page (a sheet from the bottom on phones). Escape, the X
 * or a click outside closes it; focus is trapped and returns to the opener. */
export function Dialog({
  title,
  description,
  open = true,
  onClose,
  children,
  className,
}: {
  title: string
  description?: React.ReactNode
  open?: boolean
  onClose: () => void
  children: React.ReactNode
  className?: string
}) {
  // Radix gives the focus back to a trigger of its own. Here the page opens the dialog by drawing it.
  const [opener] = useState(() => document.activeElement)
  return (
    <D.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-50 grid items-end justify-items-center overflow-auto bg-scrim md:items-center md:p-4">
          <D.Content
            onCloseAutoFocus={(e) => {
              e.preventDefault()
              if (opener instanceof HTMLElement) opener.focus({ preventScroll: true })
            }}
            className={cn(
              'w-full max-w-lg rounded-t-xl bg-surface p-4 shadow-overlay outline-none motion-safe:animate-pop md:rounded-xl md:p-6',
              className,
            )}
          >
            <div className="mb-4 flex items-start justify-between gap-3">
              <div className="min-w-0">
                <D.Title className="text-h2">{title}</D.Title>
                {description ? (
                  <D.Description className="mt-1 text-label text-muted">{description}</D.Description>
                ) : (
                  <D.Description className="sr-only">{title}</D.Description>
                )}
              </div>
              <D.Close
                aria-label="Close"
                className="-mt-1 -mr-1 grid size-8 shrink-0 place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
              >
                <X className="size-4" />
              </D.Close>
            </div>
            {children}
          </D.Content>
        </D.Overlay>
      </D.Portal>
    </D.Root>
  )
}
