import { CostField, Fold, Item, type List, useMore } from '@/components/addon/parts'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { type Choices, itemName, plural, sameText, stockLists } from '@/lib/addonImport'
import type { AddonStockAnswer, AddonStockRow } from '@/lib/api'
import { formatInt } from '@/lib/format'

type Do = AddonStockAnswer['do']

interface Props {
  rows: AddonStockRow[]
  list: List
  /** Null takes the answer back. */
  answer: (sku: number, what: Do | null, cost?: string) => void
}

/** Everything in "Not in the ledger" at once: after the first upload that can be a hundred items.
 * Costs that were typed stay. */
const addAll = (rows: AddonStockRow[], add: boolean) => (now: Choices): Choices => {
  const stock = { ...now.stock }
  for (const { sku_id } of rows) {
    if (add) stock[sku_id] ??= { do: 'add', cost: '' }
    else delete stock[sku_id]
  }
  return { ...now, stock }
}

/** Where the ledger and the game differ. Nothing is ticked beforehand: goods can be on their way. */
export function Stock({ list }: { list: List }) {
  const { inbox, choices, change } = list
  const { tooMany, unknown, open } = stockLists(inbox.stock)
  const added = unknown.filter((r) => choices.stock[r.sku_id]).length
  const answer: Props['answer'] = (sku, what, cost = '') =>
    change((now) => {
      const stock = { ...now.stock }
      if (what) stock[sku] = { do: what, cost }
      else delete stock[sku]
      return { ...now, stock }
    })
  return (
    <section data-testid="addon-stock">
      <div className="flex flex-wrap items-baseline gap-x-3 px-3 pt-5 pb-1 md:px-4">
        <h2 className="text-h2">Stock</h2>
        {inbox.stock_equal > 0 && <span className="text-table text-muted">{sameText(inbox.stock_equal)}</span>}
      </div>
      {tooMany.length > 0 && <TooMany rows={tooMany} list={list} answer={answer} />}
      {unknown.length > 0 && (
        <Fold level="h3" title="Not in the ledger" note={plural(unknown.length, 'item') + (added ? `, ${formatInt(added)} to add` : '')} start={!inbox.bookings.length}>
          <NotInLedger rows={unknown} list={list} answer={answer} />
        </Fold>
      )}
      {open.length > 0 && (
        <Fold level="h3" title="With open entries" note={plural(open.length, 'item')}>
          <Open rows={open} list={list} />
        </Fold>
      )}
    </section>
  )
}

/** The widths are those of all three lists, so that their numbers stand below each other. */
const Heads = ({ children }: { children?: React.ReactNode }) => (
  <TableHeader>
    <TableRow>
      <TableHead>Item</TableHead>
      <TableHead className="w-36 text-right max-xl:hidden">In the ledger</TableHead>
      <TableHead className="w-36 text-right max-xl:hidden">In the game</TableHead>
      {children}
    </TableRow>
  </TableHeader>
)

/** `max-md` as well: without it a phone card shows the cell (index.css). */
const NUMBER = 'tabular text-right text-muted max-md:hidden max-xl:hidden'

/** Where there is little room both numbers stand below the item, so that the answers stay in sight. */
const Numbers = ({ row, items }: { row: AddonStockRow; items: List['items'] }) => (
  <>
    <TableCell lead>
      <Item items={items} sku={row.sku_id} />
      <span className="block font-normal whitespace-normal text-muted xl:hidden">
        <span className="whitespace-nowrap">{formatInt(row.ledger)} in the ledger,</span>{' '}
        <span className="whitespace-nowrap">{formatInt(row.game)} in the game</span>
      </span>
    </TableCell>
    <TableCell className={NUMBER}>{formatInt(row.ledger)}</TableCell>
    <TableCell className={NUMBER}>{formatInt(row.game)}</TableCell>
  </>
)

