import { Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { ItemLink } from '@/components/ItemLink'
import { Input } from '@/components/ui/input'
import type { SearchItem } from '@/lib/api'
import { useItemSearch } from '@/lib/queries'
import { cn } from '@/lib/utils'

/** Search items by name (or id) and open the item page. Enter opens the first hit. With
 * `onPick` it is a picker: the hit is handed over instead (the trade form, P10). */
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
  const go = (sku: number) => {
    setOpen(false)
    setText('')
    const hit = items.find((it) => it.sku_id === sku)
    if (onPick) {
      if (hit) onPick(hit)
    } else navigate(`/item/${sku}`)
  }

  return (
    <div ref={box} className={cn('relative w-full sm:w-72', className)}>
      <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
      <Input
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && items[0]) go(items[0].sku_id)
          if (e.key === 'Escape') setOpen(false)
        }}
        placeholder={placeholder}
        aria-label={placeholder.replace('…', '')}
        className="h-9 pl-8"
      />
      {open && q.length >= 2 && (
        <div className="absolute right-0 left-0 z-40 mt-1 max-h-80 overflow-auto rounded-md border bg-card p-1 shadow-lg" role="listbox">
          {results.isPending ? (
            <div className="px-2 py-1.5 text-sm text-muted-foreground">Searching…</div>
          ) : items.length === 0 ? (
            <div className="px-2 py-1.5 text-sm text-muted-foreground">No item matches “{q}”.</div>
          ) : (
            items.map((it) => (
              <div
                key={it.item_id}
                role="option"
                aria-selected={false}
                className="flex items-center justify-between gap-2 rounded px-2 py-1.5 text-sm hover:bg-accent"
                onClick={() => (onPick ? go(it.sku_id) : setOpen(false))}
              >
                <ItemLink skuId={it.sku_id} name={it.name} quality={it.quality} icon={it.icon} link={!onPick} />
                <span className="shrink-0 text-xs text-muted-foreground">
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
