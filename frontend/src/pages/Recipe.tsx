import { Table } from '@/components/ui/table'
import { tok } from '@/lib/theme'
import type { EChartsOption } from 'echarts'
import { AlertTriangle, Check, ClipboardList, Clock } from 'lucide-react'
import { Fragment, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { Chart, GOLD_AXIS, goldTip } from '@/components/Chart'
import { ConfidenceMeter, Estimated, NotEnoughHistory } from '@/components/Confidence'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader, SectionBar } from '@/components/Layout'
import { CraftDialog } from '@/components/TradeForm'
import { ShoppingTable } from '@/components/OpportunityPlan'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import type { CraftPart, RecipeDetail, RecipeItem, ShoppingLine } from '@/lib/api'
import { SOURCE_LABEL, STOP_LABEL, formatCooldown, formatYield, makeOrBuy, paybackText, skillText, waitTexts } from '@/lib/crafting'
import { formatGold, formatInt, formatPct, formatRate } from '@/lib/format'
import { durationLabel, flagLabel, formatDaysToSell, houseName, shoppingText } from '@/lib/opportunities'
import { useRecipe } from '@/lib/queries'

const SECTIONS = [
  { id: 'rec-product', label: 'Product' },
  { id: 'rec-profit', label: 'Profit' },
  { id: 'rec-reagents', label: 'Reagents' },
  { id: 'rec-curve', label: 'Cost curve' },
  { id: 'rec-shopping', label: 'Shopping list' },
]

function Fact({ label, children, title }: { label: string; children: React.ReactNode; title?: string }) {
  return (
    <div className="flex flex-col gap-0.5" title={title}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="tabular">{children}</dd>
    </div>
  )
}

function Item({ item, id, className }: { item: RecipeItem | null | undefined; id: number; className?: string }) {
  if (!item || item.sku_id == null) return <span className={className}>{item?.name ?? `item ${id}`}</span>
  return <ItemLink skuId={item.sku_id} name={item.name ?? `item ${id}`} quality={item.quality} icon={item.icon} className={className} />
}

/** One reagent line and, for a sub-craft, its own reagents indented below it. */
function PartRows({ part, d, perCraft, depth = 0 }: { part: CraftPart; d: RecipeDetail; perCraft?: number; depth?: number }) {
  const item = d.items[String(part.item_id)]
  const mob = makeOrBuy(part)
  const sub = part.source === 'craft' ? (part.parts ?? []) : []
  return (
    <>
      <tr className="border-t border-line/50 align-top">
        <td className="py-1.5 pr-3" style={{ paddingLeft: depth * 20 }}>
          <Item item={item} id={part.item_id} className="max-w-60" />
          {depth === 0 &&
            d.reagents
              .find((g) => g.item_id === part.item_id)
              ?.made_by.filter((m) => m.recipe_id !== d.recipe.recipe_id)
              .slice(0, 3)
              .map((m) => (
                <div key={m.recipe_id} className="text-xs text-muted">
                  made by{' '}
                  <Link to={`/crafting/${m.recipe_id}?house=${d.house}`} className="underline">
                    {m.name}
                  </Link>{' '}
                  ({m.profession})
                </div>
              ))}
        </td>
        <td className="tabular py-1.5 pr-3 text-right">{perCraft != null ? formatInt(perCraft) : ''}</td>
        <td className="tabular py-1.5 pr-3 text-right">{formatInt(part.qty)}</td>
        <td className="py-1.5 pr-3">
          {part.source ? (
            <>
              {SOURCE_LABEL[part.source]}
              {part.source === 'craft' && part.crafts ? <span className="text-muted"> ({formatInt(part.crafts)}×)</span> : null}
            </>
          ) : (
            <span className="text-neg">none</span>
          )}
        </td>
        <td className="py-1.5 pr-3 text-right">
          <GoldAmount copper={part.unit_cost == null ? null : Math.round(part.unit_cost)} />
        </td>
        <td className="py-1.5 pr-3 text-right">
          <GoldAmount copper={part.cost} />
        </td>
        <td className="py-1.5 pr-3 text-right">{part.limit != null ? <GoldAmount copper={part.limit} /> : '–'}</td>
        <td className="py-1.5 text-xs">
          {mob.options.length > 1 ? (
            <span className="flex flex-col">
              {mob.options.map((o, i) => (
                <span key={o.source} className={i === 0 ? 'text-pos' : 'text-muted'}>
                  {SOURCE_LABEL[o.source]} <GoldAmount copper={o.cost} />
                </span>
              ))}
              <span className="text-muted">saves {formatGold(mob.saving ?? 0)}</span>
            </span>
          ) : (
            <span className="text-muted">{part.source ? 'only source' : 'not enough listed'}</span>
          )}
        </td>
      </tr>
      {sub.map((p) => (
        <PartRows key={`${p.item_id}-${depth + 1}`} part={p} d={d} depth={depth + 1} />
      ))}
    </>
  )
}

