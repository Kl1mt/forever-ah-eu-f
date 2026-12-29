import { Table } from '@/components/ui/table'
import { boughtInit, CraftDialog, TradeDialog } from '@/components/TradeForm'
import { AlertTriangle, ArrowRight, Check, ClipboardList, Plane, Users } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { Estimated } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge, Chip } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ItemLink } from '@/components/ItemLink'
import type { HouseSnapshot, Opportunity, ShoppingLine } from '@/lib/api'
import { zWord } from '@/lib/analytics'
import { formatInt, formatPct, formatRate, formatTime } from '@/lib/format'
import { useAddonTrial } from '@/lib/queries'
import { cn } from '@/lib/utils'
import { STRATEGY_LABEL, durationLabel, flagLabel, formatDaysToSell, houseName, isNew, lastVisit, shoppingList, stillToBuy, trackNote, trackText, tsmLists } from '@/lib/opportunities'

/** The strategy as a small badge; a route also names its houses. */
export function StrategyBadge({ o }: { o: Opportunity }) {
  return (
    <Chip variant="accent">
      {STRATEGY_LABEL[o.strategy]}
      {o.buy_house !== o.sell_house && ':'}
      {o.buy_house !== o.sell_house && (
        <span className="inline-flex items-center gap-0.5">
          {houseName(o.buy_house)} <ArrowRight className="size-3" /> {houseName(o.sell_house)}
        </span>
      )}
    </Chip>
  )
}

/** "New": the recommendation appeared since the user's visit before this one. */
export function NewBadge({ o }: { o: Opportunity }) {
  if (!isNew(o, lastVisit())) return null
  return (
    <Chip variant="ok" title={`First recommended ${formatTime(o.first_seen ?? o.generated_at)}; not in the list when you last looked`}>
      New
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
      <dt className="text-label font-medium text-muted">{label}</dt>
      <dd className="tabular text-h2">{children}</dd>
    </div>
  )
}

/** One reason of a plan, as a chip. */
function Why({ children, title }: { children: React.ReactNode; title?: string }) {
  return (
    <li title={title} className="inline-flex min-h-[26px] items-center rounded-sm bg-surface-3 px-2 py-0.5 text-label text-muted [&_.tabular]:text-text">
      <span>{children}</span>
    </li>
  )
}

