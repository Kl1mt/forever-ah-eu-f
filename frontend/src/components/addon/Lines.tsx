import { ChevronDown } from 'lucide-react'
import { memo } from 'react'
import { Link } from 'react-router'
import { Answers, Entry } from '@/components/addon/Entry'
import { Item, type List, toQuestion, useMore } from '@/components/addon/parts'
import { GoldAmount } from '@/components/GoldAmount'
import { Chip } from '@/components/ui/badge'
import { Checkbox } from '@/components/ui/input'
import { answerFor, type Group, itemName, countText, type Line, type LineState, lineState, linkPlans, plural, sayAll, skuOf, tickLine } from '@/lib/addonImport'
import type { AddonKind } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { cn } from '@/lib/utils'

const TITLE: Record<AddonKind, string> = {
  purchase: 'Purchases',
  sale: 'Sales',
  craft: 'Crafts',
  merchant: 'Sold to a vendor',
  lost: 'Lost deposits',
  correction: 'Corrections',
}

/** Tick, item, units, amount, arrow. Where there is little room the units stand with the item, and on a
 * phone the item has a row of its own: the end of its name tells it from others. */
const COLUMNS = 'grid grid-cols-[20px_minmax(0,1fr)_auto_24px] items-center gap-x-3 px-3 md:gap-x-4 md:px-4 xl:grid-cols-[20px_minmax(0,1fr)_96px_136px_24px]'

/** The groups, one line per item. Only an open line renders its single entries: a month has 2,000. */
export function Lines({ groups, list, open, onOpen }: { groups: Group[]; list: List; open: Set<string>; onOpen: (line: string) => void }) {
  return groups.map(({ kind, lines }) => (
    <section key={kind} data-testid={`addon-${kind}`}>
      <Head kind={kind} lines={lines} list={list} />
      <ul>
        {lines.map((line) => (
          <LineRow
            key={line.id}
            line={line}
            inbox={list.inbox}
            items={list.items}
            sku={skuOf(line, list.choices)}
            {...lineState(line, list.choices, list.standing)}
            change={list.change}
            onOpen={onOpen}
            list={open.has(line.id) ? list : undefined}
          />
        ))}
      </ul>
    </section>
  ))
}

function Head({ kind, lines, list }: { kind: AddonKind; lines: Line[]; list: List }) {
  const entries = lines.flatMap((l) => l.entries)
  const total = lines.reduce((sum, l) => sum + l.total, 0)
  const plans = entries.filter((e) => e.plan)
  const linked = plans.filter((e) => list.choices.entries[e.key]?.opp_id != null).length
  return (
    <div className="px-3 pt-6 pb-1.5 md:px-4">
      <div className="flex items-baseline gap-3">
        <h2 className="text-h2">{TITLE[kind]}</h2>
        <span className="text-table text-muted">{plural(entries.length, 'entry', 'entries')}</span>
        {total > 0 && lines.length > 1 && <GoldAmount copper={total} className="mr-9 ml-auto text-table opacity-60 md:mr-10" />}
      </div>
      {plans.length > 0 && (
        <p className="mt-1 flex flex-wrap items-center gap-x-2 text-table text-muted">
          <span>
            {plural(plans.length, kind === 'craft' ? 'craft' : 'purchase')} {plans.length === 1 ? 'fits' : 'fit'} a plan that was active then
            {linked > 0 && ` (${formatInt(linked)} linked)`}:
          </span>
          <span className="flex items-center gap-x-2">
            <LinkButton onClick={() => list.change((now) => linkPlans(now, plans, true))}>link all</LinkButton>
            <span aria-hidden>/</span>
            <LinkButton onClick={() => list.change((now) => linkPlans(now, plans, false))}>none</LinkButton>
          </span>
        </p>
      )}
    </div>
  )
}

const LinkButton = (props: React.ComponentProps<'button'>) => (
  <button type="button" className="font-medium text-accent-ink hover:underline max-md:min-h-10 max-md:min-w-10" {...props} />
)

type RowProps = LineState &
  Pick<List, 'inbox' | 'items' | 'change'> & {
    line: Line
    /** Null while the item is asked. */
    sku: number | null
    onOpen: (line: string) => void
    /** Only of an open line: a closed one does not depend on the choices of the others. */
    list?: List
  }

