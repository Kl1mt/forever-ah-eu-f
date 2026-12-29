// What the import page works out from the server's list and the user's choices (spec 13
// section 6). The components only show it. No request and no clock in here.
import {
  type AddonAnswer,
  type AddonAnswerRefusal,
  type AddonBookRequest,
  type AddonEntry,
  type AddonHand,
  type AddonHandAnswer,
  type AddonInbox,
  type AddonItem,
  type AddonKind,
  type AddonQuestion,
  type AddonReason,
  type AddonRefusal,
  type AddonStockAnswer,
  type AddonStockRow,
  type AddonTradeRef,
  type AddonUnknown,
  type AddonUpload,
  ApiError,
} from '@/lib/api'
import { formatGold, formatInt, goldError, parseGold } from '@/lib/format'

/** The addon's file, where the game writes it, and the largest one the server takes. */
export const FILE_NAME = 'ForeverAHTrader.lua'
export const FILE_FOLDER = 'World of Warcraft/_forever_/WTF/Account/<account>/SavedVariables'
export const MAX_FILE = 8_000_000

// ------------------------------------------------------------------ what the user chose

/** What the user did to one entry. What they did not touch is missing: it follows from the list. */
export interface EntryChoice {
  /** "Book", "For me" or "Leave out", "Later". */
  say?: 'book' | 'leave' | 'later'
  /** The answer about trades logged by hand, and which of them was picked. */
  hand?: AddonHandAnswer
  row?: number
  /** The plan it is linked to. */
  opp_id?: number
  /** The list no longer offers a part of the answer: not ticked until the user has looked at it. */
  changed?: true
}

export interface Choices {
  entries: Record<string, EntryChoice>
  /** By question: what it asks for, the house or item, and the entries it was given for. `item`: found
   * by searching, so the list does not name it. */
  questions: Record<string, { what: AddonQuestion['what']; value: number; keys: string[]; item?: AddonItem }>
  /** The text in "cost of one", by `costKey`. */
  costs: Record<string, string>
  /** By sku. `cost` is the text in its "cost of one". */
  stock: Record<string, { do: AddonStockAnswer['do']; cost: string }>
  /** Enter the gold. Never ticked beforehand: only the user knows whether a character is missing in it. */
  wallet: boolean
}

export const NO_CHOICES: Choices = { entries: {}, questions: {}, costs: {}, stock: {}, wallet: false }

/** The field of an entry, and of its answer, that a question asks for. */
const FIELD = { house: 'house_id', sku: 'sku_id' } as const

/** Units are missing in the game ("Used by me", "Lost"), or the ledger does not know them ("Add"). */
const adds = (line: AddonStockRow) => line.game > line.ledger

/**
 * The choices as far as a new list still offers them, whatever brought it. An entry that loses a
 * part of its answer is marked. Taking the result over once more changes nothing.
 */
export function takeOver(choices: Choices, inbox: AddonInbox): Choices {
  const byKey = new Map(inbox.entries.map((e) => [e.key, e]))
  const lost = new Set<string>()
  const questions: Choices['questions'] = {}
  for (const [id, answer] of Object.entries(choices.questions)) {
    const q = inbox.questions.find((x) => x.id === id)
    const offered = q != null && (q.choices.length === 0 || q.choices.includes(answer.value))
    const keys = answer.keys.filter((key) => offered && byKey.get(key)?.questions?.includes(id))
    if (offered) questions[id] = { ...answer, keys }
    for (const key of answer.keys) {
      // The game can have shown by now what the user had answered. Then nothing is lost.
      if (!keys.includes(key) && byKey.get(key)?.[FIELD[answer.what]] !== answer.value) lost.add(key)
    }
  }

  // The same object while nothing is lost: the names of all items hang on it.
  const answered = lost.size || Object.keys(questions).length < Object.keys(choices.questions).length ? questions : choices.questions

  const entries: Choices['entries'] = {}
  for (const e of inbox.entries) {
    const kept: EntryChoice = { ...choices.entries[e.key] }
    if (lost.has(e.key)) kept.changed = true
    if (kept.row != null && !e.hand?.trades.some((t) => t.trade_id === kept.row)) {
      // "Another trade" loses nothing when no trade is named any more: it is booked all the same.
      if (kept.hand && (e.hand || kept.hand !== 'both')) kept.changed = true
      delete kept.hand
      delete kept.row
    }
    if (kept.opp_id != null && kept.opp_id !== e.plan?.opp_id) {
      kept.changed = true
      delete kept.opp_id
    }
    if (Object.keys(kept).length) entries[e.key] = kept
  }

  const stock: Choices['stock'] = {}
  for (const line of inbox.stock) {
    const answer = choices.stock[line.sku_id]
    if (answer && !line.open && (answer.do === 'add') === adds(line)) stock[line.sku_id] = answer
  }
  return { ...choices, entries, questions: answered, stock }
}

