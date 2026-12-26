import { Item, Problem, type Told, useMore } from '@/components/addon/parts'
import { Button } from '@/components/ui/button'
import { canPutBack, itemName, KIND_WORD, plural, problemOf, REASON, shortTime } from '@/lib/addonImport'
import { type AddonInbox, type AddonNotBooked, type AddonUndone, api } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { useAddonWrite } from '@/lib/queries'

/** What is not in the list, and why. What the user left out or deleted can come back. */
export function NotBooked({ inbox, onTold }: { inbox: AddonInbox; onTold: (told: Told) => void }) {
  const { items, not_booked, not_booked_total: total } = inbox
  const [shown, more] = useMore(not_booked)
  const what = (n: AddonNotBooked) => itemName(items, n.sku_id) ?? n.name ?? 'An item without a name'
  const put = useAddonWrite((n: AddonNotBooked) => api<AddonUndone>('/addon/undo', { method: 'POST', json: { keys: [n.key] } }), {
    onSuccess: (_, n) => onTold({ text: `${what(n)} is in the list again.` }),
  })
  return (
    <div data-testid="addon-not-booked">
      {put.isError && <Problem {...problemOf(put.error, inbox)} />}
      <ul className="divide-y divide-line">
        {shown.map((n) => (
          <li key={n.key} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 py-2.5">
            <div className="min-w-0 flex-1 basis-60">
              <p className="flex flex-wrap items-center gap-x-3">
                {n.sku_id != null ? <Item items={items} sku={n.sku_id} /> : <span className="font-medium">{what(n)}</span>}
                <span className="text-table text-muted">
                  {plural(n.qty, 'unit')}, {KIND_WORD[n.kind]}, {shortTime(n.ts)}
                </span>
              </p>
              <p className="text-table text-muted">{REASON[n.reason]}</p>
            </div>
            {canPutBack(n.reason) && (
              <Button size="sm" variant="secondary" className="max-md:h-10" disabled={put.isPending} onClick={() => put.mutate(n)} aria-label={`Put back ${what(n)}`}>
                Put back
              </Button>
            )}
          </li>
        ))}
      </ul>
      {more}
      {total > not_booked.length && <p className="mt-2 text-table text-muted">These are the newest {formatInt(not_booked.length)}.</p>}
    </div>
  )
}