/** The plan sentence: buy up to N at or below X, list at Y for D (spec 07, a limit order). */
export function PlanSentence({ o, className }: { o: Opportunity; className?: string }) {
  const d = o.details
  if (o.strategy === 'craft') {
    const rest = o.to_buy ?? o.buy_cost
    return (
      <p className={cn('leading-relaxed [&_b]:font-semibold', className)}>
        {rest > 0 ? (
          <>
            Buy {rest < o.buy_cost ? 'what you still need' : 'the reagents below'} on <b>{houseName(o.buy_house)}</b> (about <GoldAmount copper={rest} /> now), craft
          </>
        ) : (
          <>
            You hold all the reagents on <b>{houseName(o.buy_house)}</b>: craft
          </>
        )}{' '}
        <b className="tabular">{formatInt(o.qty)}</b> × <b>{d.recipe ?? 'the recipe'}</b>, then list{' '}
        {d.units != null && <b className="tabular">{formatInt(d.units)} </b>}at <GoldAmount copper={o.sell_price} /> each for{' '}
        <b>{durationLabel(d.duration)}</b> on <b>{houseName(o.sell_house)}</b>.
      </p>
    )
  }
  return (
    <p className={cn('leading-relaxed [&_b]:font-semibold', className)}>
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
  hero = false,
}: {
  o: Opportunity
  showItemLink?: boolean
  readOnly?: boolean
  /** After "I bought this" or "I crafted this" was saved, with the number of crafts. */
  onLogged?: (crafts?: number) => void
  /** The Item page's plan card: the sentence in the plan-sentence size. */
  hero?: boolean
}) {
  const d = o.details
  const [form, setForm] = useState<'buy' | 'craft' | null>(null)
  const flags = d.flags ?? []
  const vendor = o.strategy === 'vendor'
  return (
    <div className="flex flex-col gap-4 p-3 md:p-4" data-testid="opportunity-plan">
      <PlanSentence o={o} className={hero ? 'max-w-3xl text-[16px] md:text-say' : 'text-sm'} />
      {o.buy_house !== o.sell_house && (
        <p className="flex items-center gap-1.5 text-sm text-warn">
          <Plane className="size-4 shrink-0" /> Needs a character on {houseName(o.buy_house)} to buy and one on {houseName(o.sell_house)} to
          sell, or the trip between them.
        </p>
      )}
      <dl className="flex flex-wrap gap-x-10 gap-y-3">
        <Fact label="Expected profit">
          <GoldAmount copper={o.exp_profit} signed /> <span className="text-label font-medium text-muted">{formatPct(o.roi)}</span>
        </Fact>
        <Fact label="Conservative profit" title="If the cheapest units are gone and the price stays low">
          <GoldAmount copper={o.cons_profit} signed />
        </Fact>
        <Fact label="Days to sell">
          {formatDaysToSell(o.days_to_sell)}
          {!vendor && <Estimated />}
        </Fact>
        {!vendor && (
          <>
            <Fact label="Sale chance per listing">{d.q != null ? formatPct(d.q) : '–'}</Fact>
            <Fact label="Deposit per listing round">
              <GoldAmount copper={d.deposit} />
            </Fact>
          </>
        )}
      </dl>
      <ul className="flex flex-wrap gap-1.5" aria-label="Why">
        {d.fv != null && (
          <Why>
            Fair value <GoldAmount copper={d.fv} />
            {d.z != null && (
              <>
                {' '}
                · z {d.z >= 0 ? '+' : ''}
                {d.z.toFixed(2)}, {zWord(d.z)} against the last 7 days
              </>
            )}
          </Why>
        )}
        {d.fv != null && d.recent != null && d.recent < d.fv && (
          <Why title="The plan resells at the lowest of the 7-day fair value, the last 24 hours' price and the market price now">
            Last 24 hours <GoldAmount copper={d.recent} />
          </Why>
        )}
        {d.fv != null && d.now != null && d.now < d.fv && (
          <Why title="The plan resells at the lowest of the 7-day fair value, the last 24 hours' price and the market price now">
            Market now <GoldAmount copper={d.now} />
          </Why>
        )}
        {d.units != null && o.strategy !== 'craft' && (
          <Why>
            {formatInt(d.units)} units listed at or below the limit
            {d.units > o.qty && <>, sized down to {formatInt(o.qty)}</>}
          </Why>
        )}
        {vendor && d.vendor_sell != null && (
          <Why>
            A vendor pays <GoldAmount copper={d.vendor_sell} /> each
          </Why>
        )}
        {d.ahead != null && <Why>{formatInt(d.ahead)} units listed below your price, ahead of you</Why>}
        {d.sold_per_day != null && (
          <Why>
            About {formatRate(d.sold_per_day)} sold per day
            <Estimated />
          </Why>
        )}
        {d.regime && <Why>Market: {d.regime}</Why>}
        {d.cycle && <Why>{d.cycle === 'weekly' ? 'Weekly' : 'Daily'} price cycle</Why>}
        {d.sell_window && <Why>Best sell window starts {formatTime(d.sell_window)}</Why>}
        {!vendor && d.n_cons != null && (
          <Why title="The most expensive units of the plan, sold at the conservative price">
            Conservative case: {formatInt(d.n_cons)} for <GoldAmount copper={d.cost_cons} />, sold at <GoldAmount copper={d.s_cons} />
          </Why>
        )}
        {o.track && <Why title={trackNote(o.track)}>{trackText(o.track)}</Why>}
        <Why title="The number the plans are ranked by, best first">Score {o.score.toFixed(4)}</Why>
      </ul>
      {o.strategy === 'craft' && d.shopping && <ShoppingTable lines={d.shopping} />}
      {flags.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm">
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
            <Button size="sm" onClick={() => setForm('craft')}>
              I crafted this
            </Button>
          ) : (
            <Button size="sm" onClick={() => setForm('buy')}>
              I bought this
            </Button>
          ))}
        {o.strategy === 'craft' && o.recipe_id != null && (
          <Button size="sm" variant="outline" asChild>
            <Link to={`/crafting/${o.recipe_id}?house=${o.buy_house}`}>Open recipe</Link>
          </Button>
        )}
        {showItemLink && (
          <Button size="sm" variant="outline" asChild>
            <Link to={`/item/${o.sku_id}?house=${o.sell_house}`}>Open item page</Link>
          </Button>
        )}
      </div>
      {form === 'buy' && <TradeDialog init={boughtInit(o)} onClose={() => setForm(null)} onSaved={onLogged} />}
      {form === 'craft' && o.recipe_id != null && (
        <CraftDialog recipeId={o.recipe_id} recipe={d.recipe ?? o.name ?? 'recipe'} house={o.buy_house} crafts={o.qty} oppId={o.opp_id} onClose={() => setForm(null)} onSaved={onLogged} />
      )}
    </div>
  )
}

