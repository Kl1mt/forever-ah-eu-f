import { CostField, Item, type List } from '@/components/addon/parts'
import { costKey, itemName, plural } from '@/lib/addonImport'
import { type AddonUnknown, HOUSE_NAMES } from '@/lib/api'

/** Units that were sold or used and that the ledger never bought. Without a cost their whole price is
 * profit, so the user may type one. */
export function Unknown({ unknown, items, choices, change }: { unknown: AddonUnknown[] } & Pick<List, 'items' | 'choices' | 'change'>) {
  return (
    <section data-testid="addon-unknown">
      <div className="px-3 pt-6 pb-1.5 md:px-4">
        <h2 className="text-h2">No purchase known</h2>
        <p className="mt-1 text-table text-muted">
          You sold or used these, but never bought them here. Type what one has cost you, e.g. 20s or 1g 50s. Leave the field empty for loot.
        </p>
      </div>
      <ul>
        {unknown.map((u) => {
          const key = costKey(u)
          return (
            <li key={key} className="flex min-h-12 flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2 md:px-4 md:pr-15">
              <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3">
                <Item items={items} sku={u.sku_id} />
                <span className="text-table text-muted">
                  {u.qty > 0 ? plural(u.qty, 'unit') : 'none missing now'} · {HOUSE_NAMES[u.house_id] ?? u.house_id}
                </span>
              </div>
              <CostField
                of={itemName(items, u.sku_id) ?? `item ${u.sku_id}`}
                value={choices.costs[key] ?? ''}
                onChange={(text) => change((now) => ({ ...now, costs: { ...now.costs, [key]: text } }))}
              />
            </li>
          )
        })}
      </ul>
    </section>
  )
}
