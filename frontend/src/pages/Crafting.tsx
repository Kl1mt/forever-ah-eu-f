import type { ColumnDef } from '@tanstack/react-table'
import { Clock } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { Estimated } from '@/components/Confidence'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge } from '@/components/ui/badge'
import { Input, Label, NativeSelect } from '@/components/ui/input'
import type { CraftingRow } from '@/lib/api'
import { formatCooldown } from '@/lib/crafting'
import { formatRate } from '@/lib/format'
import { flagLabel, houseName } from '@/lib/opportunities'
import { useCrafting } from '@/lib/queries'

const NARROW = typeof window !== 'undefined' && window.matchMedia('(max-width: 640px)').matches

/** Flags worth a badge in the table; the rest show on the recipe page. */
const TABLE_FLAGS = new Set(['no_market', 'incomplete', 'cooldown', 'cap_below_one_craft'])
const FLAG_SHORT: Record<string, string> = {
  no_market: 'no market',
  incomplete: 'incomplete',
  cooldown: 'cooldown',
  cap_below_one_craft: 'floods market',
}

function recipeLink(r: CraftingRow, house: string) {
  return `/crafting/${r.recipe_id}${house ? `?house=${house}` : ''}`
}

function columns(house: string): ColumnDef<CraftingRow, unknown>[] {
  return [
    {
      id: 'recipe',
      accessorKey: 'recipe',
      header: 'Recipe',
      enableHiding: false,
      cell: ({ row: { original: r } }) => (
        <div className="flex flex-col gap-0.5">
          <Link to={recipeLink(r, house)} className="font-medium hover:underline">
            {r.recipe}
          </Link>
          {r.sku_id != null && r.name && (
            <ItemLink skuId={r.sku_id} name={r.name} quality={r.quality} icon={r.icon} className="max-w-64 text-xs" />
          )}
        </div>
      ),
    },
    { id: 'profession', accessorKey: 'profession', header: 'Profession' },
    {
      id: 'cost_one',
      accessorKey: 'cost_one',
      header: 'Cost',
      meta: { numeric: true, label: 'Cost of one craft' },
      sortUndefined: 'last',
      cell: ({ row }) => <GoldAmount copper={row.original.cost_one} />,
    },
    {
      id: 'sell_price',
      accessorKey: 'sell_price',
      header: 'Sells for',
      meta: { numeric: true },
      sortUndefined: 'last',
      cell: ({ row }) => <GoldAmount copper={row.original.sell_price} />,
    },
    {
      id: 'profit_one',
      accessorKey: 'profit_one',
      header: 'Profit per craft',
      meta: { numeric: true },
      sortUndefined: 'last',
      cell: ({ row }) => <GoldAmount copper={row.original.profit_one} signed />,
    },
    { id: 'best_qty', accessorKey: 'best_qty', header: 'Crafts', meta: { numeric: true, label: 'Best quantity' } },
    {
      id: 'profit_total',
      accessorKey: 'profit_total',
      header: 'Total profit',
      meta: { numeric: true },
      sortUndefined: 'last',
      cell: ({ row }) => <GoldAmount copper={row.original.profit_total} signed />,
    },
    {
      id: 'sold_per_day',
      accessorKey: 'sold_per_day',
      header: 'Sold/day',
      meta: { numeric: true, label: 'Product sold per day' },
      sortUndefined: 'last',
      cell: ({ row: { original: r } }) =>
        r.sold_per_day == null ? (
          '–'
        ) : (
          <span className="whitespace-nowrap">
            {formatRate(r.sold_per_day)}
            <Estimated />
          </span>
        ),
    },
    {
      id: 'flags',
      header: 'Flags',
      enableSorting: false,
      cell: ({ row: { original: r } }) => (
        <div className="flex flex-wrap gap-1">
          {(r.flags ?? [])
            .filter((f) => TABLE_FLAGS.has(f))
            .map((f) => (
              <Badge key={f} variant="outline" title={f === 'cooldown' ? `Cooldown ${formatCooldown(r.cooldown_s)}` : flagLabel(f)}>
                {f === 'cooldown' && <Clock className="size-3" />}
                {FLAG_SHORT[f] ?? f}
              </Badge>
            ))}
        </div>
      ),
    },
  ]
}

