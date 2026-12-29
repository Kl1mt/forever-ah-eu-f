import { Bell, ChevronDown } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { AlertRuleDialog, type AlertRuleInit } from '@/components/AlertRuleDialog'
import { ConfidenceMeter } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemIcon, ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { Tick } from '@/components/Motion'
import { CopyForTsm, CopyShoppingList, OpportunityPlan, OthersBadge, SnapshotAges, StrategyBadge } from '@/components/OpportunityPlan'
import { ReadinessNote } from '@/components/Readiness'
import { Sparkline } from '@/components/Sparkline'
import { boughtInit, CraftDialog, TradeDialog } from '@/components/TradeForm'
import { Chip } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/input'
import { InfoPopover } from '@/components/ui/popover'
import { Skeleton } from '@/components/ui/skeleton'
import type { Opportunity, PlanResponse, PositionRow } from '@/lib/api'
import { keptTexts, mustWait, waitTexts } from '@/lib/crafting'
import { buyKey, craftKey, SALES_A_DAY, salesToDo, todoCount, useDone, validTicks } from '@/lib/done'
import { formatInt, formatPct } from '@/lib/format'
import { adviceLabel } from '@/lib/ledger'
import { useFlash } from '@/lib/motion'
import { durationLabel, FLAG_LABEL, flagLabel, houseName, itemLabel } from '@/lib/opportunities'
import { usePlan, useSession, useSparks } from '@/lib/queries'
import { cn } from '@/lib/utils'
import { ADVICE_FLAG, AdviceOptions, positionAlert, soldInit } from '@/pages/Inventory'

// The Dashboard's hero: today's plan as actions (spec 09 section 2a). A buy, a craft and
// a sale are rows with a tick box; ticking opens the trade form prefilled, so the action
// is logged, and the tick is set once the trade was saved.

/** A share of the budget as a bar width, 0 to 100. */
const usedPct = (copper: number, budget: number) => (budget > 0 ? Math.max(0, Math.min(100, (100 * copper) / budget)) : 0)
const sellKey = (p: PositionRow) => `sell:${p.house_id}:${p.sku_id}`

// One grid for every action row, so the figures line up down the card. In a window of 1240 px or
// more a row is one line. In a narrower one a name has no room beside the figures: it has the
// first line and they the second, all of them from 940 px on, below that and on a phone the
// 7-day line and the main figure (the opened row has the cost and the confidence). The two steps
// are `plan-oneline` and `plan-figures` in index.css.
const GRID =
  'grid grid-cols-[20px_38px_minmax(0,1fr)_auto] gap-x-3 gap-y-1.5 plan-figures:grid-cols-[20px_38px_minmax(0,1fr)_6rem_10.25rem_6.125rem] plan-oneline:grid-cols-[20px_38px_minmax(0,1fr)_6rem_7rem_11rem_6.5rem] plan-oneline:gap-x-4'

function Figure({ sub, className, children }: { sub?: React.ReactNode; className?: string; children: React.ReactNode }) {
  return (
    <div className={cn('text-right text-table', className)}>
      <div className="font-medium">{children}</div>
      {sub != null && <div className="text-head font-medium whitespace-nowrap text-faint">{sub}</div>}
    </div>
  )
}

