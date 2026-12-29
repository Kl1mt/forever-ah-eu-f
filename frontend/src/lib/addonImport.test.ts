// The logic of the import page (spec 13 section 6), against the example of the API
// (addon-import.example.json) and small lists made for one rule each.
import { describe, expect, it } from 'vitest'
import { type AddonBookRequest, type AddonEntry, type AddonInbox, type AddonItem, type AddonStockRow, type AddonUpload, ApiError } from '@/lib/api'
import example from '@/lib/addon-import.example.json'
import {
  answerFor,
  answerHand,
  answerQuestion,
  asksOf,
  bookLabel,
  canPutBack,
  type Choices,
  choiceNames,
  costError,
  costKey,
  countText,
  doneText,
  forget,
  groupsOf,
  hasWork,
  isEmpty,
  isOlder,
  itemsOf,
  lineState,
  linkPlan,
  linkPlans,
  missingText,
  NO_CHOICES,
  pickTrade,
  plural,
  problemOf,
  refusal,
  requestOf,
  sameText,
  say,
  sayAll,
  sentence,
  shortTime,
  skuOf,
  standingOf,
  stockLists,
  takeOver,
  tickLine,
  tradeOf,
  unknownLines,
  uploadTexts,
  wrongCost,
} from '@/lib/addonImport'

const EXAMPLE = example.inbox as unknown as AddonInbox
const UTC = 'UTC'

const entry = (key: string, more: Partial<AddonEntry> = {}): AddonEntry => ({
  key, kind: 'purchase', guid: 'Player-1-0000000A', ts: '2026-12-24T19:00:00Z', house_id: 111, sku_id: 1, qty: 10, total: 9_590, ...more,
})
const list = (entries: AddonEntry[], more: Partial<AddonInbox> = {}): AddonInbox => ({
  ...EXAMPLE, entries, questions: [], unknown: [], stock: [], stock_equal: 0, gold: null, ...more,
})
const trade = (trade_id: number) => ({ trade_id, ts: '2026-12-24T19:01:00Z', house_id: 111, sku_id: 1, qty: 10, total: 9_600 })
const HOUSE = { id: 'house:a', what: 'house' as const, choices: [111, 117], guid: 'Player-1-0000000A', ts: '2026-12-24T19:00:00Z', name: 'Sword' }

/** Keys that are ticked, in the order of the list. */
const ticked = (inbox: AddonInbox, choices: Choices = NO_CHOICES) => {
  const { ticked } = standingOf(inbox, choices)
  return inbox.entries.map((e) => e.key).filter((key) => ticked.has(key))
}
/** The answer to a question of the list, by its id. */
const answer = (c: Choices, inbox: AddonInbox, id: string, value: number | null, item?: AddonItem) =>
  answerQuestion(c, inbox, inbox.questions.find((q) => q.id === id)!, value, item)
const request = (inbox: AddonInbox, choices: Choices = NO_CHOICES) => requestOf(inbox, choices, standingOf(inbox, choices))
const start = (more: Partial<Choices>): Choices => ({ ...NO_CHOICES, ...more })

describe('the example of the API', () => {
  const [, plan, , hand, craft, , short, , sword, tunic] = EXAMPLE.entries.map((e) => e.key)

  it('is ticked where nothing is asked, nothing is open before it and the gold covers it', () => {
    const { ticked, asking } = standingOf(EXAMPLE, NO_CHOICES)
    expect([...asking]).toEqual([hand, sword, tunic])
    expect(EXAMPLE.entries.filter((e) => !ticked.has(e.key) && !asking.has(e.key)).map((e) => e.key)).toEqual([craft, short])
  })

  it('gives the request of the example once the user has answered', () => {
    let c = linkPlan(NO_CHOICES, EXAMPLE.entries[1], true)
    c = answerHand(c, hand, 'take', 311)
    c = say(c, [short], 'leave')
    c = answer(c, EXAMPLE, 'house:Player-1-0000000A:sword', 117)
    c = answer(c, EXAMPLE, 'sku:tunic of the owl:101,102', 101)
    c = { ...c, costs: { '111:2': '20c' }, stock: { 60: { do: 'add', cost: '1s 50c' } }, wallet: true }
    expect(request(EXAMPLE, c)).toEqual(example.request)
    expect(plan in example.request.answers).toBe(true)
  })

  it('asks three things, each once and in the order of time', () => {
    const asks = asksOf(EXAMPLE, NO_CHOICES, standingOf(EXAMPLE, NO_CHOICES))
    expect(asks.map((a) => [a.id, a.question?.what, a.answered, a.entries.map((e) => e.key)])).toEqual([
      [hand, undefined, false, [hand]],
      ['house:Player-1-0000000A:sword', 'house', false, [sword]],
      ['sku:tunic of the owl:101,102', 'sku', false, [tunic]],
    ])
  })

  it.each(['leave', 'later'] as const)('asks nothing about an entry on "%s"', (what) => {
    const c = say(NO_CHOICES, [hand, tunic], what)
    expect(asksOf(EXAMPLE, c, standingOf(EXAMPLE, c)).map((a) => a.question?.what)).toEqual(['house'])
    expect([...standingOf(EXAMPLE, c).asking]).toEqual([sword])
  })
})

