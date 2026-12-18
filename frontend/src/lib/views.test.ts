import { describe, expect, it } from 'vitest'
import { activeView, viewQuery, withView } from '@/lib/views'

describe('saved views', () => {
  it('keeps filters and sort, not the page, in a stable order', () => {
    expect(viewQuery(new URLSearchParams('sort=z&page=3&class=7&q='))).toBe('class=7&sort=z')
  })

  it('finds the view on screen by filters and hidden columns', () => {
    const views = [
      { name: 'Cheap', query: 'max_z=-1.5&tier=AB', hidden: ['qty'] },
      { name: 'All', query: '', hidden: [] },
    ]
    expect(activeView(views, new URLSearchParams('tier=AB&max_z=-1.5&page=2'), ['qty'])?.name).toBe('Cheap')
    expect(activeView(views, new URLSearchParams('tier=AB&max_z=-1.5'), [])).toBeUndefined()
    expect(activeView(views, new URLSearchParams(''), [])?.name).toBe('All')
  })

  it('replaces a view of the same name', () => {
    const a = { name: 'Cheap', query: 'a=1', hidden: [] }
    expect(withView([a], { name: ' cheap ', query: 'a=2', hidden: ['x'] })).toEqual([{ name: 'cheap', query: 'a=2', hidden: ['x'] }])
    expect(withView([a], { name: 'Other', query: '', hidden: [] })).toHaveLength(2)
  })
})