function ActionRow({
  rowKey,
  done,
  onTick,
  tickLabel,
  icon,
  title,
  chips,
  sentence,
  spark,
  cost,
  profit,
  confidence,
  flashOn,
  children,
}: {
  rowKey: string
  /** Undefined: read-only (an admin looks at a user's plan), no tick box. */
  done?: boolean
  onTick?: () => void
  tickLabel: string
  icon: React.ReactNode
  title: React.ReactNode
  chips?: React.ReactNode
  sentence: React.ReactNode
  spark: React.ReactNode
  cost: React.ReactNode
  profit: React.ReactNode
  confidence?: React.ReactNode
  /** The row flashes once when this value changes (a new snapshot changed the plan). */
  flashOn: unknown
  /** The expanded detail. */
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(false)
  const flash = useFlash(flashOn)
  return (
    <li data-testid="action-row" data-key={rowKey} data-done={done ?? false} className="rounded-lg">
      <div
        role="button"
        tabIndex={0}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => {
          if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) {
            e.preventDefault()
            setOpen((o) => !o)
          }
        }}
        className={cn(GRID, 'cursor-pointer items-start rounded-lg px-3 py-3 transition-colors duration-150 hover:bg-surface-2 md:px-4 plan-oneline:items-center', open && 'bg-surface-2', flash)}
      >
        <span className="pt-2 plan-oneline:pt-0" onClick={(e) => e.stopPropagation()}>
          {onTick && <Checkbox checked={done ?? false} onChange={onTick} aria-label={tickLabel} title={done ? 'Clear the tick (the trade stays in your ledger)' : tickLabel} />}
        </span>
        <span className={cn(done && 'opacity-50')}>{icon}</span>
        <div className={cn('col-span-2 min-w-0 plan-figures:col-span-4 plan-oneline:col-span-1', done && 'opacity-50')}>
          <div className={cn('flex flex-wrap items-center gap-x-2 gap-y-1', done && '[&_a]:line-through')}>
            {title}
            {chips}
          </div>
          <p className="mt-px text-table text-muted [&_b]:font-medium [&_b]:text-text">{sentence}</p>
        </div>
        <div className="col-start-3 self-center plan-oneline:col-start-auto">{spark}</div>
        <div className="hidden self-center plan-figures:block">{cost}</div>
        <div className="self-center">{profit}</div>
        <div className="hidden items-center justify-end gap-2 self-center plan-figures:flex">
          {confidence}
          <ChevronDown className={cn('size-4 shrink-0 text-faint transition-transform duration-150', open && 'rotate-180')} aria-hidden />
        </div>
      </div>
      {open && (
        <div className="mx-1 mt-1 mb-2 rounded-lg bg-surface-2 p-1 md:mx-2">
          <div className={cn('flex gap-10 px-3 pt-3 plan-figures:hidden [&>*]:text-left', confidence && 'md:px-4')} data-testid="row-figures">
            {cost}
            {confidence && <Figure sub="confidence">{confidence}</Figure>}
          </div>
          {children}
        </div>
      )}
    </li>
  )
}

function SectionHead({ title, count, info, children }: { title: string; count: string; info?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2.5 px-3 pt-4 pb-2 md:px-4">
      <h2 className="text-h2">{title}</h2>
      <span className="text-table font-medium text-muted">{count}</span>
      {info}
      <div className="ml-auto flex flex-wrap items-center justify-end gap-2">{children}</div>
    </div>
  )
}

/** The column heads of the first list: the figures of every row below line up with them. */
function ColumnHeads({ cost, profit }: { cost: string; profit: string }) {
  return (
    <div className={cn(GRID, 'hidden px-4 pb-1 text-head font-medium text-faint plan-figures:grid')} aria-hidden>
      <span className="col-span-2 plan-oneline:col-span-3" />
      <span className="plan-oneline:text-right">7 days</span>
      <span className="text-right">{cost}</span>
      <span className="text-right">{profit}</span>
      <span className="pr-6 text-right">Confidence</span>
    </div>
  )
}

function Empty({ children, testid }: { children: React.ReactNode; testid?: string }) {
  return (
    <p data-testid={testid} className="px-3 py-2 text-table text-muted md:px-4">
      {children}
    </p>
  )
}

