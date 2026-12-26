import { Search } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { ItemLink } from '@/components/ItemLink'
import { Input } from '@/components/ui/input'
import type { SearchItem } from '@/lib/api'
import { useItemSearch } from '@/lib/queries'
import { cn } from '@/lib/utils'

/** Search items by name (or id) and open the item page. Enter opens the marked hit, at first the
 * first one; the arrow keys mark another. With `onPick` it is a picker: the hit is handed over
 * instead (the trade form, P10). */
export function ItemSearch({
  className,
  onPick,
  placeholder = 'Find an item…',
}: {
  className?: string
  onPick?: (item: SearchItem) => void
  placeholder?: string
}) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const list = useId()
  const box = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const results = useItemSearch(q)

  useEffect(() => {
    const id = window.setTimeout(() => setQ(text.trim()), 200)
    return () => window.clearTimeout(id)
  }, [text])

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const items = results.data?.items ?? []
  const shown = open && q.length >= 2
  const at = Math.min(active, Math.max(0, items.length - 1))
  const mark = (to: number) => {
    setActive(to)
    document.getElementById(`${list}-${to}`)?.scrollIntoView({ block: 'nearest' })
  }
  const go = (hit: SearchItem) => {
    setOpen(false)
    setText('')
    if (onPick) onPick(hit)
    else navigate(`/item/${hit.sku_id}`)
  }

  return (
    <div ref={box} className={cn('relative w-full sm:w-72', className)}>
      <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted" />
      <Input
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setOpen(true)
          setActive(0)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') setOpen(false)
          if (!shown || !['ArrowDown', 'ArrowUp', 'Enter'].includes(e.key)) return
          e.preventDefault()
          if (e.key === 'ArrowDown') mark(Math.min(at + 1, items.length - 1))
          else if (e.key === 'ArrowUp') mark(Math.max(at - 1, 0))
          // For a moment the hits are still those of the text before.
          else if (items[at] && q === text.trim()) go(items[at])
        }}
        placeholder={placeholder}
        aria-label={placeholder.replace('…', '')}
        role="combobox"
        aria-expanded={shown}
        aria-controls={list}
        aria-activedescendant={shown && items.length ? `${list}-${at}` : undefined}
        className="h-9 pl-8"
      />
      {shown && (
        <div id={list} className="absolute right-0 left-0 z-40 mt-1 max-h-80 overflow-auto rounded-md border bg-surface p-1 shadow-lg" role="listbox">
          {results.isPending ? (
            <div className="px-2 py-1.5 text-sm text-muted">Searching…</div>
          ) : items.length === 0 ? (
            <div className="px-2 py-1.5 text-sm text-muted">No item matches “{q}”.</div>
          ) : (
            items.map((it, i) => (
              <div
                key={it.item_id}
                id={`${list}-${i}`}
                role="option"
                aria-selected={i === at}
                className={cn('flex items-center justify-between gap-2 rounded px-2 py-1.5 text-sm', i === at && 'bg-surface-2')}
                onMouseMove={() => setActive(i)}
                onClick={() => (onPick ? go(it) : setOpen(false))}
              >
                <ItemLink skuId={it.sku_id} name={it.name} quality={it.quality} icon={it.icon} link={!onPick} />
                <span className="shrink-0 text-xs text-muted">
                  {it.n_skus > 1 ? `${it.n_skus} variants` : it.is_commodity ? 'commodity' : ''}
                </span>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  )
}
