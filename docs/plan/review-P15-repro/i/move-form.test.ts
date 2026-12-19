// Review P15 area i (i-4): the body the trade form builds for Type "Move". The API
// (`core.complete_money`) answers 400 "give a unit price or a total" to a body without
// money; see backend `tests/test_rev_i.py::test_i4_the_form_body_of_a_move_is_refused`.
import { expect, it } from 'vitest'
import { needsMoney, tradeBody } from '@/lib/ledger'

it('i-4: a move is sent with a price the API accepts (0, a move is at cost)', () => {
  expect(needsMoney('move')).toBe(false) // the form shows no price field for a move
  const r = tradeBody({
    sku_id: 1,
    side: 'move',
    house_id: 111,
    to_house: 114,
    qty: '5',
    price_mode: 'unit',
    price: '',
    cut: '',
    when: '',
    strategy: '',
    note: '',
    opp_id: null,
    move_to: null,
  })
  if (!('body' in r)) throw new Error(r.error)
  expect(r.body.unit_price ?? r.body.total).toBe(0)
})