describe('what is ticked', () => {
  it('waits for what is open before it, also for what is not in the list', () => {
    const inbox = list(
      [entry('buy', { questions: ['house:a'] }), entry('craft', { kind: 'craft', after: ['buy'] }), entry('sale', { kind: 'sale', after: ['craft'] }), entry('other', { kind: 'sale', after: ['gone'] })],
      { questions: [HOUSE] },
    )
    expect(ticked(inbox)).toEqual([])
    expect(ticked(inbox, answer(NO_CHOICES, inbox, 'house:a', 111))).toEqual(['buy', 'craft', 'sale'])
    // the user's own tick counts first
    expect(ticked(inbox, say(NO_CHOICES, ['sale', 'other'], 'book'))).toEqual(['sale', 'other'])
  })

  it('takes the tick from what needs the goods of a purchase that the user puts off, as long as they have not ticked it', () => {
    // The purchase has its tick at first, so the list names it nowhere in `after`.
    const inbox = list([
      entry('early', { kind: 'sale' }), entry('buy'), entry('more'), entry('craft', { kind: 'craft', sku_id: 3, reagents: [{ sku_id: 2, qty: 1 }, { sku_id: 1, qty: 8 }] }),
      entry('bag', { kind: 'sale', sku_id: 3 }), entry('cloth', { kind: 'sale' }), entry('vendor', { kind: 'merchant' }), entry('other', { kind: 'sale', sku_id: 2 }), entry('lost', { kind: 'lost' }),
    ])
    expect(ticked(inbox)).toHaveLength(9)
    const later = say(NO_CHOICES, ['buy', 'more'], 'later')
    expect(ticked(inbox, later)).toEqual(['early', 'other', 'lost'])
    expect([...standingOf(inbox, later).waits]).toEqual([['craft', ['buy']], ['bag', ['craft']], ['cloth', ['buy']], ['vendor', ['buy']]])
    expect(ticked(inbox, say(later, ['cloth'], 'book'))).toEqual(['early', 'cloth', 'other', 'lost'])
    expect(ticked(inbox, say(later, ['buy', 'more'], 'book'))).toHaveLength(9)
    expect(ticked(inbox, say(NO_CHOICES, ['early'], 'later'))).toHaveLength(8) // a sale brings no goods
  })

  it('knows what a sale needs also when its item is an answer of the user', () => {
    const item = { ...HOUSE, id: 'sku:owl', what: 'sku' as const, choices: [1, 2] }
    const inbox = list([entry('buy'), entry('sale', { kind: 'sale', house_id: null, sku_id: null, questions: ['house:a', 'sku:owl'] })], { questions: [HOUSE, item] })
    const sold = (sku: number) => answer(answer(say(NO_CHOICES, ['buy'], 'later'), inbox, 'house:a', 111), inbox, 'sku:owl', sku)
    expect([...standingOf(inbox, sold(1)).waits]).toEqual([['sale', ['buy']]])
    expect(ticked(inbox, sold(2))).toEqual(['sale'])
  })

  it('waits no longer for what is "For me": that is decided', () => {
    const inbox = list([entry('buy', { questions: ['house:a'] }), entry('sale', { kind: 'sale', after: ['buy'] })], { questions: [HOUSE] })
    expect(ticked(inbox, say(NO_CHOICES, ['buy'], 'leave'))).toEqual(['sale'])
    expect(ticked(inbox, say(NO_CHOICES, ['buy'], 'later'))).toEqual([])
  })

  it('leaves a sale to a vendor alone that the gold of the visit does not cover', () => {
    const inbox = list([entry('a', { kind: 'merchant', short: true })])
    expect(ticked(inbox)).toEqual([])
    expect(ticked(inbox, say(NO_CHOICES, ['a'], 'book'))).toEqual(['a'])
  })

  it('counts one answer for every entry with the same question', () => {
    const inbox = list([entry('a', { questions: ['house:a'] }), entry('b', { questions: ['house:a'] }), entry('c')], { questions: [HOUSE] })
    expect(ticked(inbox)).toEqual(['c'])
    const c = answer(NO_CHOICES, inbox, 'house:a', 117)
    expect(ticked(inbox, c)).toEqual(['a', 'b', 'c'])
    expect(request(inbox, c).answers).toEqual({ a: { do: 'book', house_id: 117 }, b: { do: 'book', house_id: 117 }, c: { do: 'book' } })
    expect(ticked(inbox, answer(c, inbox, 'house:a', null))).toEqual(['c'])
  })

  it('needs both answers of an entry that is asked two things', () => {
    const item = { ...HOUSE, id: 'sku:a', what: 'sku' as const, choices: [101, 102] }
    const inbox = list([entry('a', { house_id: null, sku_id: null, questions: ['house:a', 'sku:a'] })], { questions: [HOUSE, item] })
    const c = answer(NO_CHOICES, inbox, 'house:a', 117)
    expect([...standingOf(inbox, c).asking]).toEqual(['a'])
    const both = answer(c, inbox, 'sku:a', 102)
    expect(request(inbox, both).answers).toEqual({ a: { do: 'book', house_id: 117, sku_id: 102 } })
    expect(skuOf(groupsOf(inbox)[0].lines[0], both)).toBe(102)
  })

  it('needs no answer and waits for nothing while a trade logged by hand takes its place', () => {
    const inbox = list([entry('a', { questions: ['house:a'], after: ['gone'], hand: { trades: [trade(1)], answer: 'take' } })], { questions: [HOUSE] })
    expect(request(inbox).answers).toEqual({ a: { do: 'book' } })
    expect(asksOf(inbox, NO_CHOICES, standingOf(inbox, NO_CHOICES))).toEqual([])
    expect(request(inbox, answerHand(NO_CHOICES, 'a', 'mine', 1)).answers).toEqual({ a: { do: 'book', hand: 'mine' } })
    // "Another trade": now it is asked what that trade would have answered
    let c = answerHand(NO_CHOICES, 'a', 'both', 1)
    expect([...standingOf(inbox, c).asking]).toEqual(['a'])
    expect(asksOf(inbox, c, standingOf(inbox, c)).map((a) => a.id)).toEqual(['house:a'])
    c = answer(c, inbox, 'house:a', 111)
    expect(ticked(inbox, c)).toEqual([]) // it still waits
    expect(request(inbox, say(c, ['a'], 'book')).answers).toEqual({ a: { do: 'book', hand: 'both', house_id: 111 } })
  })

  it('asks no more when another entry takes the only trade it named', () => {
    const hand = { trades: [trade(1)], answer: null }
    const inbox = list([entry('a', { hand }), entry('b', { hand })])
    expect(ticked(inbox)).toEqual([])
    const c = answerHand(NO_CHOICES, 'b', 'take', 1)
    expect(request(inbox, c).answers).toEqual({ a: { do: 'book' }, b: { do: 'book', hand: 'take', row: 1 } })
    expect(asksOf(inbox, c, standingOf(inbox, c)).map((a) => a.id)).toEqual(['b'])
    // an entry that is not booked takes nothing
    const { b } = c.entries
    for (const not of [{ say: 'later' }, { say: 'leave' }, { changed: true }] as const)
      expect([...standingOf(inbox, { ...c, entries: { b: { ...b, ...not } } }).asking]).toEqual(['a'])
    // kept as it is, the trade can be the same as several entries
    expect([...standingOf(inbox, answerHand(NO_CHOICES, 'b', 'mine', 1)).asking]).toEqual(['a'])
  })

  it('goes on asking while one of the trades it named is left', () => {
    const inbox = list(['a', 'b', 'c'].map((key) => entry(key, { hand: { trades: [trade(1), trade(2)], answer: null } })))
    const c = answerHand(NO_CHOICES, 'a', 'take', 1)
    expect([...standingOf(inbox, c).asking]).toEqual(['b', 'c'])
    expect(ticked(inbox, answerHand(c, 'b', 'take', 2))).toEqual(['a', 'b', 'c'])
  })

  it('goes on asking when the list names as many trades as it can, because the server may know another one', () => {
    const lists = [4, 5].map((n) => {
      const hand = { trades: Array.from({ length: n }, (_, i) => trade(i + 1)), answer: null }
      return list([entry('last', { hand }), ...hand.trades.map((t) => entry(`e${t.trade_id}`, { hand }))])
    })
    const asking = lists.map((inbox) => {
      const all = inbox.entries.slice(1).reduce((c, e, i) => answerHand(c, e.key, 'take', i + 1), NO_CHOICES)
      return [...standingOf(inbox, all).asking]
    })
    expect(asking).toEqual([[], ['last']])
  })

  it('takes no trade for a sale to a vendor that is not ticked', () => {
    const trades = [trade(1)]
    const inbox = list([entry('a', { kind: 'merchant', short: true, hand: { trades, answer: 'take' } }), entry('b', { hand: { trades, answer: null } })])
    expect([...standingOf(inbox, NO_CHOICES).asking]).toEqual(['b'])
    expect(ticked(inbox, say(NO_CHOICES, ['a'], 'book'))).toEqual(['a', 'b'])
  })

  it('gives a trade logged by hand to the entry that was answered last', () => {
    const hand = { trades: [trade(1), trade(2)], answer: null }
    const inbox = list([entry('a', { hand }), entry('b', { hand })])
    let c = answerHand(NO_CHOICES, 'a', 'take', 1)
    c = answerHand(c, 'b', 'mine', 1)
    expect(request(inbox, c).answers).toEqual({ b: { do: 'book', hand: 'mine', row: 1 } })
    expect(request(inbox, answerHand(c, 'a', 'mine', 1)).answers).toEqual({
      a: { do: 'book', hand: 'mine', row: 1 }, b: { do: 'book', hand: 'mine', row: 1 },
    })
    // picking another trade takes the answer along
    expect(request(inbox, pickTrade(c, 'b', 2)).answers).toEqual({ b: { do: 'book', hand: 'mine', row: 2 } })
    expect(request(inbox, pickTrade(NO_CHOICES, 'b', 2)).answers).toEqual({})
    // "The same" takes it from one that keeps it as well
    expect(request(inbox, answerHand(c, 'a', 'take', 1)).answers).toEqual({ a: { do: 'book', hand: 'take', row: 1 } })
  })

  it('takes a trade logged by hand from nobody with "Another trade" or by the pick alone', () => {
    const hand = { trades: [trade(1), trade(2)], answer: null }
    const inbox = list([entry('a', { hand }), entry('b', { hand })])
    const taken = answerHand(NO_CHOICES, 'a', 'take', 1)
    const a = { do: 'book', hand: 'take', row: 1 }
    expect(request(inbox, pickTrade(taken, 'b', 1)).answers).toEqual({ a })
    const c = answerHand(taken, 'b', 'both', 1)
    expect(request(inbox, c).answers).toEqual({ a, b: { do: 'book', hand: 'both' } })
    expect(request(inbox, answerHand(c, 'a', 'take', 1)).answers).toEqual({ a, b: { do: 'book', hand: 'both' } })
    // whoever picks a trade after "Another trade" is asked again
    expect([...standingOf(inbox, pickTrade(c, 'b', 2)).asking]).toEqual(['b'])
  })

  it('proposes each entry a trade that no other one has, so the same answer to all of them settles it', () => {
    const hand = { trades: [trade(1), trade(2), trade(3)], answer: null }
    const inbox = list(['a', 'b', 'c', 'd'].map((key) => entry(key, { hand })))
    for (const what of ['take', 'mine'] as const) {
      const c = ['a', 'b', 'c'].reduce((now, key) => answerHand(now, key, what, tradeOf(key, hand, now)), NO_CHOICES)
      expect(request(inbox, c).answers).toMatchObject({ a: { hand: what, row: 1 }, b: { hand: what, row: 2 }, c: { hand: what, row: 3 } })
      expect(tradeOf('d', hand, c)).toBe(1) // none is left
    }
    // who loses its trade is proposed the other one, and who picked one keeps the pick
    const c = answerHand(answerHand(NO_CHOICES, 'a', 'take', 1), 'b', 'take', 1)
    expect(tradeOf('a', hand, c)).toBe(2)
    expect(tradeOf('a', hand, pickTrade(c, 'a', 1))).toBe(1)
    expect(tradeOf('a', hand, answerHand(NO_CHOICES, 'b', 'both', 1))).toBe(1)
  })

  it('leaves "For me" out for good and says nothing about "Later"', () => {
    const inbox = list([entry('a'), entry('b'), entry('c')])
    const c = say(say(NO_CHOICES, ['a'], 'leave'), ['b'], 'later')
    expect(request(inbox, c).answers).toEqual({ a: { do: 'leave' }, c: { do: 'book' } })
  })
})

