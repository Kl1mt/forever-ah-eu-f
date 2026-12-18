import { SlidersHorizontal } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { usePhone } from '@/lib/phone'

/**
 * A page's filters (spec 09 section 2a): a row of controls on a desktop; on a phone one
 * "Filters" button with the number of filters set, which opens them in a sheet. The
 * controls are rendered once, so their ids and labels stay unique.
 */
export function FilterSheet({ active = 0, className, children }: { active?: number; className?: string; children: ReactNode }) {
  const phone = usePhone()
  const [open, setOpen] = useState(false)
  if (!phone) return <div className={className ?? 'flex flex-wrap items-end gap-3'}>{children}</div>
  return (
    <>
      <Button variant="outline" size="sm" className="mb-3 self-start" onClick={() => setOpen(true)} data-testid="filters-open" aria-haspopup="dialog">
        <SlidersHorizontal /> Filters
        {active > 0 && (
          <span
            className="tabular grid h-[18px] min-w-[18px] place-items-center rounded-full bg-accent px-1 text-[11px] font-semibold text-bg"
            data-testid="filters-count"
          >
            {active}
          </span>
        )}
      </Button>
      {open && (
        <Dialog title="Filters" onClose={() => setOpen(false)}>
          <div className="grid grid-cols-2 gap-3 [&>*]:min-w-0 [&_button[role=combobox]]:w-full" data-testid="filters-sheet">
            {children}
          </div>
          <Button className="mt-4 w-full" onClick={() => setOpen(false)}>
            Show results
          </Button>
        </Dialog>
      )}
    </>
  )
}
