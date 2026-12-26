import type { ColumnDef } from '@tanstack/react-table'
import { AlertTriangle } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Chart } from '@/components/Chart'
import { NotEnoughHistory } from '@/components/Confidence'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { PageHeader } from '@/components/Layout'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Segmented } from '@/components/ui/tabs'
import type { Backtest, BacktestGroup, BacktestListRow, BacktestPart, ModelQuality, Profile } from '@/lib/api'
import { formatGold, formatInt, formatPct, formatTime } from '@/lib/format'
import { certainOnly, chanceRange, daysRange, durationLabel, groupName, keyName, MIN_BUCKET, newestStandard, PART_LABEL, PROFILE_LABEL, runLabel } from '@/lib/model'
import { houseName } from '@/lib/opportunities'
import { useBacktest, useBacktests, useModelQuality } from '@/lib/queries'
import { tok } from '@/lib/theme'

const PROFILES = (Object.keys(PROFILE_LABEL) as Profile[]).map((value) => ({ value, label: PROFILE_LABEL[value] }))
const PARTS = (Object.keys(PART_LABEL) as BacktestPart[]).map((value) => ({ value, label: PART_LABEL[value] }))
// Predicted and realized keep their colours in every chart of the page. The pair stays
// apart for colour-blind readers (the theme's purple and blue do not).
const REALIZED = tok('chart-line')
const PREDICTED = tok('sell')

const goldTip = (v: unknown) => (typeof v === 'number' ? formatGold(Math.round(v * 10_000)) : '–')
const pctTip = (v: unknown) => (typeof v === 'number' ? `${Math.round(v)}%` : '–')

function Figure({ label, children, note }: { label: string; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="flex min-w-32 flex-col gap-0.5">
      <span className="text-label font-medium text-muted">{label}</span>
      <span className="tabular text-big">{children}</span>
      {note && <span className="text-label text-muted">{note}</span>}
    </div>
  )
}

/** A share of trades, or the reason it is not shown. `overdue` only where the unsold ones count. */
function Share({ g, min, value }: { g: { closed: number; overdue?: number }; min: number; value: React.ReactNode }) {
  const n = g.closed + (g.overdue ?? 0)
  if (n >= min) return <>{value}</>
  return (
    <span className="text-muted" title={`Needs ${min} finished${g.overdue ? ' or late' : ''} trades; this has ${n}`}>
      too few
    </span>
  )
}

function Preliminary({ run }: { run: Backtest }) {
  if (!run.metrics.preliminary) return null
  return (
    <p className="flex items-start gap-2 text-sm text-warn" data-testid="preliminary">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      <span>
        Preliminary: {Math.floor(run.metrics.days)} days of prices. A result needs at least 21, and until then nothing here changes a recommendation.
      </span>
    </p>
  )
}

function Equity({ run }: { run: Backtest }) {
  const pts = run.metrics.equity
  const option = useMemo(
    () => ({
      color: [REALIZED, tok('muted')],
      tooltip: { trigger: 'axis' as const, valueFormatter: goldTip },
      grid: { left: 4, right: 12, top: 36, bottom: 4 },
      xAxis: { type: 'time' as const },
      yAxis: { type: 'value' as const, scale: true, axisLabel: { formatter: (v: number) => `${v.toLocaleString('en-US')} g` } },
      series: [
        {
          name: 'Gold and stock',
          type: 'line' as const,
          showSymbol: false,
          data: pts.map(([ts, cash, stock]) => [ts, (cash + stock) / 10_000]),
          markLine: {
            silent: true,
            symbol: 'none',
            label: { formatter: 'budget', position: 'insideStartTop' as const, color: tok('muted') },
            lineStyle: { color: tok('muted', 0.5), type: 'dashed' as const, width: 1 },
            data: [{ yAxis: run.metrics.budget / 10_000 }],
          },
        },
        { name: 'Gold', type: 'line' as const, showSymbol: false, lineStyle: { type: 'dashed' as const, width: 1.5 }, data: pts.map(([ts, cash]) => [ts, cash / 10_000]) },
      ],
    }),
    [pts, run.metrics.budget],
  )
  if (pts.length < 2) return null
  return <Chart height={240} option={option} />
}

