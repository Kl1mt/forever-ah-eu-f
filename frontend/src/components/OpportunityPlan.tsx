import { AlertTriangle, ArrowRight, Check, ClipboardList, Plane } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Estimated } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { HouseSnapshot, Opportunity } from '@/lib/api'
import { zWord } from '@/lib/analytics'
import { formatInt, formatPct, formatRate, formatTime } from '@/lib/format'
import { STRATEGY_LABEL, durationLabel, flagLabel, formatDaysToSell, houseName, shoppingList } from '@/lib/opportunities'

/** The strategy as a small badge; a route also names its houses. */
export function StrategyBadge({ o }: { o: Opportunity }) {
  return (
    <Badge variant="outline" className="whitespace-nowrap">
      {STRATEGY_LABEL[o.strategy]}
      {o.buy_house !== o.sell_house && (
        <span className="inline-flex items-center gap-0.5">
          : {houseName(o.buy_house)} <ArrowRight className="size-3" /> {houseName(o.sell_house)}
        </span>
      )}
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
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="tabular">{children}</dd>
    </div>
  )
}

/** The plan sentence: buy up to N at or below X, list at Y for D (spec 07, a limit order). */
export function PlanSentence({ o }: { o: Opportunity }) {
  const d = o.details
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
export function OpportunityPlan({ o, showItemLink = true }: { o: Opportunity; showItemLink?: boolean }) {
  const d = o.details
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
        <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Why</h4>
        <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
          {d.fv != null && (
            <li>
              Fair value <GoldAmount copper={d.fv} />
              {d.z != null && (
                <span className="text-muted-foreground">
                  {' '}
                  (z {d.z >= 0 ? '+' : ''}
                  {d.z.toFixed(2)}, {zWord(d.z)} against the last 7 days)
                </span>
              )}
            </li>
          )}
          {d.units != null && (
            <li>
              {formatInt(d.units)} units listed at or below the limit
              {d.units > o.qty && <span className="text-muted-foreground"> (sized down to {formatInt(o.qty)})</span>}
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
        <Button size="sm" variant="outline" disabled title="The trade ledger arrives in P10">
          I bought this
        </Button>
        {showItemLink && (
          <Button size="sm" variant="ghost" asChild>
            <Link to={`/item/${o.sku_id}?house=${o.sell_house}`}>Open item page</Link>
          </Button>
        )}
      </div>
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
