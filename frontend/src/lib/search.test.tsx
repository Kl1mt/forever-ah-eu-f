// The item search as a list one can use without a mouse: the trade form, an alert rule and the
// question "Which item is …?" of the import pick an item with it.
import { act, cleanup, fireEvent, screen } from '@testing-library/react'
import { Route, Routes, useParams } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ItemSearch } from '@/components/ItemSearch'
import { mockApi, show } from '@/lib/testing'

const HITS = ['Silk Bag', 'Silk Cloth', 'Silk Gloves'].map((name, i) => ({ item_id: 10 + i, sku_id: i + 1, n_skus: 1, name, quality: 1, icon: null, is_commodity: true }))

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  Element.prototype.scrollIntoView = vi.fn()
  mockApi((url) => ({ items: url.includes('q=silk') ? HITS : [] }))
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const field = () => screen.getByRole<HTMLInputElement>('combobox', { name: 'Find an item' })
const key = (name: string) => fireEvent.keyDown(field(), { key: name })
const typed = (value: string) => fireEvent.change(field(), { target: { value } })
const marked = () => screen.getAllByRole('option').map((el) => el.getAttribute('aria-selected') === 'true')

async function search(value: string) {
  typed(value)
  await act(async () => vi.advanceTimersByTime(250))
}

describe('the item search', () => {
  it('marks a hit with the arrow keys and hands the marked one over', async () => {
    const pick = vi.fn()
    show(<ItemSearch onPick={pick} />)
    await search('silk')
    expect(await screen.findAllByRole('option')).toHaveLength(3)
    expect(marked()).toEqual([true, false, false])
    key('ArrowUp')
    expect(marked()).toEqual([true, false, false])
    for (let i = 0; i < 4; i++) key('ArrowDown')
    expect(marked()).toEqual([false, false, true])
    expect(document.getElementById(field().getAttribute('aria-activedescendant')!)?.textContent).toContain('Silk Gloves')
    key('ArrowUp')
    // Enter picks and does not send the form around the field.
    expect(key('Enter')).toBe(false)
    expect(pick).toHaveBeenCalledExactlyOnceWith(HITS[1])
    expect(screen.queryByRole('listbox')).toBeNull()
    expect(field().value).toBe('')
  })

  it('does not pick a hit of the text before', async () => {
    const pick = vi.fn()
    show(<ItemSearch onPick={pick} />)
    await search('silk')
    await screen.findAllByRole('option')
    typed('silk cloth')
    key('Enter')
    expect(pick).not.toHaveBeenCalled()
  })

  it('opens the page of the marked item when nobody takes it', async () => {
    const Item = () => <p>item {useParams().sku}</p>
    show(
      <Routes>
        <Route path="/" element={<ItemSearch />} />
        <Route path="/item/:sku" element={<Item />} />
      </Routes>,
    )
    await search('silk')
    await screen.findAllByRole('option')
    key('ArrowDown')
    key('Enter')
    expect(screen.getByText('item 2')).toBeTruthy()
  })
})