const edit = (choices: Choices, key: string, change: EntryChoice): Choices => ({
  ...choices,
  entries: { ...choices.entries, [key]: { ...choices.entries[key], changed: undefined, ...change } },
})

/** "Book", "For me" or "Leave out", "Later" for one entry or for all of a line. */
export function say(choices: Choices, keys: string[], what: EntryChoice['say']): Choices {
  const entries = { ...choices.entries }
  for (const key of keys) entries[key] = { ...entries[key], say: what, changed: undefined }
  return { ...choices, entries }
}

/** The trade logged by hand that an answer is about: the one the user picked, else the first that no
 * other entry has. With the same one for two entries, each answer would undo the one before. */
export function tradeOf(key: string, { trades }: AddonHand, { entries }: Choices): number {
  const given = Object.values(entries).filter((c) => c.hand === 'take' || c.hand === 'mine')
  const free = trades.find((t) => !given.some((c) => c.row === t.trade_id))
  return entries[key]?.row ?? (free ?? trades[0]).trade_id
}

/**
 * The answer about a trade logged by hand. The trade can become one entry's only, or stay as it is
 * for several (`mine`), so the newest answer takes it away from the others. It also ticks the entry.
 */
export function answerHand(choices: Choices, key: string, hand: AddonHandAnswer, row: number): Choices {
  const entries = { ...choices.entries }
  for (const [other, c] of Object.entries(entries)) {
    if (c.row !== row || hand === 'both' || c.hand === 'both') continue
    if (hand === 'take' || c.hand === 'take') entries[other] = { ...c, hand: undefined, row: undefined }
  }
  return edit({ ...choices, entries }, key, { hand, row, say: undefined })
}

/** Which of several trades logged by hand is meant. An answer that was given goes along. */
export function pickTrade(choices: Choices, key: string, row: number): Choices {
  const hand = choices.entries[key]?.hand
  return hand && hand !== 'both' ? answerHand(choices, key, hand, row) : edit(choices, key, { row, hand: undefined })
}

/** The house or item of every entry with this question. Null takes the answer back. */
export function answerQuestion(choices: Choices, inbox: AddonInbox, { id, what }: AddonQuestion, value: number | null, item?: AddonItem): Choices {
  const keys = inbox.entries.filter((e) => e.questions?.includes(id)).map((e) => e.key)
  const questions = { ...choices.questions }
  if (value == null) delete questions[id]
  else questions[id] = { what, value, keys, item }
  const entries = { ...choices.entries }
  for (const key of keys) if (entries[key]?.changed) entries[key] = { ...entries[key], changed: undefined }
  return { ...choices, entries, questions }
}

/** Links one entry to its plan, or takes the link away. */
export const linkPlan = (choices: Choices, e: AddonEntry, on: boolean) => edit(choices, e.key, { opp_id: on ? e.plan?.opp_id : undefined })

/** "link all / none". It is no look at the single entry, so what is marked as changed stays so. */
export function linkPlans(choices: Choices, of: AddonEntry[], on: boolean): Choices {
  const entries = { ...choices.entries }
  for (const e of of) if (e.plan) entries[e.key] = { ...entries[e.key], opp_id: on ? e.plan.opp_id : undefined }
  return { ...choices, entries }
}

/** The choices without those that `sent` has carried out. */
export function forget(choices: Choices, sent: AddonBookRequest): Choices {
  const left = (key: string) => !(key in sent.answers)
  return {
    entries: Object.fromEntries(Object.entries(choices.entries).filter(([key]) => left(key))),
    questions: Object.fromEntries(Object.entries(choices.questions).filter(([, q]) => q.keys.some(left))),
    costs: {},
    stock: {},
    wallet: choices.wallet && !sent.wallet,
  }
}

