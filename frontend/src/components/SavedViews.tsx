import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Bookmark, Check, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { api, type SavedView, type UserSettings, type ViewPage } from '@/lib/api'
import { useSettings } from '@/lib/queries'
import { activeView, viewQuery, withView } from '@/lib/views'

const MAX_VIEWS = 12

/** The views menu of Market and Flips: apply, save and delete the user's saved views
 * (the page's filters, sort and hidden columns, kept in the user's settings). */
export function SavedViews({
  page,
  params,
  hidden,
  onApply,
}: {
  page: ViewPage
  params: URLSearchParams
  hidden: string[]
  onApply: (view: SavedView) => void
}) {
  const settings = useSettings()
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const all = settings.data?.settings.views
  const views = all?.[page] ?? []
  const active = activeView(views, params, hidden)
  const save = useMutation({
    mutationFn: (next: SavedView[]) => api('/settings', { method: 'PUT', json: { views: { market: all?.market ?? [], flips: all?.flips ?? [], [page]: next } } satisfies Partial<UserSettings> }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
  })
  const trimmed = name.trim()
  const replaces = views.some((v) => v.name.toLowerCase() === trimmed.toLowerCase())
  const full = views.length >= MAX_VIEWS && !replaces

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" data-testid="views-button">
          <Bookmark /> {active ? active.name : 'Views'}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-72 p-2" data-testid="views-menu">
        {views.length === 0 ? (
          <p className="px-2 py-1.5 text-table text-muted">No saved view yet. Set the filters and columns you want, then save them under a name.</p>
        ) : (
          <ul className="mb-1">
            {views.map((v) => (
              <li key={v.name} className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => onApply(v)}
                  className="flex min-w-0 flex-1 items-center gap-2 rounded-[8px] px-2 py-1.5 text-left text-table hover:bg-accent-soft"
                >
                  <Check className={active?.name === v.name ? 'size-3.5 shrink-0 text-accent-ink' : 'size-3.5 shrink-0 opacity-0'} aria-hidden />
                  <span className="truncate">{v.name}</span>
                </button>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`Delete view ${v.name}`}
                  disabled={save.isPending}
                  onClick={() => save.mutate(views.filter((x) => x.name !== v.name))}
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex items-center gap-1.5 border-t border-line pt-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (!trimmed || full) return
            save.mutate(withView(views, { name: trimmed, query: viewQuery(params), hidden }), { onSuccess: () => setName('') })
          }}
        >
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={40} placeholder="Name this view" aria-label="View name" className="h-8" />
          <Button type="submit" size="sm" disabled={!trimmed || full || save.isPending}>
            {replaces ? 'Replace' : 'Save'}
          </Button>
        </form>
        {full && <p className="px-2 pt-1.5 text-xs text-muted">{MAX_VIEWS} views is the most a page keeps. Delete one first.</p>}
        {save.isError && <p className="px-2 pt-1.5 text-xs text-neg">{save.error.message}</p>}
      </PopoverContent>
    </Popover>
  )
}