function TooMany({ rows, list: { items, choices }, answer }: Props) {
  const [shown, more] = useMore(rows)
  return (
    <div className="px-3 pb-3 md:px-4" data-testid="stock-too-many">
      <h3 className="mt-3 text-sm font-semibold">Too many in the ledger</h3>
      <p className="mt-0.5 mb-2 text-table text-muted">
        Sent to another of your characters? Open the mailbox there first. Put into the bank right before you closed it? Open it once more. Played
        on another computer? Upload its file first.
      </p>
      <Table cards>
        <Heads>
          <TableHead className="w-32 text-right">Too many</TableHead>
          <TableHead className="w-60 md:pl-6">What happened?</TableHead>
        </Heads>
        <TableBody>
          {shown.map((r) => (
            <TableRow key={r.sku_id}>
              <Numbers row={r} items={items} />
              <TableCell label="Too many" className="tabular md:text-right">
                {formatInt(r.ledger - r.game)}
              </TableCell>
              <TableCell wide className="md:pl-6">
                <span className="flex gap-2" role="group" aria-label={`What happened to ${itemName(items, r.sku_id)}`}>
                  {(['used', 'lost'] as const).map((what) => {
                    const chosen = choices.stock[r.sku_id]?.do === what
                    return (
                      <Button
                        key={what}
                        size="sm"
                        variant="secondary"
                        aria-pressed={chosen}
                        onClick={() => answer(r.sku_id, chosen ? null : what)}
                        className="aria-pressed:bg-accent-soft aria-pressed:text-accent-ink max-md:h-10 max-md:flex-1 max-md:bg-surface-3"
                      >
                        {what === 'used' ? 'Used by me' : 'Lost'}
                      </Button>
                    )
                  })}
                </span>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {more}
    </div>
  )
}

function NotInLedger({ rows, list: { items, choices, change }, answer }: Props) {
  const [shown, more] = useMore(rows)
  const all = rows.every((r) => choices.stock[r.sku_id])
  return (
    <div data-testid="stock-unknown">
      <p className="mb-2 text-table text-muted">
        Goods from before the addon, or gathered ones. Add them with what one has cost you; empty means free. Taken out right before you closed the
        mailbox or the bank? Open it once more. Played on another computer? Upload its file first.
      </p>
      {rows.length > 1 && (
        <Button size="sm" variant="secondary" className="mb-2 max-md:h-10" onClick={() => change(addAll(rows, !all))}>
          {all ? 'Add none' : `Add all ${formatInt(rows.length)}`}
        </Button>
      )}
      <Table cards>
        <Heads>
          <TableHead className="w-32 text-right">More</TableHead>
          <TableHead className="w-24 md:pl-6">Add</TableHead>
          <TableHead className="w-36">Cost of one</TableHead>
        </Heads>
        <TableBody>
          {shown.map((r) => {
            const added = choices.stock[r.sku_id]
            const name = itemName(items, r.sku_id) ?? `item ${r.sku_id}`
            return (
              <TableRow key={r.sku_id}>
                <Numbers row={r} items={items} />
                <TableCell label="More" className="tabular md:text-right">
                  {formatInt(r.game - r.ledger)}
                </TableCell>
                <TableCell label="Add" className="md:pl-6">
                  <label className="flex cursor-pointer items-center max-md:min-h-10">
                    <Checkbox checked={added != null} onChange={() => answer(r.sku_id, added ? null : 'add')} aria-label={`Add ${name}`} />
                  </label>
                </TableCell>
                <TableCell wide>
                  {/* Whoever types a cost wants them added. */}
                  <CostField of={name} value={added?.cost ?? ''} onChange={(text) => answer(r.sku_id, 'add', text)} placeholder="e.g. 1g 50s" />
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
      {more}
    </div>
  )
}

/** Shown without a difference: what is still to be booked would change it. */
function Open({ rows, list }: Pick<Props, 'rows' | 'list'>) {
  const [shown, more] = useMore(rows)
  return (
    <div data-testid="stock-open">
      <p className="mb-2 text-table text-muted">Book their entries first. What still differs then is shown above.</p>
      <Table cards>
        <Heads />
        <TableBody>
          {shown.map((r) => (
            <TableRow key={r.sku_id}>
              <Numbers row={r} items={list.items} />
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {more}
    </div>
  )
}