// ------------------------------------------------------------------ what follows from it

export interface Standing {
  /** Entries that would be booked now. */
  ticked: Set<string>
  /** Entries that cannot be booked before the user has answered something. */
  asking: Set<string>
  /** By entry that is not ticked: the purchases and crafts it waits for. Some may not be in the list. */
  waits: Map<string, string[]>
  /** Trades logged by hand that become ticked entries. */
  taken: Set<number>
}

/** The list names no more trades logged by hand than these for one entry, though there may be others. */
const NAMED = 5

/** What is said about the trades logged by hand: null when there is nothing to say, because none is
 * named or other entries take them all. */
export function handAnswer(e: AddonEntry, choices: Choices, taken: Set<number>): AddonHandAnswer | 'ask' | null {
  if (!e.hand) return null
  const said = choices.entries[e.key]?.hand ?? e.hand.answer
  if (said) return said
  return e.hand.trades.length < NAMED && e.hand.trades.every((t) => taken.has(t.trade_id)) ? null : 'ask'
}

/** It writes trades of its own: one that takes over or keeps a trade logged by hand does not, so
 * neither its questions nor what it waits for count. */
const writes = (hand: ReturnType<typeof handAnswer>) => hand == null || hand === 'both'

function takenTrades(inbox: AddonInbox, choices: Choices): Set<number> {
  const taken = new Set<number>()
  for (const e of inbox.entries) {
    const c = choices.entries[e.key]
    if (!e.hand || c?.changed || c?.say === 'leave' || c?.say === 'later' || (e.short && c?.say !== 'book')) continue
    if ((c?.hand ?? e.hand.answer) !== 'take') continue
    for (const t of e.hand.trades) if (e.hand.answer || t.trade_id === c?.row) taken.add(t.trade_id)
  }
  return taken
}

/** The items whose units it takes: a purchase or a craft of them comes first. */
function takes(e: AddonEntry, { questions }: Choices): (number | null | undefined)[] {
  if (e.kind === 'craft') return (e.reagents ?? []).map((r) => r.sku_id)
  if (e.kind !== 'sale' && e.kind !== 'merchant') return []
  return [e.sku_id ?? e.questions?.map((id) => questions[id]).find((q) => q?.what === 'sku')?.value]
}

/** One pass in the order of time, because an entry is ticked only when nothing before it is open. */
export function standingOf(inbox: AddonInbox, choices: Choices): Standing {
  const taken = takenTrades(inbox, choices)
  const ticked = new Set<string>()
  const asking = new Set<string>()
  const waits: Standing['waits'] = new Map()
  const left = new Set<string>()
  // By item, the first purchase or craft of it that is open. `after` names those that are open by
  // themselves; the user can put off others.
  const open = new Map<number | null | undefined, string>()
  for (const e of inbox.entries) {
    const c = choices.entries[e.key]
    if (c?.say === 'leave') {
      left.add(e.key)
      continue
    }
    const hand = handAnswer(e, choices, taken)
    const named = (e.after ?? []).filter((key) => !ticked.has(key) && !left.has(key))
    const before = writes(hand) ? [...named, ...takes(e, choices).flatMap((sku) => open.get(sku) ?? [])] : []
    if (c?.say !== 'later' && (hand === 'ask' || (writes(hand) && e.questions?.some((id) => !choices.questions[id])))) asking.add(e.key)
    else if (!c?.changed && (c?.say === 'book' || (!c?.say && !e.short && !before.length))) {
      ticked.add(e.key)
      continue
    }
    if (before.length) waits.set(e.key, before)
    if ((e.kind === 'purchase' || e.kind === 'craft') && !open.has(e.sku_id)) open.set(e.sku_id, e.key)
  }
  return { ticked, asking, waits, taken }
}

/** The questions that keep an entry from being booked: about a trade logged by hand it is the entry's own. */
export const openAsks = (e: AddonEntry, choices: Choices, { taken }: Standing): string[] =>
  handAnswer(e, choices, taken) === 'ask' ? [e.key] : (e.questions ?? []).filter((id) => !choices.questions[id])

