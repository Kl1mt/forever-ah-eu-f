// Review P15 area i (i-3, third input): the edit form's time on the day the clocks go back.
process.env.TZ = 'Europe/Berlin'
import { expect, it } from 'vitest'
import { toLocalInput, tradeBody } from '@/lib/ledger'

it('i-3: a trade of the second 02:30 (CET) keeps its time when it is opened and saved', () => {
  const stored = '2026-10-25T01:30:00Z' // 02:30 CET, after the clocks went back
  const when = toLocalInput(stored)
  expect(when).toBe('2026-10-25T02:30')
  const r = tradeBody({ sku_id: 1, side: 'buy', house_id: 111, to_house: null, qty: '1', price_mode: 'total', price: '1', cut: '', when, strategy: '', note: '', opp_id: null, move_to: null })
  if (!('body' in r)) throw new Error(r.error)
  expect(r.body.ts).toBe('2026-10-25T01:30:00.000Z')
})
