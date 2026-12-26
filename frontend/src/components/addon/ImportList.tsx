import { useQueryClient } from '@tanstack/react-query'
import { CircleCheck } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { BookBar } from '@/components/addon/BookBar'
import { Bookings, bookingText } from '@/components/addon/Bookings'
import { Gold } from '@/components/addon/Gold'
import { Lines } from '@/components/addon/Lines'
import { NotBooked } from '@/components/addon/NotBooked'
import { Fold, land, type List, type Told } from '@/components/addon/parts'
import { Preview } from '@/components/addon/Preview'
import { Questions } from '@/components/addon/Questions'
import { Stock } from '@/components/addon/Stock'
import { Unknown } from '@/components/addon/Unknown'
import { Card } from '@/components/ui/card'
import { asksOf, bookLabel, costError, doneText, forget, groupsOf, hasWork, isEmpty, itemsOf, type Obstacle, problemOf, refusal, requestOf, sameText, sentence, standingOf, takeOver, unknownLines, wrongCost } from '@/lib/addonImport'
import { type AddonBooked, type AddonBookRequest, type AddonInbox, type AddonPreview, api } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { addonList, useAddonChoices, useAddonWrite } from '@/lib/queries'

/** The list with the user's choices in it. A change is made to the choices as this list still offers them. */
function useList(inbox: AddonInbox): List {
  const [stored, store] = useAddonChoices()
  // It and the items stay the same objects through a change: every closed line hangs on them.
  const change: List['change'] = useCallback((to) => store((now) => to(takeOver(now, inbox))), [store, inbox])
  const choices = useMemo(() => takeOver(stored, inbox), [stored, inbox])
  const items = useMemo(() => itemsOf(inbox, stored.questions), [inbox, stored.questions])
  const standing = useMemo(() => standingOf(inbox, choices), [inbox, choices])
  return useMemo(() => ({ inbox, items, choices, standing, change }), [inbox, items, choices, standing, change])
}

/** "Check" and "Book": one request, the first time without writing. What comes of either holds for
 * one list only, so it goes with that list. */
function useSend({ inbox, choices, standing }: List, onTold: (told: Told) => void) {
  const qc = useQueryClient()
  const [, change] = useAddonChoices()
  const request = useMemo(() => requestOf(inbox, choices, standing), [inbox, choices, standing])
  const [checked, setChecked] = useState<{ of: AddonBookRequest; answer: AddonPreview } | null>(null)
  const [failed, setFailed] = useState<{ rev?: string; problem: Obstacle } | null>(null)
  const failing = {
    onMutate: () => setFailed(null),
    // "The list has changed" is about the new one, which is there already.
    onError: (e: Error) => setFailed({ rev: addonList(qc)?.rev, problem: problemOf(e, inbox) }),
  }

  const check = useAddonWrite((r: AddonBookRequest) => api<AddonPreview>('/addon/book?dry_run=true', { method: 'POST', json: r }), {
    ...failing,
    writes: false,
    onSuccess: (answer, of) => setChecked({ of, answer }),
  })
  const book = useAddonWrite((r: AddonBookRequest) => api<AddonBooked>('/addon/book', { method: 'POST', json: r }), {
    ...failing,
    onSuccess: ({ booking }, sent) => {
      setChecked(null) // "Undo" brings the same list back
      change((now) => forget(now, sent))
      onTold({ text: doneText(sent, addonList(qc)), booking, stock: Object.keys(sent.stock).length > 0 })
    },
  })

  const last = checked?.of.rev === inbox.rev ? checked : null
  // What a check found counts more than what the list said.
  const refused = last ? last.answer.refused : inbox.refused
  return {
    request,
    unknown: last && !refused ? last.answer.unknown : inbox.unknown,
    preview: last && !refused ? last.answer : null,
    old: last != null && last.of !== request,
    problem: failed?.rev === inbox.rev ? failed.problem : refused && refusal(refused, { ...inbox.items, ...last?.answer.items }),
    busy: check.isPending ? ('check' as const) : book.isPending ? ('book' as const) : null,
    onCheck: () => check.mutate(request),
    onBook: () => book.mutate(request),
  }
}

/** From the questions down to the button: everything the file brought, as the server sees it. */
export function ImportList({ inbox, onTold }: { inbox: AddonInbox; onTold: (told: Told) => void }) {
  const list = useList(inbox)
  const { request, unknown: found, preview, old, problem, ...send } = useSend(list, onTold)
  const groups = useMemo(() => groupsOf(inbox), [inbox])
  const asks = useMemo(() => asksOf(inbox, list.choices, list.standing), [inbox, list])
  const [open, setOpen] = useState<Set<string>>(() => new Set())
  const toggle = useCallback((line: string) => setOpen((now) => (now.has(line) ? new Set([...now].filter((x) => x !== line)) : new Set(now).add(line))), [])
  const result = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (preview) land(result.current)
  }, [preview])

  const unknown = unknownLines(found, list.choices)
  const wrong = wrongCost(list.choices)
  const compared = inbox.stock.length > 0 || inbox.gold != null
  return (
    <>
      {asks.length > 0 && <Questions asks={asks} list={list} />}
      <Card data-testid="addon-list" className="px-1 pb-3 md:px-2">
        {groups.length ? (
          <Lines groups={groups} list={list} open={open} onOpen={toggle} />
        ) : (
          <div className="flex items-center gap-2.5 px-3 pt-5 pb-2 text-sm text-muted md:px-4">
            <CircleCheck className="size-4 shrink-0 text-pos" aria-hidden />
            <p>
              No trade is left to book.
              {!compared && inbox.stock_equal > 0 && ` ${sameText(inbox.stock_equal)}.`}
            </p>
          </div>
        )}
        {unknown.length > 0 && <Unknown unknown={unknown} items={{ ...preview?.items, ...list.items }} choices={list.choices} change={list.change} />}
      </Card>
      {inbox.behind ? (
        <Card className="p-4 text-sm text-warn md:p-6">The newest notes are still missing, so stock and gold cannot be compared yet. Upload the file again first.</Card>
      ) : (
        compared && (
          <Card className="px-1 pb-1 md:px-2">
            {inbox.stock.length + inbox.stock_equal > 0 && <Stock list={list} />}
            {inbox.gold && <Gold gold={inbox.gold} list={list} />}
          </Card>
        )
      )}
      {preview && <Preview ref={result} preview={preview} old={old} />}
      {inbox.not_booked_total + inbox.bookings.length > 0 && (
        <Card className="p-1 md:p-2">
          {inbox.not_booked_total > 0 && (
            <Fold title="Not booked" note={formatInt(inbox.not_booked_total)}>
              <NotBooked inbox={inbox} onTold={onTold} />
            </Fold>
          )}
          {inbox.bookings.length > 0 && (
            <Fold title="Last bookings" note={bookingText(inbox.bookings[0])}>
              <Bookings inbox={inbox} onTold={onTold} />
            </Fold>
          )}
        </Card>
      )}
      {hasWork(inbox) && (
        <BookBar
          ticked={list.standing.ticked.size}
          entries={inbox.entries.length}
          questions={asks.filter((a) => !a.answered).map((a) => a.id)}
          problem={wrong ? { text: sentence(`“${wrong}”: ${costError(wrong)}`) } : problem}
          label={bookLabel(request)}
          empty={isEmpty(request) || wrong != null}
          again={old}
          {...send}
        />
      )}
    </>
  )
}