/** Something the user is asked: about a trade logged by hand (one entry), or for a house or an item
 * (all entries with the same cause). */
export type Ask = { id: string; answered: boolean; entries: AddonEntry[]; question?: AddonQuestion }

/** Every question that matters as the choices stand, answered ones too: they stay where they are. */
export function asksOf(inbox: AddonInbox, choices: Choices, { taken }: Standing): Ask[] {
  const asks: Ask[] = []
  const seen = new Set<string>()
  for (const e of inbox.entries) {
    const c = choices.entries[e.key]
    if (c?.say === 'leave' || c?.say === 'later') continue
    const hand = handAnswer(e, choices, taken)
    if (hand && !e.hand?.answer) asks.push({ id: e.key, answered: hand !== 'ask', entries: [e] })
    if (!writes(hand)) continue
    for (const id of e.questions ?? []) {
      const question = inbox.questions.find((q) => q.id === id)
      if (!question || seen.has(id)) continue
      seen.add(id)
      asks.push({ id, answered: id in choices.questions, entries: inbox.entries.filter((x) => x.questions?.includes(id)), question })
    }
  }
  return asks
}

// ------------------------------------------------------------------ groups and lines

/** All entries of one kind and item. */
export interface Line {
  id: string
  kind: AddonKind
  /** Null while the item is asked: then `question` is the question. */
  sku_id: number | null
  question?: string
  /** What the letter calls the goods, while the item is asked. */
  name?: string
  entries: AddonEntry[]
  units: number
  total: number
}

export interface Group {
  kind: AddonKind
  lines: Line[]
}

const KINDS: AddonKind[] = ['purchase', 'sale', 'craft', 'merchant', 'lost', 'correction']
const WORDS: Record<AddonKind, [one: string, many: string]> = {
  purchase: ['purchase', 'purchases'],
  sale: ['sale', 'sales'],
  craft: ['craft', 'crafts'],
  merchant: ['sale', 'sales'],
  lost: ['lost deposit', 'lost deposits'],
  correction: ['correction', 'corrections'],
}

/** One entry, named outside its group. */
export const KIND_WORD: Record<AddonKind, string> = {
  purchase: 'purchase',
  sale: 'sale',
  craft: 'craft',
  merchant: 'vendor sale',
  lost: 'lost deposit',
  correction: 'correction',
}

/** `12 sales`. An entry of crafts can hold several. */
export const countText = (kind: AddonKind, entries: AddonEntry[]) =>
  plural(entries.reduce((n, e) => n + (e.crafts ?? 1), 0), ...WORDS[kind])

/** Units and money of an entry; of a correction those that the trade gets. */
export const amountOf = (e: AddonEntry) => ({ units: e.qty + (e.trade?.qty ?? 0), total: e.total + (e.trade?.total ?? 0) })

/** One line per item in every group, the largest sum first. It depends on the list alone, so no line
 * moves while the user answers. */
export function groupsOf(inbox: AddonInbox): Group[] {
  const asked = new Set(inbox.questions.filter((q) => q.what === 'sku').map((q) => q.id))
  const lines = new Map<string, Line>()
  for (const e of inbox.entries) {
    const question = e.questions?.find((id) => asked.has(id))
    const id = `${e.kind}:${e.sku_id ?? question}`
    let line = lines.get(id)
    if (!line) lines.set(id, (line = { id, kind: e.kind, sku_id: e.sku_id, question, name: e.name, entries: [], units: 0, total: 0 }))
    const { units, total } = amountOf(e)
    line.entries.push(e)
    line.units += units
    line.total += total
  }
  const all = [...lines.values()].sort((a, b) => b.total - a.total || b.units - a.units)
  return KINDS.map((kind) => ({ kind, lines: all.filter((l) => l.kind === kind) })).filter((g) => g.lines.length)
}

/** How the entries of a line stand, in numbers, and their open questions: how many, because one
 * answer can be for several entries, and the first of them. */