const NARROW_HIDDEN = { profession: true, cost_one: true, sell_price: true, sold_per_day: true, flags: true }

export function CraftingPage() {
  const [params, setParams] = useSearchParams()
  const get = (k: string) => params.get(k) ?? ''
  const house = get('house')
  const profession = get('profession')
  const mine = get('mine') === 'true'
  const profitable = get('profitable') === 'true'
  const minSold = get('min_sold')
  const q = get('q')

  const apiParams = new URLSearchParams()
  for (const k of ['house', 'profession', 'min_sold', 'q']) if (get(k)) apiParams.set(k, get(k))
  if (mine) apiParams.set('mine', 'true')
  if (profitable) apiParams.set('profitable', 'true')
  const data = useCrafting(apiParams.toString())

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v)
      else next.delete(k)
    }
    setParams(next, { replace: true })
  }

  const d = data.data
  const professions = (d?.professions ?? []).filter((p) => p.recipes > 0)
  const noMine = d != null && d.mine.length === 0

  return (
    <div>
      <PageHeader title="Crafting">{d && <SnapshotAge ts={d.snapshot} label={houseName(d.house)} />}</PageHeader>
      <p className="mb-3 text-sm text-muted-foreground">
        Every recipe priced from the current books and vendor prices of {d ? <b className="text-foreground">{houseName(d.house)}</b> : 'your home house'}:
        what one craft costs, what the product sells for after the cut, deposit and expected unsold listings, and how many crafts still add profit
        without flooding the market. Recalculated after each snapshot.
      </p>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <Label htmlFor="craft-prof">Profession</Label>
          <NativeSelect id="craft-prof" value={profession} onChange={(e) => update({ profession: e.target.value })}>
            <option value="">All</option>
            {professions.map((p) => (
              <option key={p.profession_id} value={p.profession_id}>
                {p.name} ({p.recipes})
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="craft-min-sold">Sold per day</Label>
          <NativeSelect id="craft-min-sold" value={minSold} onChange={(e) => update({ min_sold: e.target.value })}>
            <option value="">Any</option>
            <option value="1">1 or more</option>
            <option value="5">5 or more</option>
            <option value="20">20 or more</option>
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="craft-q">Search</Label>
          <Input id="craft-q" value={q} onChange={(e) => update({ q: e.target.value })} placeholder="Recipe or product…" className="h-9 w-52" />
        </div>
        <label className="flex h-9 items-center gap-2 text-sm">
          <input type="checkbox" checked={mine} onChange={(e) => update({ mine: e.target.checked ? 'true' : '' })} />
          My professions
        </label>
        <label className="flex h-9 items-center gap-2 text-sm">
          <input type="checkbox" checked={profitable} onChange={(e) => update({ profitable: e.target.checked ? 'true' : '' })} />
          Profitable only
        </label>
      </div>
      {mine && noMine && (
        <p className="mb-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">
          No professions set yet: add your characters and their professions in{' '}
          <Link to="/settings" className="underline">
            Settings
          </Link>
          .
        </p>
      )}
      {data.isError ? (
        <p className="text-sm text-destructive">Could not load recipes: {String(data.error.message)}</p>
      ) : (
        <DataTable
          columns={columns(house)}
          data={d?.rows ?? []}
          pageSize={50}
          showFilter={false}
          getRowId={(r) => String(r.recipe_id)}
          initialHidden={NARROW ? NARROW_HIDDEN : {}}
          empty={
            data.isPending
              ? 'Loading…'
              : d?.computed_at == null
                ? 'No recipe has been calculated yet: the crafting job runs after the next snapshot of the home house (recipes load with `fah recipes load`).'
                : 'No recipe matches these filters.'
          }
        />
      )}
      <p className="mt-2 text-xs text-muted-foreground">
        Sorted by total profit. Profit per craft is the long-run average of one craft; total profit is for the number of crafts shown, with every
        reagent bought at today’s prices. Prices are limits: buy only at or below them.
      </p>
    </div>
  )
}