/** What would have happened: the headline numbers of the run and its curve. */
function Result({ run, certain }: { run: Backtest; certain?: BacktestListRow }) {
  const all = run.metrics.parts.all.total
  return (
    <Card data-testid="model-result">
      <CardHeader>
        <CardTitle
          infoTo="/help/model"
          info="A simulated player follows every plan of the daily plan, one hour late, on the recorded prices. Stock left at the end counts at what it would fetch now, after the cut."
        >
          Following the {PROFILE_LABEL[run.profile].toLowerCase()} advice with <GoldAmount copper={run.budget} />
        </CardTitle>
        <p className="text-label text-muted">
          {houseName(run.home)}, {formatTime(run.start)} to {formatTime(run.until)}
          {run.metrics.items != null && <>, {formatInt(run.metrics.items)} items</>}
          {run.own_recipes && ', crafting with your professions'}
        </p>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <Preliminary run={run} />
        <div className="flex flex-wrap gap-x-10 gap-y-4">
          <Figure label="Realized profit" note={`${formatInt(all.closed)} finished trades`}>
            <GoldAmount copper={all.profit} signed />
          </Figure>
          <Figure
            label="Unsold at the end"
            note={
              <>
                bought for <GoldAmount copper={all.open_cost} />
              </>
            }
          >
            <GoldAmount copper={all.open_value} />
          </Figure>
          <Figure label="Trades that made money" note={`of ${formatInt(all.closed + all.overdue)}, ${formatInt(all.overdue)} of them never sold in time`}>
            <Share g={all} min={run.min_trades} value={formatPct(all.hit_rate, 0)} />
          </Figure>
          <Figure label="Listings that expired" note={`of ${formatInt(all.postings)}`}>
            {all.postings >= run.min_trades ? formatPct(all.expired, 0) : <span className="text-muted">too few</span>}
          </Figure>
        </div>
        {certain && (
          <p className="max-w-3xl text-sm text-muted" data-testid="certain-only">
            Most sales are estimates. Counting only the sales that are certain, the same advice realized{' '}
            <GoldAmount copper={certain.total.profit} signed /> on {formatInt(certain.total.closed)} finished trades, with stock worth{' '}
            <GoldAmount copper={certain.total.open_value} /> left. Read that as the floor: the estimated sales that are real come on top.
          </p>
        )}
        <Equity run={run} />
      </CardContent>
    </Card>
  )
}

/** The unsold trades, and how many of them count as no profit. */
function UnsoldCount({ g }: { g: BacktestGroup }) {
  if (!g.overdue) return <>{formatInt(g.open)}</>
  return (
    <span title={`${formatInt(g.overdue)} of them unsold long after the planned time: they count as trades that made no money`}>
      {formatInt(g.open)} <span className="text-muted">({formatInt(g.overdue)} late)</span>
    </span>
  )
}

