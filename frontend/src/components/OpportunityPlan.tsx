import { boughtInit, CraftDialog, TradeDialog } from '@/components/TradeForm'
import { AlertTriangle, ArrowRight, Check, ClipboardList, Plane, Users } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Estimated } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge, Chip } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ItemLink } from '@/components/ItemLink'
import type { HouseSnapshot, Opportunity, ShoppingLine } from '@/lib/api'
import { zWord } from '@/lib/analytics'
import { formatInt, formatPct, formatRate, formatTime } from '@/lib/format'
import { STRATEGY_LABEL, durationLabel, flagLabel, formatDaysToSell, houseName, shoppingList } from '@/lib/opportunities'

/** The strategy as a small badge; a route also names its houses. */
export function StrategyBadge({ o }: { o: Opportunity }) {
  return (
    <Chip variant="accent">
      {STRATEGY_LABEL[o.strategy]}
      {o.buy_house !== o.sell_house && (
        <span className="inline-flex items-center gap-0.5">
          : {houseName(o.buy_house)} <ArrowRight className="size-3" /> {houseName(o.sell_house)}
        </span>
      )}
    </Chip>
  )
}

/** "In N other plans": how many other active users have this deal in today's plan
 * (P09B), so people can spread out. Nothing when nobody else has it. */
export function OthersBadge({ n }: { n: number | null | undefined }) {
  if (!n) return null
  const text = n === 1 ? 'in 1 other plan' : `in ${n} other plans`
  return (
    <Badge variant="outline" className="whitespace-nowrap" title={`${n} other user${n === 1 ? ' has' : 's have'} this in today's plan; consider another deal`} data-testid="others">
      <Users className="size-3" aria-hidden /> {text}
    </Badge>
  )
}

/** Snapshot age per house, most prominent on every page that shows advice. */
export function SnapshotAges({ snapshots, houses }: { snapshots: HouseSnapshot[] | undefined; houses?: number[] }) {
  const list = (snapshots ?? []).filter((s) => !houses || houses.includes(s.house_id))
  return (
    <>
      {list.map((s) => (
        <SnapshotAge key={s.house_id} ts={s.ts} label={houseName(s.house_id)} />
      ))}
    </>
  )
}

function Fact({ label, children, title }: { label: string; children: React.ReactNode; title?: string }) {
  return (
    <div className="flex flex-col gap-0.5" title={title}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="tabular">{children}</dd>
    </div>
  )
}

/** The plan sentence: buy up to N at or below X, list at Y for D (spec 07, a limit order). */
export function PlanSentence({ o }: { o: Opportunity }) {
  const d = o.details
  if (o.strategy === 'craft') {
    return (
      <p className="leading-relaxed">
        Buy the reagents below on <b>{houseName(o.buy_house)}</b> (about <GoldAmount copper={o.buy_cost} /> now), craft{' '}
        <b className="tabular">{formatInt(o.qty)}</b> × <b>{d.recipe ?? 'the recipe'}</b>, then list{' '}
        {d.units != null && <b className="tabular">{formatInt(d.units)} </b>}at <GoldAmount copper={o.sell_price} /> each for{' '}
        <b>{durationLabel(d.duration)}</b> on <b>{houseName(o.sell_house)}</b>.
      </p>
    )
  }
  return (
    <p className="leading-relaxed">
      Buy up to <b className="tabular">{formatInt(o.qty)}</b> at or below <GoldAmount copper={o.max_buy_price} /> each on{' '}
      <b>{houseName(o.buy_house)}</b> (the cheapest {formatInt(o.qty)} cost <GoldAmount copper={o.buy_cost} /> now).{' '}
      {o.strategy === 'vendor' ? (
        <>
          Sell them to any vendor at <GoldAmount copper={d.vendor_sell ?? o.sell_price} /> each.
        </>
      ) : (
        <>
          List at <GoldAmount copper={o.sell_price} /> each for <b>{durationLabel(d.duration)}</b> on <b>{houseName(o.sell_house)}</b>
          {d.sell_window ? (
            <>
              , best from <b>{formatTime(d.sell_window)}</b>
            </>
          ) : null}
          .
        </>
      )}
    </p>
  )
}