export function lineState({ entries }: Line, choices: Choices, standing: Standing) {
  const state = { ticked: 0, asking: 0, changed: 0, short: 0, waits: 0, left: 0, later: 0, logged: 0 }
  const asks = new Set<string>()
  for (const e of entries) {
    const c = choices.entries[e.key]
    if (e.hand?.answer) state.logged += 1
    if (standing.ticked.has(e.key)) state.ticked += 1
    else if (c?.say === 'leave') state.left += 1
    else if (c?.say === 'later') state.later += 1
    else if (standing.asking.has(e.key)) {
      state.asking += 1
      for (const id of openAsks(e, choices, standing)) asks.add(id)
    } else if (c?.changed) state.changed += 1
    else if (e.short) state.short += 1
    else state.waits += 1
  }
  return { ...state, questions: asks.size, ask: [...asks][0] }
}
export type LineState = ReturnType<typeof lineState>

/** A click on the tick of a line: all of it, or none ("Later"). It does not touch what asks, nor what
 * was left out as long as there is something else. */
export function tickLine(choices: Choices, inbox: AddonInbox, line: Line): Choices {
  const { ticked, asking } = standingOf(inbox, choices)
  const keys = line.entries.map((e) => e.key).filter((key) => !asking.has(key))
  const rest = keys.filter((key) => choices.entries[key]?.say !== 'leave')
  const those = rest.length ? rest : keys
  return say(choices, those, those.every((key) => ticked.has(key)) ? 'later' : 'book')
}

/** What "Book", "For me" and "Later" show for these entries: the answer they share, if they do. */
export function answerFor(entries: AddonEntry[], choices: Choices, { ticked }: Standing): NonNullable<EntryChoice['say']> | '' {
  const of = (e: AddonEntry) => {
    const said = choices.entries[e.key]?.say
    return ticked.has(e.key) ? 'book' : said === 'leave' || said === 'later' ? said : ''
  }
  const first = of(entries[0])
  return entries.every((e) => of(e) === first) ? first : ''
}

/** One answer for all entries of a line. What asks something is booked once its question is answered. */
export function sayAll(choices: Choices, inbox: AddonInbox, { entries }: Pick<Line, 'entries'>, what: NonNullable<EntryChoice['say']>): Choices {
  const { asking } = standingOf(inbox, choices)
  const keys = (asks: boolean) => entries.map((e) => e.key).filter((key) => asks === (what === 'book' && asking.has(key)))
  return say(say(choices, keys(false), what), keys(true), undefined)
}

/** Every item the page can name: those of the list and those the user found. */
export function itemsOf(inbox: AddonInbox, questions: Choices['questions']): AddonInbox['items'] {
  const found = Object.values(questions).flatMap((q) => (q.item ? [[q.value, q.item] as const] : []))
  return found.length ? { ...inbox.items, ...Object.fromEntries(found) } : inbox.items
}

/** Names of the items to choose from. Those that look the same say what tells them apart. */
export function choiceNames(items: AddonInbox['items'], choices: number[]): string[] {
  const names = choices.map((sku) => itemName(items, sku) ?? `item ${sku}`)
  return names.map((name, i) => {
    const it = items[choices[i]]
    return it && names.indexOf(name) !== names.lastIndexOf(name) ? `${name} (${[it.item_id, it.bonus_key].filter(Boolean).join(', ')})` : name
  })
}

/** The item a line is about, once it is known: that of the list, or the one the user chose. */
export const skuOf = (line: Pick<Line, 'sku_id' | 'question'>, choices: Choices) =>
  line.sku_id ?? (line.question ? (choices.questions[line.question]?.value ?? null) : null)

/** Goods the ledger does not know stand in a list of their own, and so do those whose entries are
 * still open: their numbers say nothing yet. */
export function stockLists(stock: AddonStockRow[]) {
  const settled = stock.filter((l) => !l.open)
  return { tooMany: settled.filter((l) => !adds(l)), unknown: settled.filter(adds), open: stock.filter((l) => l.open) }
}

export const sameText = (n: number) => `${plural(n, 'item')} ${n === 1 ? 'is' : 'are'} the same in the ledger and in the game`

// ------------------------------------------------------------------ what is sent

export const costKey = (u: Pick<AddonUnknown, 'house_id' | 'sku_id'>) => `${u.house_id}:${u.sku_id}`

/** The lines of "No purchase known": those the server found last, and those with a cost that the user
 * has typed though nothing is missing any more. It is sent all the same, so it must be seen. */