function Groups({ run }: { run: Backtest }) {
  const [part, setPart] = useState<BacktestPart>('test')
  const min = run.min_trades
  const groups = run.metrics.parts[part].groups
  const columns = useMemo<ColumnDef<BacktestGroup, unknown>[]>(
    () => [
      { id: 'name', header: 'Strategy', accessorFn: groupName },
      { id: 'closed', header: 'Finished', accessorKey: 'closed', meta: { numeric: true }, cell: (c) => formatInt(c.getValue() as number) },
      { id: 'open', header: 'Unsold', accessorKey: 'open', meta: { numeric: true, label: 'Trades with units left at the end' }, cell: ({ row: { original: g } }) => <UnsoldCount g={g} /> },
      {
        id: 'hit',
        header: 'Made money',
        accessorFn: (g) => g.hit_rate,
        meta: { numeric: true },
        cell: ({ row: { original: g } }) => <Share g={g} min={min} value={formatPct(g.hit_rate, 0)} />,
      },
      { id: 'profit', header: 'Realized', accessorKey: 'profit', meta: { numeric: true }, cell: (c) => <GoldAmount copper={c.getValue() as number} signed /> },
      { id: 'roi', header: 'Return', accessorFn: (g) => g.roi, meta: { numeric: true }, cell: ({ row: { original: g } }) => <Share g={{ closed: g.closed }} min={min} value={formatPct(g.roi, 0)} /> },
      {
        id: 'days',
        header: 'Days to sell',
        accessorFn: (g) => g.median_days,
        meta: { numeric: true, label: 'Median days of the finished trades' },
        cell: ({ row: { original: g } }) => <Share g={{ closed: g.closed }} min={min} value={g.median_days?.toFixed(1) ?? '–'} />,
      },
      {
        id: 'fill',
        header: 'Still there',
        accessorFn: (g) => g.fill_share,
        meta: { numeric: true, label: 'Share of a planned purchase still listed an hour later' },
        cell: ({ row: { original: g } }) => (
          <span title={`${formatInt(g.orders)} orders`}>{g.orders >= min ? formatPct(g.fill_share, 0) : <span className="text-muted">too few</span>}</span>
        ),
      },
      {
        id: 'left',
        header: 'Unsold stock',
        accessorFn: (g) => g.unrealized,
        meta: { numeric: true, label: 'What the unsold stock would fetch, less its cost' },
        cell: ({ row: { original: g } }) => <GoldAmount copper={g.unrealized} signed />,
      },
    ],
    [min],
  )
  return (
    <Card data-testid="model-groups">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
        <CardTitle
          infoTo="/help/model#per-strategy"
          info={`The reported part is the last ${Math.round((1 - run.tune_share) * 100)}% of the days: settings are only ever tuned on the days before it. “Without pauses” leaves out trades of the 12 hours after a gap in the snapshots.`}
        >
          Per strategy and tier
        </CardTitle>
        <Segmented value={part} onChange={setPart} options={PARTS as { value: BacktestPart; label: string }[]} label="Part of the window" />
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <DataTable columns={columns} data={groups} showFilter={false} pageSize={20} initialSorting={[{ id: 'profit', desc: true }]} getRowId={groupName} empty="No trades in this part." />
        {groups.some((g) => g.strategy === 'route') && (
          <p className="max-w-3xl text-sm text-muted">
            Cross-house trades go through Blackwater. The simulation sells from the tool&rsquo;s own estimate of what sells there, so it cannot show whether items really
            sell on Blackwater at these prices. Only listing a few does.
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** Two bars per bucket, predicted and realized, with the sample size under each. A bucket
 * of few trades is pale: its bar can be one lucky sale. */
function Pairs({ rows, unit, tip }: { rows: { label: string; n: number; predicted: number; realized: number | null }[]; unit: string; tip: (v: unknown) => string }) {
  const option = useMemo(
    () => ({
      tooltip: { trigger: 'axis' as const, axisPointer: { type: 'shadow' as const }, valueFormatter: tip },
      grid: { left: 4, right: 4, top: 40, bottom: 4 },
      xAxis: { type: 'category' as const, data: rows.map((r) => `${r.label}\n${formatInt(r.n)} trades`), axisLabel: { interval: 0, hideOverlap: false, lineHeight: 15 } },
      yAxis: { type: 'value' as const, axisLabel: { formatter: `{value}${unit}` } },
      series: (
        [
          ['Predicted', PREDICTED, rows.map((r) => r.predicted)],
          ['Realized', REALIZED, rows.map((r) => r.realized)],
        ] as const
      ).map(([name, color, data]) => ({
        name,
        type: 'bar' as const,
        data: data.map((value, i) => (rows[i].n < MIN_BUCKET ? { value, itemStyle: { opacity: 0.35 } } : { value })),
        barMaxWidth: 22,
        barGap: '12%',
        itemStyle: { color, borderRadius: [4, 4, 0, 0] },
      })),
    }),
    [rows, unit, tip],
  )
  return <Chart height={230} option={option} />
}

function Calibration({ run }: { run: Backtest }) {
  const c = run.metrics.calibration
  const chances = useMemo(() => c.q.map((b) => ({ label: chanceRange(b.bucket), n: b.n, predicted: b.predicted * 100, realized: b.realized * 100 })), [c.q])
  const days = useMemo(() => c.days.map((b) => ({ label: daysRange(b), n: b.n, predicted: b.predicted, realized: b.realized })), [c.days])
  const unsold = c.days.reduce((a, b) => a + b.open, 0)
  if (c.profit.n < run.min_trades)
    return (
      <Card>
        <CardHeader>
          <CardTitle>Predicted against realized</CardTitle>
        </CardHeader>
        <CardContent>
          <NotEnoughHistory need={`${run.min_trades} finished trades, has ${c.profit.n}`} />
        </CardContent>
      </Card>
    )
  return (
    <Card data-testid="model-calibration">
      <CardHeader>
        <CardTitle infoTo="/help/model#predicted-against-realized" info="What the plans said when they were bought, against what happened, over the whole window. Bars of equal height mean the prediction was right.">
          Predicted against realized
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        <div className="flex flex-wrap gap-x-10 gap-y-4">
          <Figure label="Expected profit">
            <GoldAmount copper={c.profit.expected} signed />
          </Figure>
          <Figure label="Conservative profit">
            <GoldAmount copper={c.profit.conservative} signed />
          </Figure>
          <Figure label="Realized profit" note={`the same ${formatInt(c.profit.n)} finished trades`}>
            <GoldAmount copper={c.profit.realized} signed />
          </Figure>
        </div>
        <div className="grid gap-6 lg:grid-cols-2">
          <section>
            <h3 className="mb-1 text-sm font-medium">Units sold by the first listing, by predicted sale chance</h3>
            <Pairs rows={chances} unit="%" tip={pctTip} />
          </section>
          <section>
            <h3 className="mb-1 text-sm font-medium">Median days to sell, by predicted days</h3>
            <Pairs rows={days} unit=" d" tip={(v) => (typeof v === 'number' ? v.toFixed(2) : '–')} />
            {unsold > 0 && <p className="mt-1 text-label text-muted">{formatInt(unsold)} unsold trades are not in the realized days: the real numbers are longer.</p>}
          </section>
        </div>
        {[...c.q, ...c.days].some((b) => b.n < MIN_BUCKET) && <p className="-mt-3 text-label text-muted">Pale bars stand for fewer than {MIN_BUCKET} trades: do not read much into them.</p>}
        {c.duration.length > 0 && (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Listing length</TableHead>
                  <TableHead className="text-right">First listings</TableHead>
                  <TableHead className="text-right">Sale chance, predicted</TableHead>
                  <TableHead className="text-right">realized</TableHead>
                  <TableHead className="text-right">Days to sell, predicted</TableHead>
                  <TableHead className="text-right">realized</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {c.duration.map((d) => (
                  <TableRow key={d.minutes}>
                    <TableCell>{durationLabel(d.minutes)}</TableCell>
                    <TableCell className="tabular text-right">{formatInt(d.n)}</TableCell>
                    {d.n < MIN_BUCKET ? (
                      <TableCell colSpan={4} className="text-right text-muted">
                        too few
                      </TableCell>
                    ) : (
                      <>
                        <TableCell className="tabular text-right">{formatPct(d.predicted_q, 0)}</TableCell>
                        <TableCell className="tabular text-right">{formatPct(d.realized_q, 0)}</TableCell>
                        <TableCell className="tabular text-right">{d.predicted_days.toFixed(2)}</TableCell>
                        <TableCell className="tabular text-right">{d.realized_days?.toFixed(2) ?? '–'}</TableCell>
                      </>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function TrackCard({ q }: { q: ModelQuality }) {
  const applied = q.track.applied[q.profile]
  const rows = Object.entries(applied?.factors ?? {})
  return (
    <Card data-testid="model-track">
      <CardHeader>
        <CardTitle infoTo="/help/model#track-record" info="A strategy and tier whose trades often made money gets more confidence, one that rarely did gets less, and one that lost money is switched off.">
          Track record in the recommendations
        </CardTitle>
      </CardHeader>
      <CardContent>
        {!applied ? (
          <p className="max-w-3xl text-sm text-muted">
            Not used yet: every strategy counts the same. It takes a backtest over {q.track.min_days} days or more, and {q.track.min_trades} finished or late trades for each strategy
            and tier.
          </p>
        ) : (
          <>
            <p className="mb-2 text-sm text-muted">
              {PROFILE_LABEL[q.profile]}, from a backtest over {Math.floor(applied.days)} days, in use since {formatTime(applied.applied_at)}.
            </p>
            <ul className="flex flex-col gap-1.5 text-sm">
              {rows.map(([key, f]) => (
                <li key={key} className="flex flex-wrap items-center gap-2">
                  <span>{keyName(key)}</span>
                  {f.off ? (
                    <Badge variant="bad">switched off: lost money</Badge>
                  ) : f.closed + f.overdue < q.track.min_trades ? (
                    <Badge variant="outline">unchanged: {f.closed + f.overdue} finished{f.overdue > 0 && ' or late'} trades</Badge>
                  ) : (
                    <Badge variant="outline">
                      confidence × {f.factor.toFixed(2)}, {formatPct(f.hits / (f.closed + f.overdue), 0)} of {f.closed + f.overdue} made money
                    </Badge>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  )
}

const VERDICTS = [
  ['match', 'seen at your price'],
  ['too_dear', 'seen, but only dearer'],
  ['too_cheap', 'seen, but only cheaper'],
  ['not_sold', 'seen leaving, not counted as sold'],
  ['nothing', 'not seen at all'],
] as const

function SalesCard({ q }: { q: ModelQuality }) {
  const s = q.sales_check
  return (
    <Card data-testid="model-sales">
      <CardHeader>
        <CardTitle
          infoTo="/help/model#the-sales-estimate"
          info="Blizzard publishes no sales, so the tool infers them. Sales logged in the ledger are the only check: for each one, did the tool see that item sell at about that price in the day before?"
        >
          The sales estimate against real sales
        </CardTitle>
      </CardHeader>
      <CardContent className="text-sm">
        {!s.enough || !s.verdicts ? (
          <p className="max-w-3xl text-muted">
            <b className="tabular text-text">{s.n}</b> of the {s.needed} logged sales this needs. Every auction sale in the ledger counts, with the time it was sold; those of
            one item at one price on one day count as one. All users&rsquo; sales count together.
          </p>
        ) : (
          <>
            <p className="mb-2">
              <b className="tabular">{formatPct(s.matched, 0)}</b> of {formatInt(s.n)} logged sales were seen by the tool. For {formatPct(s.low, 0)} it saw fewer units sold than
              the user alone sold.
            </p>
            <ul className="flex flex-col gap-1 text-muted">
              {VERDICTS.map(([k, text]) => (
                <li key={k}>
                  <span className="tabular text-text">{formatInt(s.verdicts?.[k] ?? 0)}</span> {text}
                </li>
              ))}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  )
}

const HORIZONS = [
  ['6', '6 hours'],
  ['24', '1 day'],
  ['72', '3 days'],
  ['168', '1 week'],
] as const

function ForecastCard({ q }: { q: ModelQuality }) {
  const f = q.forecast
  const rows = f.houses.flatMap((h) =>
    Object.entries(h.tiers ?? {})
      .filter(([tier]) => tier !== 'D')
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([tier, by]) => ({ key: `${h.house_id}${tier}`, house: h.house_id, tier, by })),
  )
  return (
    <Card data-testid="model-forecast">
      <CardHeader>
        <CardTitle
          infoTo="/help/model#the-price-forecast"
          info={`The forecast gives a band that should hold ${Math.round(f.target * 100)}% of the later prices. Between ${Math.round(f.low * 100)}% and ${Math.round(f.high * 100)}% is fine; outside it the band is widened or narrowed. “Skill”: the forecast beat “the price stays as it is”.`}
        >
          The price forecast
        </CardTitle>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <NotEnoughHistory need="a week of forecasts whose outcome is known" />
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>House and tier</TableHead>
                  {HORIZONS.map(([h, label]) => (
                    <TableHead key={h} className="text-right">
                      {label} ahead
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.key}>
                    <TableCell className="whitespace-nowrap">
                      {houseName(r.house)}, tier {r.tier}
                    </TableCell>
                    {HORIZONS.map(([h]) => {
                      const e = r.by[h]
                      if (!e || e.n < f.min_n)
                        return (
                          <TableCell key={h} className="text-right text-muted" title={`${e?.n ?? 0} forecasts; needs ${f.min_n}`}>
                            too few
                          </TableCell>
                        )
                      const fine = e.coverage >= f.low && e.coverage <= f.high
                      return (
                        <TableCell key={h} className="tabular text-right whitespace-nowrap" title={`${formatInt(e.n)} forecasts`}>
                          <span className={fine ? undefined : 'text-warn'}>
                            {formatPct(e.coverage, 0)} in the band{fine ? '' : ', corrected'}
                          </span>
                          <span className="block text-label text-muted">
                            {e.skill ? 'skill' : 'no skill'}, {formatInt(e.n)} forecasts
                          </span>
                        </TableCell>
                      )
                    })}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function Assumptions({ q }: { q: ModelQuality }) {
  const p = q.parameters
  return (
    <Card data-testid="model-assumptions">
      <CardHeader>
        <CardTitle infoTo="/help/model#what-the-simulation-assumes">What the simulation assumes</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="flex max-w-3xl list-disc flex-col gap-1.5 pl-5 text-sm text-muted">
          <li>Your trades do not move the market: a buyer who bought in the past still buys, and nobody undercuts you because of you.</li>
          <li>The inferred sales are real sales.</li>
          <li>You act one snapshot late, about an hour, every hour of the day and night. Nobody plays like that, so read the trades as a sample of the advice, not as an income.</li>
          <li>Of the sales at your price, half go to you for single items and all of them for stackable goods, after everything listed cheaper is sold.</li>
          <li>Trips between the houses take no time and cost nothing.</li>
        </ul>
        <p className="mt-3 max-w-3xl text-sm text-muted">
          Settings in use: a listing is expected to take <span className="tabular text-text">{p.competition}</span> times as long to sell as the sales rate alone says; the
          conservative case counts on <span className="tabular text-text">{formatPct(p.stale_fill, 0)}</span> of the units still being there; minimum return{' '}
          {PROFILES.map(({ value, label }, i) => (
            <span key={value}>
              {i > 0 && ', '}
              <span className="tabular text-text">{formatPct(p.min_roi[value], 0)}</span> {String(label).toLowerCase()}
            </span>
          ))}
          .
        </p>
      </CardContent>
    </Card>
  )
}

export function ModelPage() {
  const list = useBacktests()
  const quality = useModelQuality()
  const [picked, setPicked] = useState<Profile | null>(null)
  const [runId, setRunId] = useState<number | null>(null)
  const q = quality.data
  const rows = list.data?.rows ?? []
  const profile = picked ?? q?.profile ?? 'balanced'
  const newest = q ? newestStandard(rows, profile, q.home_house, q.trade_blackwater) : undefined
  const shown = runId ?? newest?.run_id
  const run = useBacktest(shown)
  const loading = list.isPending || quality.isPending
  return (
    <>
      <PageHeader title="Model">
        <Segmented
          value={profile}
          onChange={(p) => {
            setPicked(p)
            setRunId(null)
          }}
          options={PROFILES}
          label="Risk profile"
        />
        {rows.length > 1 && (
          <Select aria-label="Backtest" className="h-9 w-56" value={shown == null ? '' : String(shown)} onChange={(e) => setRunId(Number(e.target.value))}>
            {rows.map((r) => (
              <option key={r.run_id} value={String(r.run_id)}>
                {runLabel(r)}
              </option>
            ))}
          </Select>
        )}
      </PageHeader>
      <div className="flex flex-col gap-5">
        {loading || (shown != null && run.isPending) ? (
          <Skeleton className="h-96" />
        ) : list.isError || quality.isError || run.isError ? (
          <p className="text-sm text-neg">The backtests could not be loaded.</p>
        ) : run.data && shown != null ? (
          <>
            <Result run={run.data} certain={certainOnly(rows, run.data)} />
            <Groups run={run.data} />
            <Calibration run={run.data} />
          </>
        ) : (
          <Card data-testid="model-empty">
            <CardContent className="pt-6 text-sm text-muted">
              No backtest for the {PROFILE_LABEL[profile].toLowerCase()} profile{q ? ` on ${houseName(q.home_house)}${q.trade_blackwater ? ' with trades on Blackwater' : ''}` : ''} yet. The admin starts one on the server.
              {list.data && list.data.outdated > 0 && ' Older ones are hidden, because the simulation has changed since they ran.'}
            </CardContent>
          </Card>
        )}
        {q && (
          <>
            <TrackCard q={q} />
            <SalesCard q={q} />
            <ForecastCard q={q} />
            <Assumptions q={q} />
          </>
        )}
      </div>
    </>
  )
}