describe('one answer for all entries of a line', () => {
  const inbox = list([entry('a'), entry('b', { questions: ['house:a'] }), entry('c')], { questions: [HOUSE] })
  const line = { entries: inbox.entries }
  const of = (c: Choices) => answerFor(inbox.entries, c, standingOf(inbox, c))

  it('is shown when all have it', () => {
    expect(of(NO_CHOICES)).toBe('') // one of them asks something
    expect(of(answer(NO_CHOICES, inbox, 'house:a', 111))).toBe('book')
    expect(of(say(NO_CHOICES, ['a', 'b'], 'leave'))).toBe('')
    expect(of(say(NO_CHOICES, ['a', 'b', 'c'], 'later'))).toBe('later')
  })

  it('is given to all, and what asks something is booked once it is answered', () => {
    const mine = sayAll(NO_CHOICES, inbox, line, 'leave')
    expect(of(mine)).toBe('leave')
    const book = sayAll(mine, inbox, line, 'book')
    expect(ticked(inbox, book)).toEqual(['a', 'c'])
    expect([...standingOf(inbox, book).asking]).toEqual(['b'])
    expect(ticked(inbox, answer(book, inbox, 'house:a', 117))).toEqual(['a', 'b', 'c'])
  })
})

describe('a new list takes the choices over', () => {
  const both = { trades: [trade(1)], answer: null }
  const plan = { opp_id: 7, strategy: 'dip' as const }
  const old = list(
    [entry('later'), entry('hand', { hand: both }), entry('plan', { plan }), entry('asked', { questions: ['house:a'] }), entry('gone')],
    { questions: [HOUSE], stock: [{ sku_id: 5, ledger: 0, game: 3 }, { sku_id: 6, ledger: 9, game: 3 }, { sku_id: 7, ledger: 9, game: 3 }] },
  )
  let c = say(say(NO_CHOICES, ['later'], 'later'), ['gone'], 'leave')
  c = answerHand(c, 'hand', 'take', 1)
  c = say(linkPlan(c, old.entries[2], true), ['plan'], 'book')
  c = answer(c, old, 'house:a', 117)
  c = { ...c, costs: { '111:2': '20s' }, stock: { 5: { do: 'add', cost: '1g' }, 6: { do: 'used', cost: '' }, 7: { do: 'lost', cost: '' } }, wallet: true }

  it('keeps every answer when nothing has changed', () => {
    expect(request(old, takeOver(c, old))).toEqual(request(old, c))
    expect(ticked(old, takeOver(c, old))).toEqual(['hand', 'plan', 'asked'])
    // the same object: the page works the names of all items out anew when it is another one
    expect(takeOver(c, old).questions).toBe(c.questions)
  })

  it('drops the answers of an entry that is gone', () => {
    const now = takeOver(c, { ...old, entries: old.entries.slice(0, 4) })
    expect(Object.keys(now.entries).sort()).toEqual(['hand', 'later', 'plan'])
    expect(now.costs).toEqual({ '111:2': '20s' })
    expect(now.wallet).toBe(true)
  })

  it.each([
    ['the trade it took is not named any more', 'hand', list([entry('hand', { hand: { trades: [trade(2)], answer: 'take' } })])],
    ['no trade is named any more', 'hand', list([entry('hand')])],
    ['another plan is suggested', 'plan', list([entry('plan', { plan: { opp_id: 8, strategy: 'dip' } })])],
    ['no plan is suggested', 'plan', list([entry('plan')])],
    ['the question is not asked any more', 'asked', list([entry('asked', { house_id: 111 })])],
    ['the question is asked for others only', 'asked', list([entry('asked'), entry('x', { questions: ['house:a'] })], { questions: [HOUSE] })],
  ])('marks an entry as changed when %s, until the user has looked at it', (_, key, inbox) => {
    const now = takeOver(c, inbox)
    expect(now.entries[key].changed).toBe(true)
    expect(ticked(inbox, now)).not.toContain(key)
    expect(takeOver(now, inbox)).toEqual(now) // taking it over once more changes nothing
    const looked = say(now, [key], 'book')
    expect(ticked(inbox, takeOver(looked, inbox))).toContain(key)
  })

  it('takes an answer to a changed entry as a look at it', () => {
    const inbox = list([entry('hand', { hand: { trades: [trade(2)], answer: null } }), entry('plan', { plan: { opp_id: 8, strategy: 'dip' } })])
    const now = takeOver(c, inbox)
    expect(ticked(inbox, now)).toEqual([])
    expect(ticked(inbox, answerHand(now, 'hand', 'take', 2))).toEqual(['hand'])
    expect(ticked(inbox, linkPlan(now, inbox.entries[1], true))).toEqual(['plan'])
  })

  it('asks again when the question has other choices, and forgets the answer when it is gone', () => {
    const inbox = list([entry('asked', { questions: ['house:a'] })], { questions: [{ ...HOUSE, choices: [111, 114] }] })
    const now = takeOver(c, inbox)
    expect(now.questions).toEqual({})
    expect(now.entries.asked.changed).toBe(true)
    expect([...standingOf(inbox, now).asking]).toEqual(['asked'])
    expect(request(inbox, answer(now, inbox, 'house:a', 111)).answers).toEqual({ asked: { do: 'book', house_id: 111 } })
    expect(takeOver(c, list([entry('asked')])).questions).toEqual({})
  })

  it('marks nothing when the game has shown by now what the user had answered', () => {
    const item = { ...HOUSE, id: 'sku:owl', what: 'sku' as const, choices: [101, 102] }
    const before = list([entry('a', { house_id: null, questions: ['house:a'] }), entry('b', { sku_id: null, questions: ['sku:owl'] })], { questions: [HOUSE, item] })
    const answered = answer(answer(NO_CHOICES, before, 'house:a', 117), before, 'sku:owl', 101)
    const now = (a: Partial<AddonEntry>, b: Partial<AddonEntry>) => {
      const inbox = list([entry('a', a), entry('b', b)])
      return ticked(inbox, takeOver(answered, inbox))
    }
    expect(now({ house_id: 117 }, { sku_id: 101 })).toEqual(['a', 'b'])
    expect(now({ house_id: 111 }, { sku_id: 101 })).toEqual(['b'])
    expect(now({ house_id: 117 }, { sku_id: 102 })).toEqual(['a'])
    // what the user said to the entry itself stays
    const after = list([entry('a', { house_id: 117 }), entry('b', { sku_id: 101 })])
    expect(takeOver(answered, after)).toEqual(NO_CHOICES)
    expect(request(after, takeOver(say(answered, ['a'], 'leave'), after)).answers).toEqual({ a: { do: 'leave' }, b: { do: 'book' } })
  })

  it('does not mark "Another trade" when no trade is named any more: it is booked all the same', () => {
    const inbox = list([entry('hand')])
    const now = takeOver(answerHand(NO_CHOICES, 'hand', 'both', 1), inbox)
    expect(now.entries.hand?.changed).toBeUndefined()
    expect(request(inbox, now).answers).toEqual({ hand: { do: 'book' } })
    // but when the list is sure by now that it is the same as one, the user looks at it first
    const sure = list([entry('hand', { hand: { trades: [trade(2)], answer: 'take' } })])
    expect(ticked(sure, takeOver(answerHand(NO_CHOICES, 'hand', 'both', 1), sure))).toEqual([])
  })

  it('does not mark an entry whose trade was only picked, without an answer', () => {
    const inbox = list([entry('hand', { hand: { trades: [trade(1)], answer: null } })])
    expect({ ...takeOver(pickTrade(NO_CHOICES, 'hand', 2), inbox).entries.hand }).toEqual({})
  })

  it('keeps a stock answer only while the item differs in the same direction and nothing of it is open', () => {
    const stock = (lines: AddonStockRow[]) => Object.keys(takeOver(c, list([], { stock: lines })).stock)
    expect(stock([{ sku_id: 5, ledger: 1, game: 9 }, { sku_id: 6, ledger: 4, game: 3 }])).toEqual(['5', '6'])
    expect(stock([{ sku_id: 5, ledger: 4, game: 3 }, { sku_id: 6, ledger: 3, game: 4 }, { sku_id: 7, ledger: 9, game: 3, open: true }])).toEqual([])
  })

  it('links all plans or none, and a changed entry stays marked', () => {
    const inbox = list([entry('plan', { plan: { opp_id: 8, strategy: 'dip' } }), entry('b', { plan }), entry('c')])
    const all = linkPlans(takeOver(c, inbox), inbox.entries, true)
    expect(all.entries.plan).toMatchObject({ opp_id: 8, changed: true })
    expect(request(inbox, all).answers).toEqual({ b: { do: 'book', opp_id: 7 }, c: { do: 'book' } })
    expect(request(inbox, linkPlans(all, inbox.entries, false)).answers.b).toEqual({ do: 'book' })
    expect(request(inbox, linkPlan(all, inbox.entries[1], false)).answers.b).toEqual({ do: 'book' })
  })

  it('forgets after a booking what was sent, and keeps what stands on Later', () => {
    const waiting = answer(say(c, ['asked'], 'later'), old, 'house:a', 117)
    const left = forget(waiting, request(old, waiting))
    expect(left).toEqual({ entries: { later: waiting.entries.later, asked: waiting.entries.asked }, questions: waiting.questions, costs: {}, stock: {}, wallet: true })
    expect(forget(c, request(old, c)).questions).toEqual({})
    // the gold of the next upload waits for a tick of its own
    const gold = { ...old, gold: EXAMPLE.gold }
    expect(forget(c, request(gold, c)).wallet).toBe(false)
    expect(forget(c, { ...request(gold, c), wallet: false }).wallet).toBe(true)
    // one answer for two entries, and only one of them was sent
    const inbox = list([entry('a', { questions: ['house:a'] }), entry('b', { questions: ['house:a'] })], { questions: [HOUSE] })
    const half = say(answer(NO_CHOICES, inbox, 'house:a', 117), ['b'], 'later')
    expect(forget(half, request(inbox, half))).toEqual(half)
  })
})

