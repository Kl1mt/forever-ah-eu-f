import { OthersBadge } from '@/components/OpportunityPlan'
import type { ColumnDef } from '@tanstack/react-table'
import { Clock } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { Estimated } from '@/components/Confidence'
import { FilterSheet } from '@/components/FilterSheet'
import { Card } from '@/components/ui/card'
import { InfoPopover } from '@/components/ui/popover'
import { PHONE } from '@/lib/phone'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { ReadinessNote } from '@/components/Readiness'
import { SnapshotAge } from '@/components/SnapshotAge'
import { SourcingSwitches } from '@/components/SourcingSwitches'
import { Badge } from '@/components/ui/badge'
import { Checkbox, Input, Label } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import type { CraftingRow } from '@/lib/api'
import { cooldownTitle, skillText } from '@/lib/crafting'
import { formatRate } from '@/lib/format'
import { useDebounced } from '@/lib/hooks'
import { flagLabel, houseName } from '@/lib/opportunities'
import { useCrafting } from '@/lib/queries'

/** Flags worth a badge in the table; the rest show on the recipe page. */
const TABLE_FLAGS = new Set(['no_market', 'incomplete', 'cooldown', 'vendor_sold', 'cap_below_one_craft'])
const FLAG_SHORT: Record<string, string> = {
  no_market: 'no market',
  incomplete: 'incomplete',
  cooldown: 'cooldown',
  vendor_sold: 'vendors sell it',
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
          {!!r.others && (
            <span>
              <OthersBadge n={r.others} />
            </span>
          )}
        </div>
      ),
    },
    {
      id: 'profession',
      accessorKey: 'profession',
      header: 'Profession',
      cell: ({ row }) => {
        const r = row.original
        const skill = skillText(r.required_skill, r.able)
        return (
          <div className="flex flex-col">
            <span>{r.profession}</span>
            {skill && <span className={r.able === false ? 'text-xs text-neg' : 'text-xs text-muted'}>{skill}</span>}
          </div>
        )
      },
    },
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
    {
      id: 'best_qty',
      accessorKey: 'best_qty',
      header: 'Crafts',
      meta: { numeric: true, label: 'Best quantity' },
    },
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
      id: 'today_price',
      accessorKey: 'today_price',
      header: 'Lowest listed −1c',
      meta: {
        numeric: true,
        label: 'Today: list at (lowest listing minus 1c)',
      },
      sortUndefined: 'last',
      cell: ({ row }) => <GoldAmount copper={row.original.today_price} />,
    },
    {
      id: 'today_revenue',
      accessorKey: 'today_revenue',
      header: 'Revenue per craft',
      meta: { numeric: true, label: 'Today: revenue per craft after the cut' },
      sortUndefined: 'last',
      cell: ({ row }) => <GoldAmount copper={row.original.today_revenue} />,
    },
    {
      id: 'today_profit',
      accessorKey: 'today_profit',
      header: 'Profit per craft (today)',
      meta: { numeric: true, label: 'Today: profit per craft' },
      sortUndefined: 'last',
      cell: ({ row }) => <GoldAmount copper={row.original.today_profit} signed />,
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
              <Badge key={f} variant="outline" title={f === 'cooldown' ? cooldownTitle(r) : flagLabel(f)}>
                {f === 'cooldown' && <Clock className="size-3" />}
                {FLAG_SHORT[f] ?? f}
              </Badge>
            ))}
        </div>
      ),
    },
  ]
}

const NARROW_HIDDEN = {
  profession: true,
  cost_one: true,
  sell_price: true,
  sold_per_day: true,
  flags: true,
  today_revenue: true,
}
/** The history-based columns and today's columns are shown one set at a time. */
const FAIR_ONLY = {
  sell_price: true,
  profit_one: true,
  best_qty: true,
  profit_total: true,
}
const TODAY_ONLY = {
  today_price: true,
  today_revenue: true,
  today_profit: true,
}

function hiddenFor(today: boolean): Record<string, boolean> {
  const base = today ? FAIR_ONLY : TODAY_ONLY
  return PHONE ? { ...NARROW_HIDDEN, ...base, ...(today ? { today_price: false } : {}) } : base
}

