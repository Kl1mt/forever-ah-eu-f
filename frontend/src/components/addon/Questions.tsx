import { useRef, useState } from 'react'
import { Hand } from '@/components/addon/Hand'
import { Choice, Item, type List } from '@/components/addon/parts'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { ItemSearch } from '@/components/ItemSearch'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { answerQuestion, type Ask, choiceNames, countText, itemName, plural, shortTime } from '@/lib/addonImport'
import { type AddonEntry, type AddonItem, type AddonKind, type AddonQuestion, HOUSE_NAMES, type SearchItem } from '@/lib/api'
import { useSku } from '@/lib/queries'
import { cn } from '@/lib/utils'

const DID: Record<AddonKind, string> = {
  purchase: 'Bought',
  sale: 'Sold',
  craft: 'Crafted',
  merchant: 'Sold to a vendor',
  lost: 'Came back unsold',
  correction: 'Corrected',
}

/** What the game showed: one entry, or how many with the same question. */
function Seen({ entries }: { entries: AddonEntry[] }) {
  const [e] = entries
  const total = entries.reduce((n, x) => n + x.total, 0)
  return (
    <span className="text-table text-muted">
      {entries.length > 1 ? `${countText(e.kind, entries)} since ${shortTime(e.ts)}` : `${DID[e.kind]} ${shortTime(e.ts)}`}, {plural(entries.reduce((n, x) => n + x.qty, 0), 'unit')}
      {total > 0 && (
        <>
          {' '}
          for <GoldAmount copper={total} />
        </>
      )}
    </span>
  )
}

const TITLE: Partial<Record<AddonKind, string>> = { purchase: 'Is this the purchase you logged yourself?', sale: 'Is this the sale you logged yourself?', craft: 'Is this the craft you logged yourself?' }

/** Everything the user has to answer, each cause once, above the list. What is answered stays where
 * it is and can be changed. */
export function Questions({ asks, list }: { asks: Ask[]; list: List }) {
  const open = asks.filter((a) => !a.answered).length
  return (
    <Card data-testid="addon-questions" className={cn('px-1 pt-1 pb-2 md:px-2', open > 0 && 'bg-(image:--plan-glow)')}>
      <div className="flex flex-wrap items-baseline gap-x-3 px-3 pt-4 pb-2 md:px-4">
        <h2 aria-live="polite" className="text-h2">
          {open ? plural(open, 'question') : 'Every question is answered'}
        </h2>
        {open > 0 && <span className="text-table text-muted">Entries with an open question are not booked.</span>}
      </div>
      <ul className="divide-y divide-line">
        {asks.map((ask) => (
          <li key={ask.id} id={`ask-${ask.id}`} tabIndex={-1} className="scroll-mt-20 rounded-lg px-3 py-4 md:px-4" data-testid="addon-ask">
            {ask.question ? <Cause ask={ask} question={ask.question} list={list} /> : <Same e={ask.entries[0]} list={list} />}
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Same({ e, list }: { e: AddonEntry; list: List }) {
  return (
    <div className="grid gap-x-8 gap-y-3 xl:grid-cols-[minmax(0,1fr)_auto] xl:items-center">
      <div>
        <p className="font-medium">{TITLE[e.kind] ?? 'Is this what you logged yourself?'}</p>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          {e.sku_id != null ? <Item items={list.items} sku={e.sku_id} /> : e.name}
          <Seen entries={[e]} />
        </p>
      </div>
      {e.hand && <Hand e={e} hand={e.hand} list={list} />}
    </div>
  )
}

function Cause({ ask, question: q, list }: { ask: Ask; question: AddonQuestion; list: List }) {
  const answer = list.choices.questions[q.id]
  const choose = (value: number | null, item?: AddonItem) => list.change((now) => answerQuestion(now, list.inbox, q, value, item))
  const names = choiceNames(list.items, q.choices)
  const sku = ask.entries[0].sku_id
  return (
    // An item can have twenty suffixes to choose from: they must not take all the room of the question.
    <div className="grid gap-x-8 gap-y-3 xl:grid-cols-[minmax(20rem,1fr)_auto] xl:items-center">
      <div>
        <p className="font-medium">{q.what === 'house' ? 'Which auction house was it?' : `Which item is “${q.name}”?`}</p>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          {q.what === 'house' && (sku != null ? <Item items={list.items} sku={sku} /> : q.name)}
          <Seen entries={ask.entries} />
        </p>
        {q.what === 'sku' && <p className="mt-1 text-table text-muted">If none fits, leave it out in the list below.</p>}
      </div>
      {!q.choices.length ? (
        <FindItem answer={answer && (itemName(list.items, answer.value) ?? `item ${answer.value}`)} onChoose={choose} />
      ) : (
        <div className="flex flex-wrap gap-2" role="group" aria-label={q.what === 'house' ? 'Auction house' : 'Item'}>
          {q.choices.map((value, i) => (
            <Choice key={value} chosen={answer?.value === value} onChoose={() => choose(value)}>
              {q.what === 'house' ? (
                (HOUSE_NAMES[value] ?? value)
              ) : (
                <ItemLink skuId={value} name={names[i]} quality={list.items[value]?.quality} icon={list.items[value]?.icon} link={false} />
              )}
            </Choice>
          ))}
        </div>
      )}
    </div>
  )
}

/** Nobody knows the name in the letter: the user searches, and picks the suffix when there are several.
 * `answer`: the name of the item they chose. */
function FindItem({ answer, onChoose }: { answer?: string; onChoose: (sku: number | null, item?: AddonItem) => void }) {
  const [hit, setHit] = useState<SearchItem | null>(null)
  const place = useRef<HTMLDivElement>(null)
  // Each step puts other fields here. The one that had the focus goes, so the place itself takes it.
  const step = (next: () => void) => {
    next()
    place.current?.focus()
  }
  const choose = (it: SearchItem, sku: number, suffix_name: string | null = null, bonus_key = '') =>
    step(() => onChoose(sku, { item_id: it.item_id, name: it.name, suffix_name, bonus_key, quality: it.quality, icon: it.icon }))
  return (
    <div ref={place} tabIndex={-1} role="group" aria-label="Item" className="flex flex-wrap items-center gap-2 rounded-lg max-md:w-full">
      {answer ? (
        <>
          <span className="mr-1 font-medium">{answer}</span>
          <Button variant="secondary" size="sm" className="max-md:h-11" onClick={() => step(() => onChoose(null))}>
            Change
          </Button>
        </>
      ) : hit ? (
        <>
          <Variants hit={hit} onChoose={choose} />
          <Button variant="ghost" className="max-md:h-11" onClick={() => step(() => setHit(null))}>
            Another item
          </Button>
        </>
      ) : (
        <ItemSearch placeholder="Find the item…" className="[&_input]:bg-surface-3 [&_input]:placeholder:text-muted max-md:[&_input]:h-11" onPick={(it) => (it.n_skus > 1 ? step(() => setHit(it)) : choose(it, it.sku_id))} />
      )}
    </div>
  )
}

function Variants({ hit, onChoose }: { hit: SearchItem; onChoose: (hit: SearchItem, sku: number, suffix: string | null, key: string) => void }) {
  const detail = useSku(hit.sku_id, null)
  if (detail.isPending) return <span className="text-table text-muted">Loading…</span>
  return detail.data?.variants.map((v) => (
    <Choice key={v.sku_id} chosen={false} onChoose={() => onChoose(hit, v.sku_id, v.suffix_name, v.bonus_key)}>
      {hit.name} {v.suffix_name ?? v.bonus_key}
    </Choice>
  ))
}