/** The expanded row: the full plan, the conservative case, the reasons and the flags. */
export function OpportunityPlan({
  o,
  showItemLink = true,
  readOnly = false,
  onLogged,
}: {
  o: Opportunity
  showItemLink?: boolean
  readOnly?: boolean
  /** After "I bought this" or "I crafted this" was saved. */
  onLogged?: () => void
}) {
  const d = o.details
  const [form, setForm] = useState<'buy' | 'craft' | null>(null)
  const flags = d.flags ?? []
  const vendor = o.strategy === 'vendor'
  return (
    <div className="flex flex-col gap-3 p-3 text-sm" data-testid="opportunity-plan">
      <PlanSentence o={o} />
      {o.buy_house !== o.sell_house && (
        <p className="flex items-center gap-1.5 text-warn">
          <Plane className="size-4" /> Needs a character on {houseName(o.buy_house)} to buy and one on {houseName(o.sell_house)} to
          sell, or the trip between them.
        </p>
      )}
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
        <Fact label="Expected profit">
          <GoldAmount copper={o.exp_profit} signed /> ({formatPct(o.roi)})
        </Fact>
        <Fact label="Conservative profit" title="If the cheapest units are gone and the price stays low">
          <GoldAmount copper={o.cons_profit} signed />
        </Fact>
        <Fact label="Days to sell">
          {formatDaysToSell(o.days_to_sell)}
          {!vendor && <Estimated />}
        </Fact>
        <Fact label="Score">{o.score.toFixed(4)}</Fact>
        {!vendor && (
          <>
            <Fact label="Sale chance per listing">{d.q != null ? formatPct(d.q) : '–'}</Fact>
            <Fact label="Deposit per listing round">
              <GoldAmount copper={d.deposit} />
            </Fact>
            <Fact label="Conservative case" title="The most expensive units of the plan, sold at the conservative price">
              {d.n_cons != null ? (
                <>
                  {formatInt(d.n_cons)} for <GoldAmount copper={d.cost_cons} />, sold at <GoldAmount copper={d.s_cons} />
                </>
              ) : (
                '–'
              )}
            </Fact>
          </>
        )}
      </dl>
      <div>
        <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">Why</h4>
        <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
          {d.fv != null && (
            <li>
              Fair value <GoldAmount copper={d.fv} />
              {d.z != null && (
                <span className="text-muted">
                  {' '}
                  (z {d.z >= 0 ? '+' : ''}
                  {d.z.toFixed(2)}, {zWord(d.z)} against the last 7 days)
                </span>
              )}
            </li>
          )}
          {d.units != null && o.strategy !== 'craft' && (
            <li>
              {formatInt(d.units)} units listed at or below the limit
              {d.units > o.qty && <span className="text-muted"> (sized down to {formatInt(o.qty)})</span>}
            </li>
          )}
          {vendor && d.vendor_sell != null && (
            <li>
              A vendor pays <GoldAmount copper={d.vendor_sell} /> each
            </li>
          )}
          {d.ahead != null && <li>{formatInt(d.ahead)} units listed below your price, ahead of you</li>}
          {d.sold_per_day != null && (
            <li>
              About {formatRate(d.sold_per_day)} sold per day
              <Estimated />
            </li>
          )}
          {d.regime && <li>Market: {d.regime}</li>}
          {d.cycle && <li>{d.cycle === 'weekly' ? 'Weekly' : 'Daily'} price cycle</li>}
          {d.sell_window && <li>Best sell window starts {formatTime(d.sell_window)}</li>}
        </ul>
      </div>
      {o.strategy === 'craft' && d.shopping && <ShoppingTable lines={d.shopping} />}
      {flags.length > 0 && (
        <ul className="flex flex-col gap-1">
          {flags.map((f) => (
            <li key={f} className="flex items-start gap-1.5 text-warn">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" />
              {flagLabel(f)}
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        {!readOnly &&
          (o.strategy === 'craft' && o.recipe_id != null ? (
            <Button size="sm" variant="outline" onClick={() => setForm('craft')}>
              I crafted this
            </Button>
          ) : (
            <Button size="sm" variant="outline" onClick={() => setForm('buy')}>
              I bought this
            </Button>
          ))}
        {o.strategy === 'craft' && o.recipe_id != null && (
          <Button size="sm" variant="ghost" asChild>
            <Link to={`/crafting/${o.recipe_id}?house=${o.buy_house}`}>Open recipe</Link>
          </Button>
        )}
        {showItemLink && (
          <Button size="sm" variant="ghost" asChild>
            <Link to={`/item/${o.sku_id}?house=${o.sell_house}`}>Open item page</Link>
          </Button>
        )}
      </div>
      {form === 'buy' && <TradeDialog init={boughtInit(o)} onClose={() => setForm(null)} onSaved={onLogged} />}
      {form === 'craft' && o.recipe_id != null && (
        <CraftDialog recipeId={o.recipe_id} recipe={d.recipe ?? o.name ?? 'recipe'} house={o.buy_house} oppId={o.opp_id} onClose={() => setForm(null)} onSaved={onLogged} />
      )}
    </div>
  )
}

/** A craft's shopping list: leaf purchases with the limit price (spec 08 section 5). */
export function ShoppingTable({ lines, heading = true }: { lines: ShoppingLine[]; heading?: boolean }) {
  return (
    <div className="overflow-x-auto">
      {heading && <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">Shopping list</h4>}
      <table className="w-full max-w-2xl text-sm" data-testid="shopping-list">
        <thead className="text-xs text-muted">
          <tr>
            <th className="py-1 pr-3 text-left font-normal">Reagent</th>
            <th className="py-1 pr-3 text-left font-normal">From</th>
            <th className="py-1 pr-3 text-right font-normal">Qty</th>
            <th className="py-1 pr-3 text-right font-normal">Buy at or below</th>
            <th className="py-1 text-right font-normal">Cost now</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((s) => (
            <tr key={`${s.item_id}-${s.source}`} className="border-t border-line/50">
              <td className="py-1 pr-3">
                {s.sku_id != null ? (
                  <ItemLink skuId={s.sku_id} name={s.name ?? `item ${s.item_id}`} quality={s.quality} icon={s.icon} className="max-w-56" />
                ) : (
                  (s.name ?? `item ${s.item_id}`)
                )}
              </td>
              <td className="py-1 pr-3 text-muted">{s.source === 'ah' ? 'auction house' : 'vendor'}</td>
              <td className="tabular py-1 pr-3 text-right">{formatInt(s.qty)}</td>
              <td className="py-1 pr-3 text-right">{s.limit != null ? <GoldAmount copper={s.limit} /> : '–'}</td>
              <td className="py-1 text-right">
                <GoldAmount copper={s.cost} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Copies `Item name; quantity; max price` lines for the rows shown. */
export function CopyShoppingList({ rows }: { rows: Opportunity[] }) {
  const [done, setDone] = useState(false)
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={rows.length === 0}
      title="Plain text: Item name; quantity; max price"
      onClick={async () => {
        await navigator.clipboard.writeText(shoppingList(rows))
        setDone(true)
        setTimeout(() => setDone(false), 2000)
      }}
    >
      {done ? <Check /> : <ClipboardList />} {done ? 'Copied' : 'Copy shopping list'}
    </Button>
  )
}