describe('groups and lines', () => {
  it('has one line per item in each group, the largest sum first', () => {
    const inbox = list([
      entry('a', { kind: 'sale', qty: 20, total: 100 }), entry('b', { kind: 'sale', sku_id: 2, qty: 1, total: 300 }), entry('c', { kind: 'sale', qty: 4, total: 50 }),
      entry('d', { kind: 'craft', sku_id: 3, qty: 3, total: 0, crafts: 3 }), entry('e', { kind: 'craft', sku_id: 3, qty: 2, total: 0, crafts: 2 }), entry('f'),
      entry('g', { kind: 'craft', sku_id: 4, qty: 20, total: 0 }),
    ])
    const groups = groupsOf(inbox)
    expect(groups.map((g) => g.kind)).toEqual(['purchase', 'sale', 'craft'])
    expect(groups[1].lines.map((l) => [l.sku_id, l.entries.length, l.units, l.total])).toEqual([[2, 1, 1, 300], [1, 2, 24, 150]])
    expect(groups[2].lines.map((l) => [l.sku_id, l.units])).toEqual([[4, 20], [3, 5]]) // no money: the most units first
    expect(groups.flatMap((g) => g.lines).map((l) => countText(l.kind, l.entries))).toEqual(['1 purchase', '1 sale', '2 sales', '1 craft', '5 crafts'])
  })

  it('shows what a corrected trade becomes', () => {
    const [correction] = groupsOf(EXAMPLE).filter((g) => g.kind === 'correction')
    expect(correction.lines[0]).toMatchObject({ units: 10, total: 9_600 })
  })

  it('keeps goods whose item is asked in one line, named by the letter, and knows the item once it is answered', () => {
    const line = groupsOf(EXAMPLE).flatMap((g) => g.lines).find((l) => l.name === 'Tunic of the Owl')!
    expect(skuOf(line, NO_CHOICES)).toBeNull()
    expect(skuOf(line, answer(NO_CHOICES, EXAMPLE, line.question!, 102))).toBe(102)
    // another unknown item has a line of its own
    const sold = (name: string) => entry(name, { kind: 'sale', sku_id: null, name, questions: [`sku:${name}`] })
    const asked = (name: string) => ({ ...HOUSE, id: `sku:${name}`, what: 'sku' as const, choices: [] })
    const [{ lines }] = groupsOf(list([sold('one'), sold('two')], { questions: [asked('one'), asked('two')] }))
    expect(lines.map((l) => l.name)).toEqual(['one', 'two'])
  })

  it('counts how the entries of a line stand, and knows the first question', () => {
    const inbox = list(
      [
        entry('ticked'), entry('mine', { hand: { trades: [trade(1)], answer: 'take' } }), entry('ask', { questions: ['house:a'] }), entry('hand', { hand: { trades: [trade(2)], answer: null } }),
        entry('short', { short: true }), entry('waits', { after: ['gone'] }), entry('left'), entry('later'), entry('changed'),
      ],
      { questions: [HOUSE] },
    )
    const c: Choices = { ...say(say(NO_CHOICES, ['left'], 'leave'), ['later'], 'later') }
    c.entries = { ...c.entries, changed: { changed: true } }
    const [line] = groupsOf(inbox)[0].lines
    expect(lineState(line, c, standingOf(inbox, c))).toEqual({ ticked: 2, logged: 1, asking: 2, questions: 2, ask: 'house:a', short: 1, waits: 1, left: 1, later: 1, changed: 1 })
    const answered = answer(c, inbox, 'house:a', 111)
    expect(lineState(line, answered, standingOf(inbox, answered))).toMatchObject({ asking: 1, questions: 1, ask: 'hand' })
  })

  it.each([
    ['one that several entries share', 1, [entry('a', { questions: ['house:a'] }), entry('b', { questions: ['house:a'] })]],
    ['two of one entry', 2, [entry('a', { questions: ['house:a', 'house:b'] })]],
  ])('counts the questions of a line, not its entries: %s', (_, questions, entries) => {
    const inbox = list(entries, { questions: [HOUSE, { ...HOUSE, id: 'house:b' }] })
    const of = (c: Choices) => lineState(groupsOf(inbox)[0].lines[0], c, standingOf(inbox, c))
    expect(of(NO_CHOICES)).toMatchObject({ asking: entries.length, questions })
    if (questions > 1) expect(of(answer(NO_CHOICES, inbox, 'house:a', 111))).toMatchObject({ asking: 1, questions: 1, ask: 'house:b' })
  })

  it('ticks a whole line and takes the tick away, but answers no question and brings nothing back that was left out', () => {
    const inbox = list([entry('a'), entry('b'), entry('left'), entry('ask', { questions: ['house:a'] })], { questions: [HOUSE] })
    const [line] = groupsOf(inbox)[0].lines
    const start = say(NO_CHOICES, ['left'], 'leave')
    const off = tickLine(start, inbox, line)
    expect(request(inbox, off).answers).toEqual({ left: { do: 'leave' } })
    // a part of it is ticked: the click ticks the rest
    expect(ticked(inbox, tickLine(say(off, ['a'], 'book'), inbox, line))).toEqual(['a', 'b'])
    expect([...standingOf(inbox, off).asking]).toEqual(['ask'])
    // nothing else is there to tick
    expect(ticked(inbox, tickLine(say(off, ['a', 'b', 'left'], 'leave'), inbox, line))).toEqual(['a', 'b', 'left'])
  })

  it('puts goods the ledger does not know in a list of their own, and those with open entries in another', () => {
    const { tooMany, unknown, open } = stockLists([...EXAMPLE.stock, { sku_id: 7, ledger: 40, game: 0 }])
    expect(tooMany.map((l) => l.sku_id)).toEqual([7])
    expect(unknown.map((l) => l.sku_id)).toEqual([60])
    expect(open.map((l) => l.sku_id)).toEqual([1, 3, 4, 5, 90, 91])
  })

  it('names the item the user found, which the list does not know', () => {
    const inbox = list([entry('a', { sku_id: null, questions: ['sku:x'] })], { questions: [{ ...HOUSE, id: 'sku:x', what: 'sku', choices: [] }] })
    expect(itemsOf(inbox, {})).toBe(inbox.items)
    const found: AddonItem = { item_id: 9, name: 'Found', suffix_name: null, bonus_key: '', quality: 2, icon: null }
    expect(itemsOf(inbox, answer(NO_CHOICES, inbox, 'sku:x', 777, found).questions)[777]).toEqual(found)
  })

  it('tells items apart that look the same', () => {
    const it = (item_id: number, bonus_key: string, suffix_name = 'of the Owl'): AddonItem => ({ item_id, name: 'Tunic', suffix_name, bonus_key, quality: 2, icon: null })
    expect(choiceNames({ 1: it(9_809, '12728'), 2: it(9_810, ''), 3: it(9_809, '', 'of the Bear') }, [1, 2, 3, 4])).toEqual([
      'Tunic of the Owl (9809, 12728)', 'Tunic of the Owl (9810)', 'Tunic of the Bear', 'item 4',
    ])
  })
})