export function CraftingPage() {
  const [params, setParams] = useSearchParams()
  const get = (k: string) => params.get(k) ?? ''
  const house = get('house')
  const profession = get('profession')
  const mine = get('mine') === 'true'
  const profitable = get('profitable') === 'true'
  const minSold = get('min_sold')
  const q = get('q')
  const today = get('basis') === 'today'

  // The field and the URL follow every key press; the request waits until the typing
  // pauses (each answer is the whole recipe list).
  const qAsked = useDebounced(q, 300)
  const apiParams = new URLSearchParams()
  for (const k of ['house', 'profession', 'min_sold', 'basis']) if (get(k)) apiParams.set(k, get(k))
  if (qAsked) apiParams.set('q', qAsked)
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
  // No recipe has a history-based price yet: the product statistics need days of data.
  const noHistory = d != null && d.computed_at != null && !d.rows.some((r) => r.sell_price != null)

  return (
    <div>
      <PageHeader title="Crafting">{d && <SnapshotAge ts={d.snapshot} label={houseName(d.house)} />}</PageHeader>
      {noHistory && !today && (
        <div className="mb-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn" data-testid="no-history">
          <p>
            No product has a fair value yet, so recipes show cost only (“no market”). Switch <b>Prices from</b> to <b>today’s lowest listing</b>{' '}
            for an estimate at the current prices.
          </p>
          <ReadinessNote house={d?.house} className="mt-1 text-warn" />
        </div>
      )}
      {today && (
        <p className="mb-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn" data-testid="today-note">
          Estimate at today’s lowest listing, minus 1c, after the cut. It uses no history: nothing says whether that price is normal, how fast the
          product sells or how many to make, and it ignores deposits lost on unsold listings. A guide for a single craft, not a recommendation.
        </p>
      )}
      <SourcingSwitches />
      <FilterSheet active={[today, profession, minSold, q, mine, profitable].filter(Boolean).length} className="mb-3 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <Label htmlFor="craft-basis">Prices from</Label>
          <Select id="craft-basis" value={today ? 'today' : ''} onChange={(e) => update({ basis: e.target.value })}>
            <option value="">History (fair value)</option>
            <option value="today">Today’s lowest listing</option>
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="craft-prof">Profession</Label>
          <Select id="craft-prof" value={profession} onChange={(e) => update({ profession: e.target.value })}>
            <option value="">All</option>
            {professions.map((p) => (
              <option key={p.profession_id} value={p.profession_id}>
                {p.name} ({p.recipes})
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="craft-min-sold">Sold per day</Label>
          <Select id="craft-min-sold" value={minSold} onChange={(e) => update({ min_sold: e.target.value })}>
            <option value="">Any</option>
            <option value="1">1 or more</option>
            <option value="5">5 or more</option>
            <option value="20">20 or more</option>
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="craft-q">Search</Label>
          <Input id="craft-q" value={q} onChange={(e) => update({ q: e.target.value })} placeholder="Recipe or product…" className="h-9 md:w-52" />
        </div>
        <label className="flex h-9 items-center gap-2 text-sm">
          <Checkbox checked={mine} onChange={(e) => update({ mine: e.target.checked ? 'true' : '' })} />
          <span title="Recipes of the professions of your characters on this auction house (or Blackwater) that one of them has the skill for (when the recipe item names a skill)">I can craft</span>
        </label>
        <label className="flex h-9 items-center gap-2 text-sm">
          <Checkbox checked={profitable} onChange={(e) => update({ profitable: e.target.checked ? 'true' : '' })} />
          Profitable only
        </label>
      </FilterSheet>
      {mine && noMine && (
        <p className="mb-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">
          No character with a profession on {d ? houseName(d.house) : 'your home house'} yet: add your characters and their professions in{' '}
          <Link to="/settings" className="underline">
            Settings
          </Link>
          .
        </p>
      )}
      {data.isError ? (
        <p className="text-sm text-neg">Could not load recipes: {String(data.error.message)}</p>
      ) : (
        <Card className="p-3 md:p-4">
          <DataTable
            key={today ? 'today' : 'fair'}
            toolbar={
              <InfoPopover label="About these numbers" to="/help/crafting" className="max-md:order-last">
                <p>
                  Every recipe priced from the current books and vendor prices of{' '}
                  {d ? <b className="text-text">{houseName(d.house)}</b> : 'your home house'}: what one craft costs, what the product sells for after
                  the cut, deposit and expected unsold listings, and how many crafts still add profit without flooding the market. Recalculated after
                  each snapshot.
                </p>
                <p>
                  {today
                    ? 'Sorted by profit per craft at today’s lowest listing. '
                    : 'Sorted by total profit. Profit per craft is the long-run average of one craft; total profit is for the number of crafts shown, with every reagent bought at today’s prices. '}
                  Prices are limits: buy only at or below them.
                </p>
              </InfoPopover>
            }
            columns={columns(house)}
            data={d?.rows ?? []}
            pageSize={50}
            showFilter={false}
            getRowId={(r) => String(r.recipe_id)}
            initialHidden={hiddenFor(today)}
            empty={
              data.isPending
                ? 'Loading…'
                : d?.computed_at == null
                  ? 'No recipe has been calculated yet: the crafting job runs after the next snapshot of the home house (recipes load with `fah recipes load`).'
                  : 'No recipe matches these filters.'
            }
          />
        </Card>
      )}
    </div>
  )
}