function SellDetail({ p, onSold }: { p: PositionRow; onSold?: () => void }) {
  const [alert, setAlert] = useState<AlertRuleInit | null>(null)
  return (
    <div data-testid="sell-detail">
      {p.advice?.reason && <p className="px-3 pt-3 text-sm text-muted">{p.advice.reason}</p>}
      <AdviceOptions p={p} />
      <div className="flex flex-wrap gap-2 px-3 pb-3">
        {onSold && (
          <>
            <Button size="sm" onClick={onSold}>
              Sold
            </Button>
            <Button size="sm" variant="outline" onClick={() => setAlert(positionAlert(p))}>
              <Bell /> Alert me
            </Button>
          </>
        )}
        <Button size="sm" variant="ghost" asChild>
          <Link to={`/item/${p.sku_id}?house=${p.house_id}`}>Open item page</Link>
        </Button>
      </div>
      {alert && <AlertRuleDialog init={alert} onClose={() => setAlert(null)} />}
    </div>
  )
}

/** Why the server left deals out of the plan, after their number. */
const LEFT_OUT: Record<string, string> = {
  'does not fit': 'without room in the budget',
  'sku already in the plan': 'of an item already in the plan',
}

type Form = { kind: 'buy'; o: Opportunity; key: string } | { kind: 'craft'; o: Opportunity; key: string } | { kind: 'sell'; p: PositionRow; key: string }

function HeroStat({ label, info, children, className }: { label: React.ReactNode; info?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-1', className)}>
      <span className="flex items-center gap-1.5 text-label font-medium text-muted">
        {label}
        {info}
      </span>
      {children}
    </div>
  )
}

/** Today's plan (spec 07 section 6): the hero figures, then the buys and crafts that share
 * the budget and the positions to sell, as rows that can be ticked. `given` shows another
 * user's plan read-only (an admin's view); `children` sit between the figures and the lists. */
