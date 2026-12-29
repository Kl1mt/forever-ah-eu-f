import { Hand } from '@/components/addon/Hand'
import { type List, toQuestion } from '@/components/addon/parts'
import { GoldAmount } from '@/components/GoldAmount'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/input'
import { Segmented } from '@/components/ui/tabs'
import { amountOf, answerFor, type EntryChoice, itemName, KIND_WORD, linkPlan, openAsks, plural, say, shortTime } from '@/lib/addonImport'
import { type AddonEntry, type AddonKind, type AddonTradeRef, HOUSE_NAMES } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { STRATEGY_LABEL } from '@/lib/opportunities'
import { cn } from '@/lib/utils'

type Say = NonNullable<EntryChoice['say']>

const WARN = 'text-warn'

/** What is worth knowing about an entry, one sentence each. */
function Notes({ e, list }: { e: AddonEntry; list: List }) {
  const { inbox, items, choices, standing } = list
  const waits = standing.waits.get(e.key)
  const open = waits && inbox.entries.find((x) => waits.includes(x.key))
  // A craft of which the tool does not know an item yet is no entry.
  const first = open ?? (waits && inbox.not_booked.find((x) => waits.includes(x.key)))
  return (
    <div className="flex flex-col gap-0.5 text-table text-muted empty:hidden">
      {choices.entries[e.key]?.changed && <p className={WARN}>This is not what you answered before. Look at it again.</p>}
      {e.short && (
        <p className={WARN}>
          The gold does not settle this. {e.kind === 'correction' ? 'Were these units really bought back?' : 'Was it really sold, and not bought back?'}
        </p>
      )}
      {first && (
        <p className={WARN}>
          It waits for {open ? `an open ${KIND_WORD[first.kind]}` : `a ${KIND_WORD[first.kind]} under “Not booked”`}: {itemName(items, first.sku_id)}, {shortTime(first.ts)}.
        </p>
      )}
      {e.letter_units === 0 && <p>No letter seen yet.</p>}
      {!!e.letter_units && (
        <p>
          A letter was seen for {formatInt(e.letter_units)} of {formatInt(e.qty)} units.
        </p>
      )}
      {!!e.cut && (
        <p>
          The auction house kept <GoldAmount copper={e.cut} />.
        </p>
      )}
      {e.reagents && <p>From {e.reagents.map((r) => `${formatInt(r.qty)} ${itemName(items, r.sku_id)}`).join(', ')}.</p>}
      {e.held != null && <p>Your ledger holds {formatInt(e.held)} of them. The rest is loot and is not booked.</p>}
      {e.trade && <Correction trade={e.trade} now={amountOf(e)} />}
    </div>
  )
}

function Correction({ trade, now }: { trade: AddonTradeRef; now: ReturnType<typeof amountOf> }) {
  return (
    <p>
      In your ledger {formatInt(trade.qty)} for <GoldAmount copper={trade.total} />
      {now.units === 0 ? (
        ': this trade goes.'
      ) : (
        <>
          , now {now.units !== trade.qty && `${formatInt(now.units)} for `}
          <GoldAmount copper={now.total} />.
        </>
      )}
    </p>
  )
}

/** The three answers, for one entry or for all of a line. */
export const Answers = ({ kind, className, ...props }: { kind: AddonKind; label: string; value: Say | ''; onChoose: (what: Say) => void; className?: string }) => (
  <Segmented<Say | ''>
    label={props.label}
    className={cn('bg-surface max-md:grid max-md:grid-cols-3 max-md:[&>button]:h-10 max-md:[&>button]:justify-center', className)}
    value={props.value}
    onChange={(what) => what && props.onChoose(what)}
    options={[
      { value: 'book', label: 'Book' },
      { value: 'leave', label: kind === 'purchase' ? 'For me' : 'Leave out' },
      { value: 'later', label: 'Later' },
    ]}
  />
)

/** One entry of an open line: what it is, and the user's three answers. */
export function Entry({ e, list }: { e: AddonEntry; list: List }) {
  const { inbox, choices, standing, change } = list
  const c = choices.entries[e.key]
  const { units, total } = amountOf(e)
  const asked = inbox.questions.find((q) => q.what === 'house' && e.questions?.includes(q.id))
  const house = e.house_id ?? (asked && choices.questions[asked.id]?.value)
  const who = inbox.characters.length > 1 ? inbox.characters.find((x) => x.guid === e.guid)?.name : undefined

  const choose = (what: Say) => {
    // What asks something cannot be booked yet: lead to its question.
    const [ask] = what === 'book' ? openAsks(e, choices, standing) : []
    change((now) => say(now, [e.key], ask ? undefined : what))
    if (ask) toQuestion(ask)
  }
  return (
    <li data-testid="addon-entry" data-key={e.key} className="px-3 py-3 md:px-4">
      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 md:grid-cols-[minmax(0,1fr)_auto_24px] xl:grid-cols-[minmax(0,1fr)_96px_136px_24px]">
        <div className="flex items-center gap-x-4 max-xl:contents">
          <span className="tabular text-table xl:w-72">
            {shortTime(e.ts)}
            <span className="text-muted">{[house != null && HOUSE_NAMES[house], who].filter(Boolean).map((x) => ` · ${x}`)}</span>
          </span>
          <Answers
            kind={e.kind}
            label="What to do with it"
            className="max-xl:order-last max-xl:col-span-full md:max-xl:justify-self-start"
            value={answerFor([e], choices, standing)}
            onChoose={choose}
          />
        </div>
        <span className="tabular text-right text-table max-xl:hidden">{formatInt(units)}</span>
        <span className="text-right text-table">
          <span className="tabular text-muted xl:hidden">{plural(units, 'unit')}</span>{' '}
          {total > 0 && <GoldAmount copper={total} className="max-xl:ml-1" />}
        </span>
      </div>
      <div className="flex flex-col *:mt-2.5">
        <Notes e={e} list={list} />
        {e.plan && (
          <label className="flex cursor-pointer items-center gap-2.5 text-table max-md:min-h-10">
            <Checkbox checked={c?.opp_id != null} onChange={(x) => change((now) => linkPlan(now, e, x.target.checked))} />
            Belongs to the plan you had then ({STRATEGY_LABEL[e.plan.strategy]})
          </label>
        )}
        {e.hand?.answer && <Hand e={e} hand={e.hand} list={list} />}
        {standing.asking.has(e.key) && (
          <Button variant="secondary" size="sm" className="self-start bg-surface-3 max-md:h-10" onClick={() => choose('book')}>
            Answer its question
          </Button>
        )}
      </div>
    </li>
  )
}
