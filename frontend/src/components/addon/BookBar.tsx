import { Problem, toQuestion } from '@/components/addon/parts'
import { Button } from '@/components/ui/button'
import { type Obstacle, plural } from '@/lib/addonImport'
import { formatInt } from '@/lib/format'

/** Always in reach: how the list stands, "Check", and the one button that books everything. */
export function BookBar({
  ticked,
  entries,
  questions,
  problem,
  label,
  empty,
  again,
  busy,
  onCheck,
  onBook,
}: {
  ticked: number
  entries: number
  /** Ids of the open ones. */
  questions: string[]
  problem: Obstacle | null
  label: string
  /** Nothing would be sent, or something that cannot be read. */
  empty: boolean
  /** The last check does not hold any more. */
  again: boolean
  busy: 'check' | 'book' | null
  onCheck: () => void
  onBook: () => void
}) {
  return (
    <div
      data-testid="addon-bar"
      // On a phone it stands on the tab bar (62 px and the safe area), also at the end of the page.
      className="sticky bottom-[calc(62px+env(safe-area-inset-bottom))] z-20 flex flex-col gap-2 rounded-xl bg-surface-3 px-4 py-3 shadow-overlay max-md:-mx-4 max-md:mb-[calc(env(safe-area-inset-bottom)-34px)] max-md:rounded-b-none md:bottom-4"
    >
      {problem && <Problem {...problem} />}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="text-table text-muted md:mr-auto">
          {/* Goods that are not in the ledger can be all that is left: then this is why both buttons are grey. */}
          {entries > 0 ? `${formatInt(ticked)} of ${plural(entries, 'entry', 'entries')} ticked` : empty && !problem && 'Nothing is ticked'}
          {questions.length > 0 && (
            <button type="button" onClick={() => toQuestion(questions[0])} className="ml-3 font-medium text-warn hover:underline max-md:min-h-10">
              {plural(questions.length, 'question')}
            </button>
          )}
        </p>
        <div className="flex gap-2 max-md:w-full">
          <Button variant="secondary" className="max-md:h-auto max-md:min-h-11" disabled={empty || busy != null} onClick={onCheck}>
            {busy === 'check' ? 'Checking…' : again ? 'Check again' : 'Check'}
          </Button>
          <Button className="max-md:h-auto max-md:min-h-11 max-md:flex-1 max-md:py-2 max-md:leading-tight max-md:whitespace-normal" disabled={empty || busy != null} onClick={onBook}>
            {busy === 'book' ? 'Booking…' : label}
          </Button>
        </div>
      </div>
    </div>
  )
}
