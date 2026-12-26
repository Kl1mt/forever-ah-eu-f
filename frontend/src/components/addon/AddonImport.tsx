import { AlertTriangle, CircleCheck } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Characters, DeleteData, lastSeen } from '@/components/addon/Characters'
import { Undo } from '@/components/addon/Bookings'
import { GetAddon } from '@/components/addon/GetAddon'
import { ImportList } from '@/components/addon/ImportList'
import { Fold, land, type Told } from '@/components/addon/parts'
import { SavedFile } from '@/components/addon/SavedFile'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { hasWork, isOlder, missingText, plural, problemOf, shortTime } from '@/lib/addonImport'
import type { AddonInbox } from '@/lib/api'
import { useAddonInbox } from '@/lib/queries'

/** The tab "Addon": the file, and the list the server makes of it. */
export function AddonImport() {
  const inbox = useAddonInbox()
  const [told, setTold] = useState<Told | null>(null)
  const status = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (told) land(status.current)
  }, [told])
  // After a failure the old list is no longer the one the server has.
  const d = inbox.isError ? undefined : inbox.data
  const started = d?.addon_ts != null
  return (
    <div
      // Whoever goes on with Tab must not land under the header or the bar at the bottom.
      className="flex flex-col gap-5 [&_:is(a,button,input)]:scroll-mt-20 [&_:is(a,button,input)]:scroll-mb-28 max-md:[&_:is(a,button,input)]:scroll-mb-48"
      data-testid="addon-import"
    >
      <Card className="p-1 md:p-2">
        {d && !started && (
          <div className="px-3 pt-4 pb-2 md:px-4">
            <h2 className="mb-3 text-h2">How to get the addon</h2>
            <GetAddon />
          </div>
        )}
        <SavedFile main={!d || !hasWork(d)} onStart={() => setTold(null)} />
        {d && d.characters.length > 0 && (
          <Fold level="h3" title="Characters" note={seen(d)}>
            <Characters inbox={d} />
            <DeleteData onTold={setTold} />
          </Fold>
        )}
        {started && (
          <Fold level="h3" title="How to get the addon">
            <GetAddon />
          </Fold>
        )}
      </Card>
      <div ref={status} role="status" tabIndex={-1} className="scroll-mt-20 empty:hidden" data-testid="addon-told">
        {told && <Done told={told} inbox={d} onTold={setTold} />}
      </div>
      {inbox.isError ? (
        <Card role="alert" className="p-4 md:p-6" data-testid="addon-failed">
          <h2 className="text-h2">The list cannot be loaded</h2>
          <p className="mt-1 text-sm text-muted">{problemOf(inbox.error).text}</p>
          <Button variant="secondary" className="mt-4 max-md:h-11" disabled={inbox.isFetching} onClick={() => void inbox.refetch()}>
            {inbox.isFetching ? 'Loading…' : 'Try again'}
          </Button>
          <DeleteData onTold={setTold} />
        </Card>
      ) : !d ? (
        <Skeleton className="h-96 rounded-xl" aria-label="Loading" />
      ) : (
        started && (
          <>
            <Gaps inbox={d} />
            <ImportList inbox={d} onTold={setTold} />
          </>
        )
      )}
    </div>
  )
}

/** `Testalda Beispiel, last seen 28 Dec 22:14`. */
function seen({ characters }: AddonInbox): string {
  const last = lastSeen(characters)
  return [characters.length === 1 ? characters[0].name : plural(characters.length, 'character'), last && `last seen ${shortTime(last)}`].filter(Boolean).join(', ')
}

/** What the list cannot know: notes that are missing, and a newer version of the addon. */
function Gaps({ inbox: { missing, complete_from, version } }: { inbox: AddonInbox }) {
  const old = version.yours && version.offered && isOlder(version.yours, version.offered)
  if (!missing.length && !complete_from && !old) return null
  return (
    <div className="flex gap-2.5 rounded-lg bg-warn/13 px-4 py-3 text-sm text-warn" data-testid="addon-gaps">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="flex flex-col gap-1">
        {missing.map((gap) => (
          <p key={gap.from}>{missingText(gap)}</p>
        ))}
        {complete_from && <p>Notes from before {shortTime(complete_from)} were dropped, because there were too many.</p>}
        {old && (
          <p>
            Your addon has version {version.yours}, and {version.offered} is there.{' '}
            <a href="/api/addon/download" download className="font-medium text-accent-ink hover:underline">
              Get the addon
            </a>
          </p>
        )}
      </div>
    </div>
  )
}

/** What has just been done, with the way back. */
function Done({ told, inbox, onTold }: { told: Told; inbox: AddonInbox | undefined; onTold: (told: Told) => void }) {
  const booking = inbox?.bookings.find((b) => b.booking === told.booking)
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-pos/12 px-4 py-3 text-sm">
      <CircleCheck className="size-4 shrink-0 text-pos" aria-hidden />
      <p className="min-w-0 flex-1 basis-44">
        {told.text}
        {told.stock && (
          <>
            {' '}
            {told.booking != null ? 'Stock corrections stay when you undo: delete' : 'Delete'} them in the{' '}
            <Link to="/inventory" className="font-medium text-accent-ink hover:underline">
              ledger on Inventory
            </Link>{' '}
            if they are wrong.
          </>
        )}
      </p>
      {inbox && booking && <Undo booking={booking} inbox={inbox} onTold={onTold} />}
    </div>
  )
}