export function unknownLines(unknown: AddonUnknown[], { costs }: Choices): AddonUnknown[] {
  const found = new Set(unknown.map(costKey))
  const typed = Object.keys(costs).filter((key) => costs[key] && !found.has(key))
  return [...unknown, ...typed.map((key) => key.split(':').map(Number)).map(([house_id, sku_id]) => ({ house_id, sku_id, qty: 0 }))]
}

/** A "cost of one" that cannot be read. Nothing is sent as long as there is one. */
export const wrongCost = ({ costs, stock }: Choices): string | undefined =>
  [...Object.values(costs), ...Object.values(stock).map((a) => (a.do === 'add' ? a.cost : ''))].find(costError)

/** The one request for everything, of "Check" and of "Book". What is not in it stays open. */
export function requestOf(inbox: AddonInbox, choices: Choices, { ticked, taken }: Standing): AddonBookRequest {
  const answers: AddonBookRequest['answers'] = {}
  for (const e of inbox.entries) {
    const c = choices.entries[e.key]
    if (c?.say === 'leave') answers[e.key] = { do: 'leave' }
    if (!ticked.has(e.key)) continue
    const answer: AddonAnswer = (answers[e.key] = { do: 'book' })
    const hand = handAnswer(e, choices, taken)
    if (hand && hand !== 'ask' && hand !== e.hand?.answer) answer.hand = hand
    if (writes(hand)) {
      for (const id of e.questions ?? []) {
        const { what, value } = choices.questions[id]
        answer[FIELD[what]] = value
      }
    } else if (!e.hand?.answer) answer.row = c?.row
    if (c?.opp_id != null) answer.opp_id = c.opp_id
  }

  const costs: AddonBookRequest['costs'] = {}
  for (const [id, text] of Object.entries(choices.costs)) {
    const copper = parseGold(text)
    if (copper) costs[id] = copper
  }
  const stock: AddonBookRequest['stock'] = {}
  for (const [sku, answer] of Object.entries(choices.stock)) {
    const cost = answer.do === 'add' ? parseGold(answer.cost) : null
    stock[sku] = cost ? { do: answer.do, cost } : { do: answer.do }
  }
  return { rev: inbox.rev, answers, costs, stock, wallet: inbox.gold != null && choices.wallet }
}

/** There is something to book, or to say about the stock: the page has its bar with "Book". */
export const hasWork = (inbox: AddonInbox) => inbox.entries.length > 0 || inbox.stock.length > 0 || inbox.gold != null

/** What a request holds, in numbers. */
function holds(r: AddonBookRequest) {
  const answers = Object.values(r.answers)
  const entries = answers.filter((a) => a.do === 'book').length
  return { entries, left: answers.length - entries, stock: Object.keys(r.stock).length }
}

export const isEmpty = (r: AddonBookRequest) => !r.wallet && !Object.keys(r.answers).length && !Object.keys(r.stock).length

