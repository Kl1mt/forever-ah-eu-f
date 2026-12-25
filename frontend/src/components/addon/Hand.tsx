import { useId } from 'react'
import { Choice, type List } from '@/components/addon/parts'
import { GoldAmount } from '@/components/GoldAmount'
import { answerHand, handAnswer, pickTrade, plural, shortTime, tradeOf } from '@/lib/addonImport'
import { type AddonEntry, type AddonHand, type AddonHandAnswer, HOUSE_NAMES } from '@/lib/api'

const ANSWERS: [AddonHandAnswer, string][] = [
  ['take', "The same: take the game's numbers"],
  ['mine', 'The same: keep my numbers'],
  ['both', 'Another trade'],
]
// Whoever wants the game's numbers for a craft deletes their own first (spec 13 section 3.9).
const CRAFT_ANSWERS: [AddonHandAnswer, string][] = [
  ['mine', 'The same craft'],
  ['both', 'Another craft'],
]

function Trade({ t }: { t: AddonHand['trades'][number] }) {
  return (
    <>
      <b className="font-medium text-text">{plural(t.qty, 'unit')}</b>
      {t.total > 0 && (
        <>
          {' '}
          for <GoldAmount copper={t.total} />
        </>
      )}
      , {shortTime(t.ts)}, {HOUSE_NAMES[t.house_id] ?? t.house_id}
    </>
  )
}

/** What the user logged by hand and may be the same as this entry, and what they say about it. */
export function Hand({ e, hand, list }: { e: AddonEntry; hand: AddonHand; list: List }) {
  const name = useId()
  const { choices, standing, change } = list
  const said = handAnswer(e, choices, standing.taken)
  const row = tradeOf(e.key, hand, choices)
  // With an answer chosen beforehand all of them together are the entry; else one of them may be.
  const pick = !hand.answer && hand.trades.length > 1
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-table text-muted" {...(pick && { role: 'radiogroup', 'aria-label': 'Which of your trades' })}>
        <span>You logged</span>
        <ul className="flex min-w-0 flex-col gap-1">
          {hand.trades.map((t) => (
            <li key={t.trade_id}>
              {pick ? (
                <label className="flex cursor-pointer items-center gap-2 max-md:min-h-10">
                  <input
                    type="radio"
                    name={name}
                    className="size-4 shrink-0 cursor-pointer appearance-none rounded-full shadow-[inset_0_0_0_1.5px_var(--faint)] checked:shadow-[inset_0_0_0_5px_var(--accent)] hover:not-checked:shadow-[inset_0_0_0_1.5px_var(--accent)]"
                    checked={t.trade_id === row}
                    onChange={() => change((now) => pickTrade(now, e.key, t.trade_id))}
                  />
                  <span>
                    <Trade t={t} />
                  </span>
                </label>
              ) : (
                <Trade t={t} />
              )}
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Is it the same trade?">
        {(e.kind === 'craft' ? CRAFT_ANSWERS : ANSWERS).map(([answer, label]) => (
          <Choice key={answer} chosen={said === answer} onChoose={() => change((now) => answerHand(now, e.key, answer, row))}>
            {label}
          </Choice>
        ))}
      </div>
    </div>
  )
}
