import type { SavedView } from '@/lib/api'

/** URL keys a saved view does not keep: the page of the list. */
const NOT_KEPT = ['page']

/** The part of a page's URL query a view keeps, in a stable order, so two looks at the
 * same filters compare equal. */
export function viewQuery(params: URLSearchParams): string {
  const kept = [...params.entries()].filter(([k, v]) => !NOT_KEPT.includes(k) && v !== '')
  kept.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
  return new URLSearchParams(kept).toString()
}

const same = (a: string[], b: string[]) => a.length === b.length && [...a].sort().join('\n') === [...b].sort().join('\n')

/** The saved view that is on screen now, if any. */
export function activeView(views: SavedView[], params: URLSearchParams, hidden: string[]): SavedView | undefined {
  const q = viewQuery(params)
  return views.find((v) => viewQuery(new URLSearchParams(v.query)) === q && same(v.hidden, hidden))
}

/** The list with `view` added; a view of the same name (case ignored) is replaced. */
export function withView(views: SavedView[], view: SavedView): SavedView[] {
  const name = view.name.trim()
  const rest = views.filter((v) => v.name.toLowerCase() !== name.toLowerCase())
  return [...rest, { ...view, name }]
}
