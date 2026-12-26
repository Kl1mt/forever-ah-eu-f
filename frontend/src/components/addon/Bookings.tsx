import { Problem, type Told } from '@/components/addon/parts'
import { Button } from '@/components/ui/button'
import { plural, problemOf, shortTime } from '@/lib/addonImport'
import { type AddonInbox, type AddonUndone, api } from '@/lib/api'
import { useAddonWrite } from '@/lib/queries'

type Booking = AddonInbox['bookings'][number]

export const bookingText = (b: Booking) => `${plural(b.entries, 'entry', 'entries')}, ${shortTime(b.at)}`

/** The last bookings; each can be taken back. */
export function Bookings({ inbox, onTold }: { inbox: AddonInbox; onTold: (told: Told) => void }) {
  return (
    <ul className="divide-y divide-line" data-testid="addon-bookings">
      {inbox.bookings.map((b) => (
        <li key={b.booking} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5">
          <span>{bookingText(b)}</span>
          <Undo booking={b} inbox={inbox} onTold={onTold} ask />
        </li>
      ))}
    </ul>
  )
}

/** `ask`: an older booking, on which others may rest. */
export function Undo({ booking, inbox, onTold, ask }: { booking: Booking; inbox: AddonInbox; onTold: (told: Told) => void; ask?: boolean }) {
  const undo = useAddonWrite((b: Booking) => api<AddonUndone>('/addon/undo', { method: 'POST', json: { booking: b.booking, at: b.at } }), {
    onSuccess: (_, b) => onTold({ text: `Taken back: ${plural(b.entries, 'entry is', 'entries are')} in the list again.` }),
  })
  return (
    <>
      <Button
        size="sm"
        variant="secondary"
        className="max-md:h-10"
        disabled={undo.isPending}
        aria-label={`Undo ${bookingText(booking)}`}
        onClick={() => {
          if (!ask || window.confirm(`Take back ${bookingText(booking)}? What you changed on these trades since is undone too.`)) undo.mutate(booking)
        }}
      >
        {undo.isPending ? 'Undoing…' : 'Undo'}
      </Button>
      {undo.isError && <Problem {...problemOf(undo.error, inbox)} className="basis-full" />}
    </>
  )
}