describe('the button', () => {
  const r = (book: number, leave: number, stock: number, wallet: boolean): AddonBookRequest => ({
    rev: 'x', costs: {}, wallet,
    answers: Object.fromEntries(Array.from({ length: book + leave }, (_, i) => [`k${i}`, { do: i < book ? 'book' : 'leave' } as const])),
    stock: Object.fromEntries(Array.from({ length: stock }, (_, i) => [String(i), { do: 'used' } as const])),
  })
  it.each([
    [r(42, 0, 2, true), 'Book 42 entries, 2 stock corrections and the gold', 'Booked: 42 entries, 2 stock corrections and the gold.'],
    [r(1, 0, 0, false), 'Book 1 entry', 'Booked: 1 entry.'],
    [r(0, 0, 1, false), 'Book 1 stock correction', 'Booked: 1 stock correction.'],
    [r(0, 0, 0, true), 'Book the gold', 'Booked: the gold.'],
    [r(7, 1, 0, true), 'Book 7 entries and the gold, leave out 1', 'Booked: 7 entries and the gold. Left out: 1 entry.'],
    [r(0, 3, 0, false), 'Leave out 3 entries', 'Left out: 3 entries.'],
  ])('names what it sends (%#)', (body, label, done) => {
    expect(isEmpty(body)).toBe(false)
    expect(bookLabel(body)).toBe(label)
    expect(doneText(body, list([]))).toBe(done)
  })

  it('says what is still in the list after the booking: a sale to a vendor whose purchase waits', () => {
    const sold = entry('k1', { kind: 'merchant' })
    const now = list([sold, entry('k3'), entry('new')])
    expect(doneText(r(3, 1, 0, true), now)).toBe(
      'Booked: 2 entries and the gold. Left out: 1 entry. Still in the list: 1 entry, because your ledger does not hold the goods yet.',
    )
    expect(doneText(r(2, 0, 0, false), list([entry('k0'), sold]))).toBe('Still in the list: 2 entries, because your ledger does not hold the goods yet.')
    expect(doneText(r(3, 0, 0, false), undefined)).toBe('Booked: 3 entries.') // the new list could not be loaded
  })

  it('is there as long as there is an entry, a difference in the stock or gold to enter', () => {
    const work: Partial<AddonInbox>[] = [{ entries: [entry('a')] }, { stock: [{ sku_id: 1, ledger: 0, game: 3 }] }, { gold: EXAMPLE.gold }]
    expect(work.map((more) => hasWork(list([], more)))).toEqual([true, true, true])
    expect(hasWork(list([], { stock_equal: 38, not_booked: EXAMPLE.not_booked, not_booked_total: 2 }))).toBe(false)
  })

  it('has nothing to send without an answer, a stock answer or the gold', () => {
    const nothing = { ...r(0, 0, 0, false), costs: { '111:2': 20 } }
    expect(isEmpty(nothing)).toBe(true)
    expect(bookLabel(nothing)).toBe('Book')
    expect(isEmpty(request(EXAMPLE))).toBe(false)
    expect(request(list([]), start({ wallet: true })).wallet).toBe(false) // no gold is proposed
    expect(request(EXAMPLE).wallet).toBe(false) // not ticked beforehand
    expect(request(EXAMPLE, start({ wallet: true })).wallet).toBe(true)
  })

  it('leaves out a cost that is empty, 0 or no amount', () => {
    const c = start({ costs: { '111:1': '', '111:2': '0', '111:3': 'abc', '111:4': '20s' }, stock: { 60: { do: 'add', cost: '' }, 61: { do: 'lost', cost: '9g' } } })
    const { costs, stock } = request(EXAMPLE, c)
    expect(costs).toEqual({ '111:4': 2_000 })
    expect(stock).toStrictEqual({ 60: { do: 'add' }, 61: { do: 'lost' } })
  })

  it('is held back by a cost that cannot be read', () => {
    const wrong = (more: Partial<Choices>) => wrongCost(start(more))
    expect(wrong({ costs: { '111:2': '', '111:3': '12x' } })).toBe('12x')
    expect(wrong({ stock: { 60: { do: 'add', cost: 'much' } } })).toBe('much')
    expect(wrong({ stock: { 60: { do: 'lost', cost: 'much' } } })).toBeUndefined()
    expect(wrong({ costs: { '111:2': '20s' }, stock: { 60: { do: 'add', cost: '' } } })).toBeUndefined()
  })

  it('sends no cost that is not on the page: a typed one keeps its line when nothing is missing any more', () => {
    const unknown = [{ house_id: 111, sku_id: 2, qty: 12 }]
    const c = start({ costs: { '111:2': '20s', '117:3': '1g', '111:4': '' } })
    const lines = unknownLines(unknown, c)
    expect(lines).toEqual([...unknown, { house_id: 117, sku_id: 3, qty: 0 }])
    expect(Object.keys(request(EXAMPLE, c).costs)).toEqual(lines.map(costKey))
    expect(unknownLines(unknown, NO_CHOICES)).toEqual(unknown)
  })
})

