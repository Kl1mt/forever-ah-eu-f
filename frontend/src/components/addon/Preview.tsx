import { Item, type Items, useMore } from '@/components/addon/parts'
import { GoldAmount } from '@/components/GoldAmount'
import { Chip } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { plural, shortTime } from '@/lib/addonImport'
import { type AddonPreview, type AddonTradeRef, HOUSE_NAMES, SIDE_LABEL } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { cn } from '@/lib/utils'

type Row = AddonPreview['rows'][number]

/** Why there is a trade that no entry names. */
const WHY: Record<NonNullable<Row['why']>, string> = {
  move: 'moved to where it is needed',
  merchant: 'bought at a vendor',
  vendor: 'bought at a vendor',
  unknown: 'no purchase known',
  stock: 'stock',
}

const house = (id: number) => HOUSE_NAMES[id] ?? String(id)

/** The answer to "Check": all that a booking would write now. `old`: the user has changed something since. */
export function Preview({ preview: { rows, changed, deleted, items }, old, ref }: { preview: AddonPreview; old: boolean; ref: React.Ref<HTMLHeadingElement> }) {
  const [shown, more] = useMore(rows)
  const counts = [
    rows.length && plural(rows.length, 'new trade'),
    changed.length && `${plural(changed.length, 'trade')} ${changed.length === 1 ? 'changes' : 'change'}`,
    deleted.length && `${plural(deleted.length, 'trade')} ${deleted.length === 1 ? 'goes' : 'go'}`,
  ].filter(Boolean)
  return (
    <Card data-testid="addon-preview" className="px-4 py-5 md:px-6">
      <div className="flex flex-wrap items-baseline gap-x-3">
        <h2 ref={ref} tabIndex={-1} className="scroll-mt-20 text-h2">
          What goes into your ledger
        </h2>
        <span className={cn('text-table', old ? 'text-warn' : 'text-muted')}>
          {old ? 'You have changed something since. Check again.' : counts.join(', ') || 'No trade.'}
        </span>
      </div>
      <div className={cn('mt-2 flex flex-col gap-5 empty:hidden', old && 'opacity-60')}>
        {rows.length > 0 && (
          <div>
            <ul className="divide-y divide-line">
              {shown.map((r, i) => (
                <New key={i} row={r} items={items} />
              ))}
            </ul>
            {more}
          </div>
        )}
        {changed.length + deleted.length > 0 && (
          <div data-testid="preview-changed">
            <h3 className="mb-1 text-sm font-semibold">Trades you have already</h3>
            <ul className="divide-y divide-line">
              {changed.map(({ before, after }) => (
                <Mine key={before.trade_id} items={items} before={before} after={after} />
              ))}
              {deleted.map((t) => (
                <Mine key={t.trade_id} items={items} before={t} />
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  )
}

/** One line each: a booking of a month has thousands. Where there is little room, what it is stands below the item. */
function New({ row: r, items }: { row: Row; items: Items }) {
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 py-1.5 text-table xl:grid-cols-[30%_minmax(0,1fr)_80px_120px]">
      <Item items={items} sku={r.sku_id} />
      <span className="flex flex-wrap items-center gap-x-2 text-muted max-xl:row-start-2">
        <span>
          <span className="text-text">{SIDE_LABEL[r.side]}</span>, {r.to_house != null ? `${house(r.house_id)} to ${house(r.to_house)}` : house(r.house_id)}, {shortTime(r.ts)}
        </span>
        {r.why && <Chip>{WHY[r.why]}</Chip>}
      </span>
      <span className="tabular text-right text-muted max-xl:col-start-2 max-xl:row-start-2">{plural(r.qty, 'unit')}</span>
      <GoldAmount copper={r.total} className="text-right font-medium" />
    </li>
  )
}

/** A trade of the ledger before and after; without `after` it goes. What was logged by hand often has
 * the right numbers, and gets the game's time only. */
function Mine({ items, before, after }: { items: Items; before: AddonTradeRef; after?: AddonTradeRef }) {
  const numbers = (t: AddonTradeRef) =>
    t.side === 'move' ? (
      plural(t.qty, 'unit')
    ) : (
      <>
        {formatInt(t.qty)} for <GoldAmount copper={t.total} />
      </>
    )
  const now = (t: AddonTradeRef) => {
    if (t.qty !== before.qty || t.total !== before.total) return <>now {numbers(t)}</>
    return shortTime(t.ts) === shortTime(before.ts) ? 'the numbers stay' : `now ${shortTime(t.ts)}`
  }
  return (
    <li className="grid items-center gap-x-4 gap-y-0.5 py-1.5 text-table xl:grid-cols-[30%_minmax(0,1fr)_auto]">
      <Item items={items} sku={before.sku_id} />
      <span className="text-muted">
        <span className="text-text">{SIDE_LABEL[before.side]}</span>, {house(before.house_id)}, {shortTime(before.ts)}
      </span>
      <span className="tabular text-muted xl:text-right">
        {numbers(before)}, {after ? now(after) : <span className="text-warn">it goes</span>}
      </span>
    </li>
  )
}