export function DailyPlan({ given, owner, children }: { given?: PlanResponse; owner?: string; children?: React.ReactNode } = {}) {
  const plan = usePlan(given === undefined)
  const p = given ?? plan.data
  const readOnly = given !== undefined
  const user = useSession().data?.user.user_id
  const done = useDone(readOnly ? undefined : user)
  const [form, setForm] = useState<Form | null>(null)
  const [allSells, setAllSells] = useState(false)

  const buys = p?.buys ?? []
  const crafts = p?.crafts ?? []
  const cooldowns = p?.cooldowns ?? []
  const full = p?.full ?? []
  const sells = p?.sells ?? []
  const kept = p?.kept ?? []
  const heldOf = (s: PositionRow) => {
    const all = kept.find((k) => k.house_id === s.house_id && k.sku_id === s.sku_id)?.held
    return <>{formatInt(s.qty)}{all != null && <> of {formatInt(all)}</>} held</>
  }
  const sellRows = allSells ? sells : sells.slice(0, SALES_A_DAY)
  const sparks = useSparks([
    ...buys.map((o) => ({ house: o.sell_house, sku: o.sku_id })),
    ...crafts.map((o) => ({ house: o.sell_house, sku: o.sku_id })),
    ...sellRows.map((s) => ({ house: s.house_id, sku: s.sku_id })),
  ])
  const home = p?.settings.home_house
  const used = new Set<number>([...buys, ...crafts].flatMap((o) => [o.buy_house, o.sell_house]).concat(sells.map((s) => s.house_id)))
  if (home != null) used.add(home)
  const ticks = validTicks(done.keys, crafts)
  const isDone = (key: string) => ticks.includes(key)
  const todo = todoCount([...buys.map(buyKey), ...crafts.map(craftKey), ...salesToDo(sells.map(sellKey), ticks)], ticks)
  const waits = waitTexts(cooldowns, full)
  const skipped = p ? Object.entries(p.skipped).filter(([, n]) => n > 0) : []
  const today = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date())
  const t = p?.totals
  const tick = (key: string, open: Form) => () => (isDone(key) ? done.set(key, false) : setForm(open))
  // the row says how many are left of a craft that was logged in part, so it is not done
  const crafted = (o: Opportunity, key: string) => (n?: number) => {
    if (o.cooldown || n == null || n >= o.qty) done.set(key, true)
  }
  const spark = (house: number, sku: number) => <Sparkline points={sparks.get(house, sku)} span={sparks.span} className="h-[26px] w-[84px] max-w-full plan-oneline:h-auto plan-oneline:w-24" />
  const elsewhere = (house: number) => (house !== home ? <> on {houseName(house)}</> : null)

  return (
    <div data-testid="daily-plan" id={owner ? undefined : 'plan'} className="flex scroll-mt-20 flex-col gap-5">
      <section className="hero-glow pb-1">
        <PageHeader title={owner ? `Daily plan of ${owner}` : "Today's plan"} eyebrow={`${today}${home != null ? ` · ${houseName(home)}` : ''}`}>
          <SnapshotAges snapshots={p?.snapshots} houses={[...used]} />
        </PageHeader>
        {!p ? (
          plan.isError ? (
            <p className="text-sm text-neg">Could not load the plan: {plan.error.message}</p>
          ) : (
            <Skeleton className="h-24" />
          )
        ) : p.needs_budget ? (
          <p className="max-w-xl text-say text-muted">
            Set a budget in{' '}
            <Link to="/settings" className="font-medium text-accent-ink hover:underline">
              Settings
            </Link>{' '}
            to get a plan. Meanwhile the{' '}
            <Link to="/flips" className="font-medium text-accent-ink hover:underline">
              Flips page
            </Link>{' '}
            lists every opportunity.
          </p>
        ) : (
          t && (
            <div className="grid items-end gap-6 plan-oneline:grid-cols-[auto_1fr] plan-oneline:gap-14">
              <HeroStat
                label="Expected profit"
                info={
                  <InfoPopover label="About the expected profit" to="/help/how-recommendations-work" linkText="How recommendations work">
                    <p>
                      What the buys and crafts below are expected to earn, after the auction house cut and the deposits. Every row is a{' '}
                      <b>limit order</b>: buy only what is listed at or below the price.
                    </p>
                  </InfoPopover>
                }
              >
                <Tick value={t.exp_profit}>
                  <GoldAmount copper={t.exp_profit} signed className="text-[36px] leading-[1.05] font-semibold tracking-[-0.035em] md:text-display" />
                </Tick>
              </HeroStat>
              <div className="@container">
                <div className="grid grid-cols-2 gap-x-6 gap-y-5 hero-one:grid-cols-1 hero-three:grid-cols-3" data-testid="plan-figures">
                  <HeroStat
                    label={`Capital used · ${formatPct(t.budget ? t.used / t.budget : 0, 0)} of budget`}
                    className="col-span-2 hero-one:col-span-1 hero-three:col-span-1"
                    info={
                      <InfoPopover label="About the capital used" to="/help/dashboard#plan" linkText="The daily plan">
                        <p>
                          The gold tied up if you follow the plan: what your <b>stock</b> cost (the open positions in Inventory) plus the buys and crafts below. Goods you
                          hold for one of these crafts count once. The plan stays within your budget; only to finish a craft you have begun it may go a little
                          beyond.
                        </p>
                      </InfoPopover>
                    }
                  >
                    <span className="text-[19px] leading-tight font-semibold tracking-[-0.02em] md:text-big">
                      <GoldAmount copper={t.used} />{' '}
                      <span className="text-sm font-medium tracking-normal text-muted" data-testid="plan-budget">
                        of <GoldAmount copper={t.budget} compact />
                      </span>
                    </span>
                    <span className="mt-1 flex h-1 max-w-64 overflow-hidden rounded-full bg-surface-3" role="presentation">
                      <span className="block h-full bg-accent opacity-45" style={{ width: `${usedPct(t.held, t.budget)}%` }} />
                      <span className="block h-full bg-accent" style={{ width: `${usedPct(Math.min(t.used, t.budget) - Math.min(t.held, t.budget), t.budget)}%` }} />
                    </span>
                    {t.held > 0 && (
                      <span className="mt-1 block text-xs text-muted" data-testid="plan-held">
                        <GoldAmount copper={t.held} compact /> of it is stock you hold
                      </span>
                    )}
                  </HeroStat>
                  <HeroStat
                    label="Conservative"
                    info={
                      <InfoPopover label="About the conservative profit" to="/help/how-recommendations-work">
                        <p>The same plan if the cheapest units are gone when you get there and the price stays low.</p>
                      </InfoPopover>
                    }
                  >
                    <GoldAmount copper={t.cons_profit} signed className="text-[19px] leading-tight font-semibold tracking-[-0.02em] md:text-big" />
                  </HeroStat>
                  {!readOnly && (
                    <HeroStat label="To do">
                      <span className="text-[19px] leading-tight font-semibold tracking-[-0.02em] md:text-big" data-testid="plan-todo">
                        {todo.done} <span className="font-medium text-muted">of {todo.total} done</span>
                      </span>
                    </HeroStat>
                  )}
                </div>
              </div>
            </div>
          )
        )}
      </section>

      {children}

      {p && (
        <Card className="px-1 pt-1 pb-3 md:px-2">
          {!p.needs_budget && (
            <>
              <div data-testid="plan-buys">
                <SectionHead
                  title="Buy"
                  count={buys.length === 1 ? '1 limit order' : `${buys.length} limit orders`}
                  info={
                    <InfoPopover label="About the buy list" to="/help/how-recommendations-work" linkText="How recommendations work">
                      <p>
                        The best opportunities that fit your budget, each item bought once and no item class over half the budget. Tick a row
                        when you have bought it: the form opens with the plan's numbers, so the trade is logged. If a later snapshot offers the
                        item again, that is a new row to tick.
                      </p>
                    </InfoPopover>
                  }
                >
                  <CopyShoppingList rows={[...buys, ...crafts]} />
                  <CopyForTsm rows={[...buys, ...crafts]} />
                </SectionHead>
                {buys.length > 0 && <ColumnHeads cost="Cost" profit="Expected" />}
                <ul>
                  {buys.map((o) => {
                    const key = buyKey(o)
                    return (
                      <ActionRow
                        key={key}
                        rowKey={key}
                        done={readOnly ? undefined : isDone(key)}
                        onTick={readOnly ? undefined : tick(key, { kind: 'buy', o, key })}
                        tickLabel={`I bought ${itemLabel(o)}`}
                        flashOn={`${o.qty}:${o.max_buy_price}`}
                        icon={<ItemIcon icon={o.icon} quality={o.quality} size="lg" />}
                        title={<ItemLink skuId={o.sku_id} name={o.name ?? `item ${o.item_id}`} quality={o.quality} suffix={o.suffix_name} showIcon={false} />}
                        chips={
                          <>
                            <StrategyBadge o={o} />
                            {o.replanned && (
                              <Chip variant="warn" title="Re-planned with a smaller quantity to fit the budget">
                                resized
                              </Chip>
                            )}
                            <OthersBadge n={o.others} />
                          </>
                        }
                        sentence={
                          <>
                            Buy up to <b>{formatInt(o.qty)}</b> at or below <GoldAmount copper={o.max_buy_price} />
                            {o.buy_house === o.sell_house && elsewhere(o.buy_house)}
                          </>
                        }
                        spark={spark(o.sell_house, o.sku_id)}
                        cost={
                          <Figure sub="cost">
                            <GoldAmount copper={o.buy_cost} />
                          </Figure>
                        }
                        profit={
                          <Figure
                            sub={
                              <>
                                conservative <GoldAmount copper={o.cons_profit} signed />
                              </>
                            }
                          >
                            <GoldAmount copper={o.exp_profit} signed />
                          </Figure>
                        }
                        confidence={<ConfidenceMeter value={o.confidence} />}
                      >
                        <OpportunityPlan o={o} readOnly={readOnly} onLogged={() => done.set(key, true)} />
                      </ActionRow>
                    )
                  })}
                </ul>
                {buys.length === 0 && (
                  <Empty>
                    Nothing to buy right now:{' '}
                    {t && t.held >= t.budget
                      ? crafts.some((o) => o.to_buy)
                        ? 'your stock already ties up the whole budget. Only what the crafts below still need is to be bought.'
                        : sells.length > 0
                          ? 'your stock already ties up the whole budget. Sell from the list below, or raise the budget in Settings.'
                          : `your stock already ties up the whole budget${kept.length > 0 ? ', and it is kept for your crafts' : ''}. Raise the budget in Settings to buy more.`
                      : 'no opportunity passes the rules, or none fits the budget.'}
                  </Empty>
                )}
                {skipped.length > 0 && <Empty>Left out: {skipped.map(([why, n]) => `${formatInt(n)} ${LEFT_OUT[why] ?? why}`).join(', ')}.</Empty>}
              </div>

              <div data-testid="plan-crafts">
                <SectionHead title="Craft" count={crafts.length === 1 ? '1 recipe' : `${crafts.length} recipes`} />
                <ul>
                  {crafts.map((o) => {
                    const key = craftKey(o)
                    const recipe = o.details.recipe ?? itemLabel(o)
                    return (
                      <ActionRow
                        key={key}
                        rowKey={key}
                        done={readOnly || o.recipe_id == null ? undefined : isDone(key)}
                        onTick={readOnly || o.recipe_id == null ? undefined : tick(key, { kind: 'craft', o, key })}
                        tickLabel={`I crafted ${recipe}`}
                        flashOn={`${o.qty}:${o.sell_price}`}
                        icon={<ItemIcon icon={o.icon} quality={o.quality} size="lg" />}
                        title={<ItemLink skuId={o.sku_id} name={o.name ?? `item ${o.item_id}`} quality={o.quality} showIcon={false} />}
                        chips={
                          <>
                            {o.recipe_id != null ? (
                              <Link to={`/crafting/${o.recipe_id}?house=${o.buy_house}`} onClick={(e) => e.stopPropagation()} title="Open the recipe">
                                <StrategyBadge o={o} />
                              </Link>
                            ) : (
                              <StrategyBadge o={o} />
                            )}
                            {o.replanned && (
                              <Chip variant="warn" title="As many as you hold the goods for: the budget, or the half of it for one item class, has no room for more">
                                resized
                              </Chip>
                            )}
                            <OthersBadge n={o.others} />
                          </>
                        }
                        sentence={
                          <>
                            Craft <b>{formatInt(o.qty)}</b>
                            {recipe !== o.name && <> × {recipe}</>}, list at <GoldAmount copper={o.sell_price} /> each
                            {elsewhere(o.sell_house)}
                          </>
                        }
                        spark={spark(o.sell_house, o.sku_id)}
                        cost={
                          <Figure sub="reagents">
                            <GoldAmount copper={o.buy_cost} />
                          </Figure>
                        }
                        profit={
                          <Figure
                            sub={
                              <>
                                conservative <GoldAmount copper={o.cons_profit} signed />
                              </>
                            }
                          >
                            <GoldAmount copper={o.exp_profit} signed />
                          </Figure>
                        }
                        confidence={<ConfidenceMeter value={o.confidence} />}
                      >
                        <OpportunityPlan o={o} readOnly={readOnly} onLogged={crafted(o, key)} />
                      </ActionRow>
                    )
                  })}
                </ul>
                {crafts.length === 0 && (
                  <Empty>
                    {mustWait(cooldowns, full)
                      ? 'Nothing to craft right now: a craft that passes the rules has to wait, and no other passes them or fits the budget.'
                      : 'Nothing to craft right now: no craft is left that passes the rules and fits the budget.'}{' '}
                    The{' '}
                    <Link to="/crafting" className="text-accent-ink hover:underline">
                      Crafting page
                    </Link>{' '}
                    lists every recipe; your professions are set in Settings.
                  </Empty>
                )}
                {waits.length > 0 && <Empty testid="plan-waits">{waits.join(' ')}</Empty>}
              </div>
            </>
          )}

          <div data-testid="plan-sells">
            <SectionHead title="Sell" count={sells.length === 1 ? '1 position' : `${sells.length} positions`} />
            <ul>
              {sellRows.map((s) => {
                const key = sellKey(s)
                const a = s.advice
                const name = s.name ?? `sku ${s.sku_id}`
                return (
                  <ActionRow
                    key={key}
                    rowKey={key}
                    done={readOnly ? undefined : isDone(key)}
                    onTick={readOnly ? undefined : tick(key, { kind: 'sell', p: s, key })}
                    tickLabel={`I sold ${name}`}
                    flashOn={`${s.qty}:${a?.option?.name}:${a?.option?.price}`}
                    icon={<ItemIcon icon={s.icon} quality={s.quality} size="lg" />}
                    title={<ItemLink skuId={s.sku_id} name={name} quality={s.quality} suffix={s.suffix_name} showIcon={false} />}
                    chips={a?.flags.map((f) => (
                      <Chip key={f} variant={f === 'below_cost' ? 'bad' : 'warn'} title={FLAG_LABEL[f]}>
                        {ADVICE_FLAG[f] ?? flagLabel(f)}
                      </Chip>
                    ))}
                    sentence={
                      a?.option ? (
                        <>
                          {adviceLabel(a)} <GoldAmount copper={a.option.price} />
                          {a.option.duration != null && <> · {durationLabel(a.option.duration)}</>} · {heldOf(s)}
                          {elsewhere(s.house_id)}
                        </>
                      ) : (
                        <>
                          {a?.reason ?? 'No advice yet'} · {heldOf(s)}
                          {elsewhere(s.house_id)}
                        </>
                      )
                    }
                    spark={spark(s.house_id, s.sku_id)}
                    cost={
                      <Figure sub="avg cost">
                        <GoldAmount copper={s.avg_cost} />
                      </Figure>
                    }
                    profit={
                      <Figure sub="expected">
                        <GoldAmount copper={a?.profit} signed />
                      </Figure>
                    }
                  >
                    <SellDetail p={s} onSold={readOnly ? undefined : () => setForm({ kind: 'sell', p: s, key })} />
                  </ActionRow>
                )
              })}
            </ul>
            {sells.length > SALES_A_DAY && (
              <Button size="sm" variant="ghost" className="mx-1 mt-1 md:mx-2" aria-expanded={allSells} onClick={() => setAllSells((all) => !all)}>
                {allSells ? `Show the best ${SALES_A_DAY} only` : `Show all ${formatInt(sells.length)}`}
              </Button>
            )}
            {sells.length === 0 && (
              <Empty>{kept.length > 0 ? 'Nothing to sell: what you hold is kept for your crafts.' : 'No open positions. Log a buy, or enter what you hold on the Inventory page.'}</Empty>
            )}
            {keptTexts(kept, home).map((text) => (
              <Empty key={text} testid="plan-kept">
                {text}
              </Empty>
            ))}
          </div>
          {!p.needs_budget && buys.length === 0 && crafts.length === 0 && <ReadinessNote className="px-3 pt-2 md:px-4" />}
        </Card>
      )}

      {form?.kind === 'buy' && <TradeDialog init={boughtInit(form.o)} onClose={() => setForm(null)} onSaved={() => done.set(form.key, true)} />}
      {form?.kind === 'craft' && form.o.recipe_id != null && (
        <CraftDialog
          recipeId={form.o.recipe_id}
          recipe={form.o.details.recipe ?? form.o.name ?? 'recipe'}
          house={form.o.buy_house}
          crafts={form.o.qty}
          oppId={form.o.opp_id}
          onClose={() => setForm(null)}
          onSaved={crafted(form.o, form.key)}
        />
      )}
      {form?.kind === 'sell' && <TradeDialog init={soldInit(form.p)} onClose={() => setForm(null)} onSaved={() => done.set(form.key, true)} />}
    </div>
  )
}