describe('sentences', () => {
  it('names the trade the ledger refuses', () => {
    expect(refusal(example.refusal as never, EXAMPLE.items, UTC).text).toBe(
      'Your ledger refuses this: the sale of 8 Cloth for 90s 00c on 27 Dec 20:12 would not have its units any more. Often the same trade is in the ledger twice: change or delete that one.',
    )
    const other = (side: 'buy' | 'craft_in') => refusal({ error: '', trade: { ...example.refusal.trade, side, sku_id: 999 } }, EXAMPLE.items, UTC).text
    expect(other('buy')).toContain('the purchase of 8 units for 90s 00c on 27 Dec 20:12 would')
    expect(other('craft_in')).toContain('the craft that used 8 units on 27 Dec 20:12 would')
    expect(refusal({ error: 'the cut exceeds the sale total', trade: null }, {}, UTC)).toEqual({ text: 'Your ledger refuses this: The cut exceeds the sale total.' })
  })

  it('says why the server did not do it', () => {
    const says = (status: number, body: { error: string }) => problemOf(new ApiError(status, body.error, body), EXAMPLE)
    expect(says(409, { error: 'the list has changed' })).toEqual({ text: 'The list has changed. Look at it again.' })
    expect(says(404, { error: 'no such booking' })).toEqual({ text: 'The list has changed. Look at it again.' })
    expect(says(400, example.refusal)).toMatchObject({ sku: 1, text: expect.stringContaining('the sale of 8 Cloth for 90s 00c') })
    expect(says(400, example.answer).text).toMatch(/^Cloth, 28 Dec \d\d:04: an answer is missing\.$/)
    expect(says(400, { error: 'units are missing', key: '60' } as never).text).toBe('Stew: units are missing.')
    expect(says(400, { error: 'an answer is missing', key: EXAMPLE.entries.at(-1)!.key } as never).text).toMatch(/^Tunic of the Owl, .+: an answer is missing\.$/)
    expect(says(503, { error: 'another import is running; try again in a moment' })).toEqual({ text: 'Another import is running; try again in a moment.' })
    expect(says(500, { error: 'internal error (KeyError)' })).toEqual({ text: 'Internal error (KeyError).' })
    for (const e of [new TypeError('Failed to fetch'), new ApiError(500, '500'), new ApiError(502, '502 Bad Gateway')]) expect(problemOf(e).text).toBe('The server does not answer. Try again in a moment.')
  })

  it.each([
    ['2026-12-20T18:03:00Z', '2026-12-24T19:40:00Z', 212, '212 notes from 20 to 24 December are missing.'],
    ['2026-11-28T18:03:00Z', '2026-12-03T19:40:00Z', 1_200, '1,200 notes from 28 November to 3 December are missing.'],
    ['2026-12-24T18:03:00Z', '2026-12-24T19:40:00Z', 1, '1 note from 24 December, 18:03 to 19:40, is missing.'],
  ])('says what is missing from %s to %s', (from, to, records, text) => {
    expect(missingText({ from, to, records }, UTC)).toBe(text)
  })

  it('writes a time as day, month and minute', () => {
    expect(shortTime('2026-12-24T21:14:09Z', UTC)).toBe('24 Dec 21:14')
    expect(shortTime('2026-12-24T23:30:00Z', 'Europe/Berlin')).toBe('25 Dec 00:30')
  })

  it('counts one that goes as one', () => {
    expect([1, -1, 0, 2, 1_000].map((n) => plural(n, 'unit'))).toEqual(['1 unit', '-1 unit', '0 units', '2 units', '1,000 units'])
    expect([sameText(1), sameText(2)]).toEqual(['1 item is the same in the ledger and in the game', '2 items are the same in the ledger and in the game'])
  })

  it('makes a sentence of a text of the server', () => {
    expect(sentence('another import is running; try again in a moment')).toBe('Another import is running; try again in a moment.')
    expect(sentence('it ends. Here.')).toBe('It ends. Here.')
  })

  it('compares versions by their numbers', () => {
    expect([isOlder('1.0', '1.1'), isOlder('1.9', '1.10'), isOlder('1.0', '1.0'), isOlder('2.0', '1.10')]).toEqual([true, true, false, false])
  })

  it('says what is wrong with a cost, and nothing about an empty one', () => {
    expect(costError(' ')).toBeNull()
    expect(costError('20s')).toBeNull()
    expect(costError('a lot')).toBe('Enter an amount, e.g. 20s or 1g 50s')
    expect(costError('12,5')).toBe('Use a point for decimals (12.5); a comma only groups thousands (1,500)')
    expect([costError('400000g'), costError('400000g 1c')]).toEqual([null, 'Too much: 400,000 gold at most'])
  })

  it('tells what an upload brought', () => {
    const upload: AddonUpload = { damaged: 0, new: 0, known: 9, changed: 0, too_old: 0, skipped: {}, left_over: 0, characters: [] }
    const told = (more: Partial<AddonUpload>) => uploadTexts({ ...upload, ...more })
    expect(told({})).toEqual([{ text: 'Nothing new in this file.' }])
    expect(told({ new: 34, damaged: 1, changed: 1, too_old: 2, skipped: { incomplete: 1, damaged: 2 }, left_over: 1_200 })).toEqual([
      { text: '34 new notes from the game.' },
      { text: '1,200 more notes did not fit. Book these, then upload the file again.', warn: true },
      { text: '1 part of the file could not be read. Choose it again: the game may still have been writing it.', warn: true },
      { text: '1 note differs from what is here already. The first version stays.' },
      { text: '2 notes from more than 80 days ago are left out.' },
      { text: '3 notes could not be used.' },
    ])
    // of a file that was cut nobody knows whether something new was in it
    expect(told({ damaged: 2 }).map((t) => t.text)).toEqual(['2 parts of the file could not be read. Choose it again: the game may still have been writing it.'])
    expect(told({ changed: 2, too_old: 1 }).slice(1)).toEqual([
      { text: '2 notes differ from what is here already. The first version stays.' },
      { text: '1 note from more than 80 days ago is left out.' },
    ])
    const who = (result: AddonUpload['characters'][number]['result']) => told({ characters: [{ name: 'Testbert Beispiel', faction: 'Alliance', result }] })[1]
    expect(who('accepted')).toBeUndefined()
    expect(who('ruleset')).toEqual({ text: 'Testbert Beispiel is left out: it does not play on a Normal realm, the only kind this tool knows.', warn: true })
    expect(who('region').text).toContain('does not play in Europe')
    expect(who('other_user').text).toContain('belongs to another user')
    expect(who('off').text).toContain('is switched off')
    // It is not under "Characters" as long as the game has not said its name and faction.
    for (const c of [{ name: '', faction: 'Alliance' }, { name: 'Testbert Beispiel', faction: '' }])
      expect(told({ characters: [{ ...c, result: 'off' }] })[1]).toEqual({
        text: 'The game did not say who one of your characters is. Its notes are kept: log in with it once more, then upload the new file.', warn: true,
      })
    expect(told({ characters: [{ name: '', faction: '', result: 'region' }] })[1].text).toBe('One of your characters is left out: it does not play in Europe.')
  })

  it('offers "Put back" only for what the user decided', () => {
    expect(EXAMPLE.not_booked.map((n) => canPutBack(n.reason))).toEqual([false, true])
    expect(canPutBack('deleted')).toBe(true)
  })
})