/** A craft's shopping list: leaf purchases with the limit price (spec 08 section 5). In the
 * daily plan each line says how many of its units the user does not hold yet. */
export function ShoppingTable({ lines, heading = true }: { lines: ShoppingLine[]; heading?: boolean }) {
  const held = lines.some((s) => s.missing != null)
  return (
    <div className="overflow-x-auto">
      {heading && <h4 className="mb-1 text-label font-medium text-muted">Shopping list</h4>}
      <Table cards className="w-full max-w-2xl text-sm" data-testid="shopping-list">
        <thead className="text-xs text-muted">
          <tr>
            <th className="py-1 pr-3 text-left font-normal">Reagent</th>
            <th className="py-1 pr-3 text-left font-normal">From</th>
            <th className="py-1 pr-3 text-right font-normal">{held ? 'Still to buy' : 'Qty'}</th>
            <th className="py-1 pr-3 text-right font-normal">Buy at or below</th>
            <th className="py-1 text-right font-normal">Cost now</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((s) => {
            const n = stillToBuy(s)
            return (
              <tr key={`${s.item_id}-${s.source}`} className="border-t border-line/50">
                <td className="py-1 pr-3">
                  {s.sku_id != null ? (
                    <ItemLink skuId={s.sku_id} name={s.name ?? `item ${s.item_id}`} quality={s.quality} icon={s.icon} className="max-w-56" />
                  ) : (
                    (s.name ?? `item ${s.item_id}`)
                  )}
                </td>
                <td className="py-1 pr-3 text-muted">{s.source === 'ah' ? 'auction house' : 'vendor'}</td>
                <td className="tabular py-1 pr-3 text-right">
                  {formatInt(n)}
                  {n < s.qty && <span className="text-muted"> of {formatInt(s.qty)}</span>}
                </td>
                <td className="py-1 pr-3 text-right">{n > 0 && s.limit != null ? <GoldAmount copper={s.limit} /> : '–'}</td>
                <td className="py-1 text-right">{n > 0 ? <GoldAmount copper={Math.round((s.cost * n) / s.qty)} /> : '–'}</td>
              </tr>
            )
          })}
        </tbody>
      </Table>
    </div>
  )
}

/** Puts `text` on the clipboard and says so for two seconds; an empty text leaves the
 * clipboard as it is. */
function CopyButton({ label, title, text, disabled, onClick }: { label: string; title: string; text: () => string; disabled: boolean; onClick?: () => void }) {
  const [done, setDone] = useState(false)
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={disabled}
      title={title}
      onClick={async () => {
        const t = text()
        if (t) {
          await navigator.clipboard.writeText(t)
          setDone(true)
          setTimeout(() => setDone(false), 2000)
        }
        onClick?.()
      }}
    >
      {done ? <Check /> : <ClipboardList />} {done ? 'Copied' : label}
    </Button>
  )
}

/** Copies `Item name; quantity; max price` lines for the rows shown. */
export function CopyShoppingList({ rows }: { rows: Opportunity[] }) {
  const text = shoppingList(rows)
  return <CopyButton label="Copy shopping list" title="Plain text: Item name; quantity; max price" text={() => text} disabled={text === ''} />
}

/** The same purchases as a search for TSM, a button for each auction house they are on. */
export function CopyForTsm({ rows }: { rows: Opportunity[] }) {
  const trial = useAddonTrial()
  if (!trial) return null
  const title = 'For the search box on the Shopping tab of TradeSkillMaster: item, highest price of one, quantity'
  const lists = tsmLists(rows)
  if (lists.length === 0) return <CopyButton label="Copy for TSM" title={title} text={() => ''} disabled />
  return lists.map(({ house, text, leftOut }) => (
    <CopyButton
      key={house}
      label={lists.length === 1 ? 'Copy for TSM' : `Copy for TSM: ${houseName(house)}`}
      title={title}
      text={() => text}
      disabled={false}
      onClick={() => {
        if (leftOut === 0) return
        const items = leftOut === 1 ? '1 item with a suffix is' : `${formatInt(leftOut)} items with a suffix are`
        toast.info(`${text ? 'Copied' : 'Nothing copied'}. ${items} left out: the text names items by number, which is the same for every suffix.`, { duration: 10_000 })
      }}
    />
  ))
}
