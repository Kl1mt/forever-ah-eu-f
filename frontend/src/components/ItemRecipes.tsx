import { Link } from 'react-router'
import { GoldAmount } from '@/components/GoldAmount'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import type { ItemRecipeRow } from '@/lib/api'
import { paybackText } from '@/lib/crafting'
import { formatInt } from '@/lib/format'
import { useItemRecipes } from '@/lib/queries'

function RecipeTable({ rows, house, qty }: { rows: ItemRecipeRow[]; house: number; qty: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-xs text-muted-foreground">
          <tr>
            <th className="py-1 pr-3 text-left font-normal">Recipe</th>
            {qty && <th className="py-1 pr-3 text-right font-normal">Uses</th>}
            <th className="py-1 pr-3 text-right font-normal">Cost</th>
            <th className="py-1 pr-3 text-right font-normal">Profit per craft</th>
            <th className="py-1 text-right font-normal">Total profit</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.recipe_id} className="border-t border-border/50">
              <td className="py-1 pr-3">
                <Link to={`/crafting/${r.recipe_id}?house=${house}`} className="hover:underline">
                  {r.name}
                </Link>{' '}
                <span className="text-xs text-muted-foreground">{r.profession}</span>
                {r.flags?.includes('no_market') && (
                  <Badge variant="outline" className="ml-1">
                    no market
                  </Badge>
                )}
              </td>
              {qty && <td className="tabular py-1 pr-3 text-right">{r.qty != null ? formatInt(r.qty) : '–'}</td>}
              <td className="py-1 pr-3 text-right">
                <GoldAmount copper={r.cost_one} />
              </td>
              <td className="py-1 pr-3 text-right">
                <GoldAmount copper={r.profit_one} signed />
              </td>
              <td className="py-1 text-right">
                <GoldAmount copper={r.profit_total} signed />
                {r.best_qty ? <span className="text-xs text-muted-foreground"> ({formatInt(r.best_qty)}×)</span> : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const LIMIT = 15

/** Item page (P09): the recipes that make the item and those that use it, with their
 * numbers on the house; for a recipe item, what it teaches and its payback. */
export function ItemRecipes({ itemId, house }: { itemId: number; house: number }) {
  const q = useItemRecipes(itemId, house)
  if (q.isPending) return <Skeleton className="h-24" />
  if (q.isError || !q.data) return null
  const { made_by, used_in, teaches } = q.data
  if (!made_by.length && !used_in.length && !teaches.length) {
    return <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">No recipe makes or uses this item.</p>
  }
  return (
    <Card data-testid="item-recipes">
      <CardHeader>
        <CardTitle>Crafting</CardTitle>
        <CardDescription>Per-craft numbers on this house at today’s prices.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {teaches.map((t) => (
          <p key={t.recipe_id} className="text-sm">
            Teaches{' '}
            <Link to={`/crafting/${t.recipe_id}?house=${house}`} className="underline">
              {t.name}
            </Link>{' '}
            ({t.profession}).{' '}
            {t.min_price != null ? (
              <>
                Listed at <GoldAmount copper={t.min_price} />, it pays for itself after {paybackText(t.crafts_to_pay_back)}
                {t.profit_one != null && t.profit_one > 0 && (
                  <>
                    {' '}
                    at <GoldAmount copper={t.profit_one} signed /> per craft
                  </>
                )}
                .
              </>
            ) : (
              'Not listed on this house.'
            )}
          </p>
        ))}
        {made_by.length > 0 && (
          <div>
            <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Made by</h4>
            <RecipeTable rows={made_by} house={house} qty={false} />
          </div>
        )}
        {used_in.length > 0 && (
          <div>
            <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Used in {used_in.length > LIMIT ? `(best ${LIMIT} of ${formatInt(used_in.length)})` : ''}
            </h4>
            <RecipeTable rows={used_in.slice(0, LIMIT)} house={house} qty />
          </div>
        )}
      </CardContent>
    </Card>
  )
}