export function curveOption(curve: [number, number | null, number | null, number | null][], best: number): EChartsOption {
  const pts = curve.filter((c) => c[1] != null)
  const series = (name: string, i: 1 | 2 | 3, extra: object = {}) => ({
    name,
    type: 'line' as const,
    showSymbol: pts.length < 30,
    data: pts.map((c) => [c[0], c[i]]),
    ...extra,
  })
  return {
    tooltip: { trigger: 'axis', valueFormatter: goldTip },
    legend: { data: ['Cost', 'Revenue', 'Profit'] },
    xAxis: { type: 'value', name: 'crafts', nameLocation: 'middle', nameGap: 24, minInterval: 1, min: 1 },
    yAxis: GOLD_AXIS,
    grid: { top: 48, right: 40, bottom: 28 },
    series: [
      series('Cost', 1),
      series('Revenue', 2),
      series('Profit', 3, {
        lineStyle: { width: 3 },
        markLine: best
          ? { symbol: 'none', label: { formatter: `best ${best}`, position: 'end', color: tok('muted') }, lineStyle: { type: 'dashed', color: tok('muted') }, data: [{ xAxis: best }] }
          : undefined,
      }),
    ],
  }
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={!text}
      title="Plain text: Item name; quantity; max price"
      onClick={async () => {
        await navigator.clipboard.writeText(text)
        setDone(true)
        setTimeout(() => setDone(false), 2000)
      }}
    >
      {done ? <Check /> : <ClipboardList />} {done ? 'Copied' : 'Copy shopping list'}
    </Button>
  )
}