const LineRow = memo(function LineRow({ line, inbox, items, sku, change, onOpen, list, ...state }: RowProps) {
  const { entries } = line
  const name = itemName(items, sku) ?? line.name ?? `item ${sku}`
  const count = countText(line.kind, entries)
  return (
    // `content-visibility`: the browser paints the lines in view only, else every click paints a whole month.
    <li
      data-testid="addon-line"
      data-line={line.id}
      className={cn('rounded-lg [contain-intrinsic-size:auto_64px] [content-visibility:auto] md:[contain-intrinsic-size:auto_40px]', list && 'mb-2 bg-surface-2')}
    >
      <div onClick={() => onOpen(line.id)} className={cn(COLUMNS, 'min-h-12 cursor-pointer rounded-lg py-2 transition-colors duration-150 hover:bg-surface-2 md:min-h-10 md:py-1')}>
        <label className="-m-2.5 grid size-10 cursor-pointer place-items-center max-md:row-span-2 max-md:row-start-1" onClick={(e) => e.stopPropagation()}>
          <Checkbox
            ref={(el) => {
              if (el) el.indeterminate = state.ticked > 0 && state.ticked < entries.length
            }}
            // A dash: some of them are ticked.
            className="indeterminate:bg-accent indeterminate:shadow-none indeterminate:after:h-0.5 indeterminate:after:w-2.5 indeterminate:after:bg-bg indeterminate:after:content-['']"
            checked={state.ticked === entries.length}
            disabled={state.asking === entries.length}
            onChange={() => change((now) => tickLine(now, inbox, line))}
            aria-label={`Book ${name}, ${count}`}
          />
        </label>
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-0.5 max-md:contents">
          <span className="flex min-w-0 max-md:col-span-2 max-md:row-start-1">{sku != null ? <Item items={items} sku={sku} link={false} /> : <span className="font-medium">“{name}”</span>}</span>
          <span className="flex flex-wrap items-center gap-x-3 gap-y-0.5 max-md:row-start-2 md:contents">
            <span className="text-table whitespace-nowrap text-muted">
              {count}
              <span className="xl:hidden">, {plural(line.units, 'unit')}</span>
            </span>
            <Chips line={line} name={name} state={state} />
          </span>
        </div>
        <span className="tabular text-right text-table text-muted max-xl:hidden">{formatInt(line.units)}</span>
        <span className="text-right text-table font-medium max-md:row-start-2 max-md:self-start">{line.total > 0 && <GoldAmount copper={line.total} />}</span>
        <button
          type="button"
          aria-expanded={list != null}
          aria-label={`Entries of ${name}`}
          onClick={(e) => {
            e.stopPropagation()
            onOpen(line.id)
          }}
          className="-m-2 grid size-10 place-items-center rounded-md text-faint hover:text-text max-md:row-span-2 max-md:row-start-1"
        >
          <ChevronDown className={cn('size-4 transition-transform duration-150', list && 'rotate-180')} aria-hidden />
        </button>
      </div>
      {list && <Entries line={line} sku={sku} list={list} />}
    </li>
  )
})

function Entries({ line, sku, list }: { line: Line; sku: number | null; list: List }) {
  const [shown, more] = useMore(line.entries)
  return (
    <div className="pb-2 md:pl-9">
      {line.entries.length > 1 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-3 py-3 md:px-4" data-testid="addon-all">
          <span className="text-table text-muted xl:w-72">All {plural(line.entries.length, 'entry', 'entries')}</span>
          <Answers
            kind={line.kind}
            label="What to do with all of them"
            className="max-md:w-full"
            value={answerFor(line.entries, list.choices, list.standing)}
            onChoose={(what) => list.change((now) => sayAll(now, list.inbox, line, what))}
          />
        </div>
      )}
      <ul className="divide-y divide-line">
        {shown.map((e) => (
          <Entry key={e.key} e={e} list={list} />
        ))}
      </ul>
      {more}
      {sku != null && (
        <Link to={`/item/${sku}`} className="mx-3 inline-flex items-center text-label font-medium text-accent-ink hover:underline max-md:min-h-10 md:mx-4 md:mt-1">
          Item page
        </Link>
      )}
    </div>
  )
}

/** Why a line is not ticked as a whole. Of one entry the chip needs no number. */
function Chips({ line, name, state }: { line: Line; name: string; state: LineState }) {
  const questions = state.questions > 1 ? plural(state.questions, 'question') : 'question'
  const chip = (count: number, text: string, variant?: 'warn') =>
    count > 0 && (
      <Chip key={text} variant={variant}>
        {line.entries.length > 1 && `${formatInt(count)} `}
        {text}
      </Chip>
    )
  return (
    <span className="flex flex-wrap gap-1 empty:hidden">
      {state.questions > 0 && (
        <button
          type="button"
          className="rounded-sm max-md:-my-2.5 max-md:py-2.5"
          aria-label={`${questions}: ${name}`}
          onClick={(e) => {
            e.stopPropagation()
            toQuestion(state.ask)
          }}
        >
          <Chip variant="warn">{questions}</Chip>
        </button>
      )}
      {chip(state.changed, 'changed', 'warn')}
      {chip(state.short, 'not covered by the gold', 'warn')}
      {chip(state.waits, 'waiting')}
      {chip(state.left, line.kind === 'purchase' ? 'for me' : 'left out')}
      {chip(state.later, 'later')}
      {chip(state.logged, 'logged by hand')}
    </span>
  )
}