/** `12 entries, 2 stock corrections and the gold`; "" when it is nothing of all that. */
function partsText(entries: number, stock: number, gold: boolean): string {
  const parts = [entries && plural(entries, 'entry', 'entries'), stock && plural(stock, 'stock correction'), gold && 'the gold'].filter(Boolean)
  return parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}` : String(parts[0] ?? '')
}

/** The button names what one click sends. */
export function bookLabel(r: AddonBookRequest): string {
  const { entries, left, stock } = holds(r)
  const book = partsText(entries, stock, r.wallet)
  if (!left) return book ? `Book ${book}` : 'Book'
  return book ? `Book ${book}, leave out ${formatInt(left)}` : `Leave out ${plural(left, 'entry', 'entries')}`
}

/** Said after the booking. `now`: the list that is there then. A sale to a vendor is booked only as
 * far as the ledger holds the goods; while their purchase waits, nothing of it is, and it stays. */
export function doneText(r: AddonBookRequest, now: AddonInbox | undefined): string {
  const { entries, left, stock } = holds(r)
  const stay = now?.entries.filter((e) => r.answers[e.key]?.do === 'book').length ?? 0
  const booked = partsText(entries - stay, stock, r.wallet)
  return [
    booked && `Booked: ${booked}.`,
    left && `Left out: ${plural(left, 'entry', 'entries')}.`,
    stay && `Still in the list: ${plural(stay, 'entry', 'entries')}, because your ledger does not hold the goods yet.`,
  ].filter(Boolean).join(' ')
}

// ------------------------------------------------------------------ sentences

export const plural = (n: number, one: string, many = `${one}s`) => `${formatInt(n)} ${Math.abs(n) === 1 ? one : many}`

/** `24 Dec 22:14` in the browser's time zone, or the one given. */
export function shortTime(iso: string, timeZone?: string): string {
  const f = new Intl.DateTimeFormat('en-GB', { timeZone, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false })
  return f.format(new Date(iso)).replace(',', '')
}

/** The name of a sku of an answer, with its suffix. */
export function itemName(items: Record<string, AddonItem>, sku: number | null): string | null {
  const it = sku == null ? undefined : items[sku]
  return it ? [it.name, it.suffix_name].filter(Boolean).join(' ') : null
}

/** The largest "cost of one" the server takes, 400,000 gold: a typing error. */
const MAX_COST = 4_000_000_000

/** What is wrong with a typed "cost of one". Empty is right: it costs nothing. */
export function costError(text: string): string | null {
  const copper = parseGold(text)
  if (text.trim() === '' || (copper != null && copper <= MAX_COST)) return null
  return copper != null ? 'Too much: 400,000 gold at most' : goldError(text, 'Enter an amount, e.g. 20s or 1g 50s')
}

/** A text of the server as a sentence. */
export const sentence = (text: string) => `${text.charAt(0).toUpperCase()}${text.slice(1)}${/[.?!]$/.test(text) ? '' : '.'}`

const TRADE: Record<AddonTradeRef['side'], (goods: string) => string> = {
  buy: (g) => `the purchase of ${g}`,
  sell: (g) => `the sale of ${g}`,
  vendor_sell: (g) => `the sale of ${g} to a vendor`,
  craft_in: (g) => `the craft that used ${g}`,
  craft_out: (g) => `the craft that made ${g}`,
  deposit_lost: (g) => `the lost deposit of ${g}`,
  adjust: (g) => `the adjustment of ${g}`,
  move: (g) => `the move of ${g}`,
}

/** Something is in the way: a sentence, and the item whose page holds the trade it names. */
export interface Obstacle {
  text: string
  sku?: number
}

/** Why the ledger refuses, by the trade that would lack units. */
export function refusal({ error, trade }: AddonRefusal, items: AddonInbox['items'], timeZone?: string): Obstacle {
  if (!trade) return { text: `Your ledger refuses this: ${sentence(error)}` }
  const money = trade.side === 'buy' || trade.side === 'sell' ? ` for ${formatGold(trade.total)}` : ''
  const goods = `${formatInt(trade.qty)} ${itemName(items, trade.sku_id) ?? 'units'}${money}`
  return {
    text: `Your ledger refuses this: ${TRADE[trade.side](goods)} on ${shortTime(trade.ts, timeZone)} would not have its units any more. Often the same trade is in the ledger twice: change or delete that one.`,
    sku: trade.sku_id,
  }
}

/** The proxy answers in place of a server that does not, without a word of its own. */
export const isDown = (e: ApiError) => e.status >= 500 && !e.body

/** Why the server did not do it. `inbox` names what it is about, when there is one. */
export function problemOf(e: unknown, inbox?: AddonInbox): Obstacle {
  const { entries = [], items = {} } = inbox ?? {}
  if (!(e instanceof ApiError) || isDown(e)) return { text: 'The server does not answer. Try again in a moment.' }
  if (e.status === 404 || e.status === 409) return { text: 'The list has changed. Look at it again.' }
  const body = e.body as Partial<AddonRefusal & AddonAnswerRefusal> | undefined
  if (body?.trade !== undefined) return refusal(body as AddonRefusal, items)
  const entry = entries.find((x) => x.key === body?.key)
  const what = entry ? `${itemName(items, entry.sku_id) ?? entry.name}, ${shortTime(entry.ts)}` : itemName(items, Number(body?.key))
  return { text: what ? `${what}: ${e.message}.` : sentence(e.message) }
}

/** `212 notes from 20 to 24 December are missing.` */
export function missingText(gap: AddonInbox['missing'][number], timeZone?: string): string {
  const part = (iso: string, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-GB', { timeZone, hour12: false, ...o }).format(new Date(iso))
  const day = (iso: string) => part(iso, { day: 'numeric', month: 'long' })
  const clock = (iso: string) => part(iso, { hour: '2-digit', minute: '2-digit' })
  const month = (iso: string) => part(iso, { month: 'long', year: 'numeric' })
  const { from, to } = gap
  const when =
    day(from) === day(to)
      ? `${day(from)}, ${clock(from)} to ${clock(to)},`
      : `${month(from) === month(to) ? part(from, { day: 'numeric' }) : day(from)} to ${day(to)}`
  return `${plural(gap.records, 'note')} from ${when} ${gap.records === 1 ? 'is' : 'are'} missing.`
}

/** Version `a` comes before `b`: "1.9" before "1.10". */
export const isOlder = (a: string, b: string) => a.localeCompare(b, 'en', { numeric: true }) < 0

const REFUSED: Record<Exclude<AddonUpload['characters'][number]['result'], 'accepted'>, string> = {
  off: 'is switched off, so nothing of it is in the list. You can switch it on under “Characters”.',
  region: 'is left out: it does not play in Europe.',
  ruleset: 'is left out: it does not play on a Normal realm, the only kind this tool knows.',
  other_user: 'is left out: it belongs to another user of this tool.',
}

/** Why nothing of a character is in the list. */
function refused({ name, faction, result }: AddonUpload['characters'][number]): { text: string; warn: true } | false {
  if (result === 'accepted') return false
  // Its notes wait for a session that says who it is, and it is not under "Characters" yet.
  if (result === 'off' && !(name && faction))
    return { text: 'The game did not say who one of your characters is. Its notes are kept: log in with it once more, then upload the new file.', warn: true }
  return { text: `${name || 'One of your characters'} ${REFUSED[result]}`, warn: true }
}

/** What an upload brought, in sentences. `warn`: the user should know or do something. */
export function uploadTexts(u: AddonUpload): { text: string; warn?: true }[] {
  const skipped = Object.values(u.skipped).reduce((a, n) => a + n, 0)
  const told: ({ text: string; warn?: true } | false)[] = [
    // Of a file that was cut nobody knows whether something new was in it.
    (u.new > 0 || !u.damaged) && { text: u.new ? `${plural(u.new, 'new note')} from the game.` : 'Nothing new in this file.' },
    u.left_over > 0 && { text: `${plural(u.left_over, 'more note')} did not fit. Book these, then upload the file again.`, warn: true },
    u.damaged > 0 && { text: `${plural(u.damaged, 'part')} of the file could not be read. Choose it again: the game may still have been writing it.`, warn: true },
    ...u.characters.map(refused),
    u.changed > 0 && { text: `${plural(u.changed, 'note')} differ${u.changed === 1 ? 's' : ''} from what is here already. The first version stays.` },
    u.too_old > 0 && { text: `${plural(u.too_old, 'note')} from more than 80 days ago ${u.too_old === 1 ? 'is' : 'are'} left out.` },
    skipped > 0 && { text: `${plural(skipped, 'note')} could not be used.` },
  ]
  return told.filter((t) => t !== false)
}

/** Why something under "Not booked" is there. */
export const REASON: Record<AddonReason, string> = {
  item: 'The tool does not know this item yet. It is tried again at every visit.',
  deposit: 'Its deposit is not known.',
  unpaid: 'Not paid out yet.',
  no_quote: 'Its price was not seen. It waits for its letter.',
  no_answer: 'The game did not confirm it. It waits for its letter.',
  no_product: 'It made no item.',
  no_reagents: 'What it used is not known.',
  hidden: 'The game does not show one of its reagents.',
  other_product: 'It made another item than its recipe says.',
  no_price: 'It left the bags at a vendor, and nobody paid for it.',
  not_loaded: 'Its letter was taken before the game had loaded it.',
  left: 'You left it out.',
  deleted: 'You deleted its trade.',
}

/** Only these can be put back into the list. */
export const canPutBack = (reason: AddonReason) => reason === 'left' || reason === 'deleted'