export function RecipePage() {
  const { recipeId } = useParams()
  const [params] = useSearchParams()
  const house = Number(params.get('house')) || null
  const q = useRecipe(Number(recipeId), house)
  const [crafted, setCrafted] = useState(false)

  const shopping: ShoppingLine[] = useMemo(() => {
    const d = q.data
    if (!d?.calc) return []
    return (d.opportunity ?? d.calc.details).shopping.map((s) => {
      const it = d.items[String(s.item_id)]
      return { ...s, name: it?.name, quality: it?.quality, icon: it?.icon, sku_id: it?.sku_id }
    })
  }, [q.data])

  if (q.isPending) return <div className="p-4 text-sm text-muted">Loading…</div>
  if (q.isError) return <p className="text-sm text-neg">Could not load the recipe: {String(q.error.message)}</p>
  const d = q.data
  const r = d.recipe
  const c = d.calc
  const det = c?.details
  const perCraft = new Map(d.reagents.map((g) => [g.item_id, g.qty]))
  const flags = det?.flags ?? []
  const best = c?.best_qty ?? 0
  const listed = d.opportunity?.qty ?? Math.max(1, best) // crafts the shopping list is for
  const full = d.cooldown?.full_until ? [{ recipe_id: r.recipe_id, recipe: r.name, made: d.cooldown.made, until: d.cooldown.full_until }] : []
  const waits = d.cooldown ? waitTexts([d.cooldown], full) : []

  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={r.name}>
        <div className="flex flex-wrap items-center gap-2">
          <SnapshotAge ts={c?.computed_at} label={`${houseName(d.house)} calculated`} />
          {r.crafted_item_id != null && (
            <Button size="sm" variant="outline" onClick={() => setCrafted(true)}>
              I crafted this
            </Button>
          )}
        </div>
      </PageHeader>
      {crafted && (
        <CraftDialog
          recipeId={r.recipe_id}
          recipe={r.name}
          house={d.house}
          yieldMin={r.yield_min}
          crafts={d.opportunity?.qty}
          oppId={d.opportunity?.opp_id}
          onClose={() => setCrafted(false)}
        />
      )}
      <div className="-mt-2 flex flex-wrap items-center gap-2 text-sm">
        <Badge variant="outline">{r.profession}</Badge>
        {r.category && <span className="text-muted">{r.category}</span>}
        {d.mine ? <Badge>your profession</Badge> : <span className="text-xs text-muted">not one of your professions</span>}
        {r.required_skill != null && (
          <Badge variant="outline" className={d.able === false ? 'text-neg' : undefined} title="From the recipe item's “Requires” line">
            {skillText(r.required_skill, d.able)}
          </Badge>
        )}
        <span className="text-muted">yield {formatYield(r.yield_min, r.yield_max)} per craft</span>
        {r.cooldown_s ? (
          <Badge variant="outline" className="text-warn" title="One craft per cooldown">
            <Clock className="size-3" /> cooldown {formatCooldown(r.cooldown_s)}
          </Badge>
        ) : null}
        <Link to={`/crafting?house=${d.house}`} className="ml-auto text-xs underline">
          All recipes
        </Link>
      </div>

      {!c || !det ? (
        <p className="text-sm text-muted">
          This recipe has not been calculated on {houseName(d.house)} (status {r.status}). Only the home house is calculated, after each snapshot.
        </p>
      ) : (
        <>
          <SectionBar sections={SECTIONS} />
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card id="rec-product" className="scroll-mt-28">
              <CardHeader>
                <CardTitle>Product</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3 text-sm">
                <div className="flex flex-wrap items-center gap-3">
                  {d.product && <Item item={d.product} id={d.product.item_id} />}
                  {d.product?.sku_id != null && (
                    <Link to={`/item/${d.product.sku_id}?house=${d.house}`} className="text-xs underline">
                      price chart
                    </Link>
                  )}
                </div>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3">
                  <Fact label="List at">
                    <GoldAmount copper={det.product.price} />
                  </Fact>
                  <Fact label="Fair value">{det.product.fv != null ? <GoldAmount copper={det.product.fv} /> : <NotEnoughHistory />}</Fact>
                  <Fact label="Tier">{det.product.tier ?? '–'}</Fact>
                  <Fact label="Sold per day">
                    {det.product.sold_per_day != null ? (
                      <>
                        {formatRate(det.product.sold_per_day)}
                        <Estimated />
                      </>
                    ) : (
                      '–'
                    )}
                  </Fact>
                  <Fact label="Lowest listed">
                    <GoldAmount copper={d.product?.min_price} />
                  </Fact>
                  <Fact label="Ahead of you" title="Units listed below your price">
                    {det.ahead != null ? formatInt(det.ahead) : '–'}
                  </Fact>
                  {det.sale && (
                    <>
                      <Fact label="Listing length">{durationLabel(det.sale.duration)}</Fact>
                      <Fact label="Sale chance per listing">{formatPct(det.sale.q)}</Fact>
                      <Fact label="Days to sell">
                        {formatDaysToSell(det.sale.days_to_sell)}
                        <Estimated />
                      </Fact>
                    </>
                  )}
                </dl>
              </CardContent>
            </Card>
            <Card id="rec-profit" className="scroll-mt-28">
              <CardHeader>
                <CardTitle>Profit</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3 text-sm">
                <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3">
                  <Fact label="Cost of one craft">
                    <GoldAmount copper={c.cost_one} />
                  </Fact>
                  <Fact label="Revenue of one craft" title="After the cut, times the expected yield">
                    <GoldAmount copper={c.revenue_one} />
                  </Fact>
                  <Fact label="Profit per craft">
                    <GoldAmount copper={c.profit_one} signed />
                  </Fact>
                  <Fact label="Best quantity">{formatInt(best)} crafts</Fact>
                  <Fact label="Total profit">
                    <GoldAmount copper={c.profit_total} signed />
                  </Fact>
                  <Fact label="Per day (2-day horizon)">
                    <GoldAmount copper={c.profit_per_day} signed />
                  </Fact>
                </dl>
                {det.today ? (
                  <p data-testid="today-estimate">
                    At today’s lowest listing, <GoldAmount copper={det.today.price} /> each: revenue{' '}
                    <GoldAmount copper={det.today.revenue_one} />, profit <GoldAmount copper={det.today.profit_one} signed /> per craft.{' '}
                    <span className="text-xs text-muted">An estimate without history: not a recommendation.</span>
                  </p>
                ) : (
                  <p className="text-xs text-muted">The product is not listed on this house today.</p>
                )}
                {det.stop && (
                  <p className="text-muted">
                    {best > 0 ? `Stops at ${formatInt(best)} crafts: ` : 'No craft recommended: '}
                    {STOP_LABEL[det.stop]}.
                  </p>
                )}
                {d.opportunity ? (
                  <div className="rounded-md border border-pos/40 bg-pos/10 px-3 py-2">
                    In today’s recommendations: craft {formatInt(d.opportunity.qty)}, expected <GoldAmount copper={d.opportunity.exp_profit} signed />,
                    conservative <GoldAmount copper={d.opportunity.cons_profit} signed /> ({formatPct(d.opportunity.roi)} return).{' '}
                    <span className="inline-flex items-center gap-1">
                      Confidence <ConfidenceMeter value={d.opportunity.confidence} />
                    </span>
                  </div>
                ) : (
                  best > 0 &&
                  (waits.length ? (
                    <p className="text-xs text-muted">Not in today’s recommendations. {waits.join(' ')}</p>
                  ) : (
                    <p className="text-xs text-muted">
                      Not in today’s recommendations: it misses a rule of your risk profile (minimum profit or return, the product’s tier or
                      history), the conservative case loses money, or vendors sell the product for less.
                    </p>
                  ))
                )}
                {d.payback && (
                  <p>
                    The recipe item{' '}
                    <ItemLink skuId={d.payback.sku_id} name={d.payback.name} quality={d.payback.quality} icon={d.payback.icon} className="max-w-60" /> is
                    listed at <GoldAmount copper={d.payback.min_price} />: it pays for itself after {paybackText(d.payback.crafts_to_pay_back)}.
                  </p>
                )}
              </CardContent>
            </Card>
          </div>

          {flags.length > 0 && (
            <ul className="flex flex-col gap-1 text-sm">
              {flags.map((f) => (
                <li key={f} className="flex items-start gap-1.5 text-warn">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                  {f === 'cooldown' ? `Cooldown ${formatCooldown(r.cooldown_s)}: the best quantity counts two days, the recommendation one craft per character.` : flagLabel(f)}
                </li>
              ))}
            </ul>
          )}

          <Card id="rec-reagents" className="scroll-mt-28">
            <CardHeader>
              <CardTitle>Reagents {best > 0 ? `for ${formatInt(best)} crafts` : 'for one craft'}</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <Table cards className="w-full text-sm md:min-w-[760px]" data-testid="reagents">
                <thead className="text-xs text-muted">
                  <tr>
                    <th className="py-1 pr-3 text-left font-normal">Reagent</th>
                    <th className="py-1 pr-3 text-right font-normal">Per craft</th>
                    <th className="py-1 pr-3 text-right font-normal">Needed</th>
                    <th className="py-1 pr-3 text-left font-normal">Source</th>
                    <th className="py-1 pr-3 text-right font-normal">Unit cost</th>
                    <th className="py-1 pr-3 text-right font-normal">Total</th>
                    <th className="py-1 pr-3 text-right font-normal">Limit</th>
                    <th className="py-1 text-left font-normal">Make or buy</th>
                  </tr>
                </thead>
                <tbody>
                  {det.reagents.map((p) => (
                    <Fragment key={p.item_id}>
                      <PartRows part={p} d={d} perCraft={perCraft.get(p.item_id)} />
                    </Fragment>
                  ))}
                </tbody>
              </Table>
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card id="rec-curve" className="scroll-mt-28">
              <CardHeader>
                <CardTitle
                  infoTo="/help/crafting"
                  info="Each extra craft buys dearer reagents and lists more units against the same buyers; the best quantity is the last craft that still adds profit."
                >
                  Cost curve
                </CardTitle>
              </CardHeader>
              <CardContent>
                {det.curve.filter((x) => x[1] != null).length >= 2 ? (
                  <Chart option={curveOption(det.curve, best)} height={260} />
                ) : (
                  <p className="text-sm text-muted">Fewer than two crafts can be priced, so there is no curve to draw.</p>
                )}
              </CardContent>
            </Card>
            <Card id="rec-shopping" className="scroll-mt-28">
              <CardHeader className="flex-row items-center justify-between gap-2">
                <CardTitle
                  infoTo="/help/crafting"
                  info="Limit = the highest price paid for that reagent in today’s books. Buy at or below it; the book may have moved since the snapshot."
                >
                  Shopping list for {formatInt(listed)} {listed === 1 ? 'craft' : 'crafts'}
                </CardTitle>
                <CopyButton text={shoppingText(shopping)} />
              </CardHeader>
              <CardContent className="text-sm">
                {shopping.length ? <ShoppingTable lines={shopping} heading={false} /> : <p className="text-muted">Nothing to buy.</p>}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
