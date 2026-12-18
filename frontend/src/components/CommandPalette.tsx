import { CornerDownLeft, Search } from 'lucide-react'
import { Dialog as D } from 'radix-ui'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { ItemLink } from '@/components/ItemLink'
import { ARTICLES } from '@/help'
import { useItemSearch, useSession } from '@/lib/queries'
import { cn } from '@/lib/utils'

export interface PaletteLink {
  to: string
  label: string
  icon?: React.ComponentType<{ className?: string }>
  admin?: boolean
}

interface Hit {
  key: string
  to: string
  node: React.ReactNode
  note: string
}

/** The global search (Ctrl+K or Cmd+K): pages, help articles and items. Arrow keys move,
 * Enter opens, Escape closes. */
export function CommandPalette({ open, onOpenChange, pages }: { open: boolean; onOpenChange: (o: boolean) => void; pages: PaletteLink[] }) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const navigate = useNavigate()
  const isAdmin = useSession().data?.user.is_admin ?? false
  const items = useItemSearch(q)

  useEffect(() => {
    const id = window.setTimeout(() => setQ(text.trim()), 200)
    return () => window.clearTimeout(id)
  }, [text])

  const found = items.data?.items
  const hits: Hit[] = (() => {
    const needle = text.trim().toLowerCase()
    const out: Hit[] = []
    for (const p of pages) {
      if ((p.admin && !isAdmin) || (needle && !p.label.toLowerCase().includes(needle))) continue
      const Icon = p.icon
      out.push({
        key: `page ${p.to}`,
        to: p.to,
        note: 'page',
        node: (
          <span className="flex items-center gap-2.5">
            {Icon && <Icon className="size-4 text-muted" />}
            {p.label}
          </span>
        ),
      })
    }
    if (needle.length >= 2) {
      for (const it of q.length >= 2 ? (found ?? []) : [])
        out.push({
          key: `item ${it.item_id}`,
          to: `/item/${it.sku_id}`,
          note: it.n_skus > 1 ? `${it.n_skus} variants` : it.is_commodity ? 'commodity' : 'item',
          node: <ItemLink skuId={it.sku_id} name={it.name} quality={it.quality} icon={it.icon} link={false} />,
        })
      for (const a of ARTICLES)
        if (`${a.title} ${a.summary}`.toLowerCase().includes(needle))
          out.push({ key: `help ${a.slug}`, to: `/help/${a.slug}`, note: 'help', node: <span>{a.title}</span> })
    }
    return out
  })()

  const at = Math.min(active, Math.max(0, hits.length - 1))
  const go = (h: Hit | undefined) => {
    if (!h) return
    onOpenChange(false)
    navigate(h.to)
  }
  const searching = text.trim().length >= 2 && (q !== text.trim() || items.isPending)

  return (
    <D.Root
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o)
        if (!o) {
          setText('')
          setQ('')
          setActive(0)
        }
      }}
    >
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-50 bg-scrim" />
        <D.Content
          aria-describedby={undefined}
          className="fixed top-[12vh] left-1/2 z-50 w-[min(36rem,calc(100vw-24px))] -translate-x-1/2 overflow-hidden rounded-xl bg-surface shadow-overlay outline-none"
          data-testid="palette"
        >
          <D.Title className="sr-only">Search items and pages</D.Title>
          <div className="flex items-center gap-3 border-b px-4">
            <Search className="size-4 shrink-0 text-muted" />
            <input
              autoFocus
              value={text}
              onChange={(e) => {
                setText(e.target.value)
                setActive(0)
              }}
              onKeyDown={(e) => {
                if (e.key === 'ArrowDown') setActive(Math.min(at + 1, hits.length - 1))
                else if (e.key === 'ArrowUp') setActive(Math.max(at - 1, 0))
                else if (e.key === 'Enter') go(hits[at])
                else return
                e.preventDefault()
              }}
              placeholder="Search items and pages…"
              aria-label="Search items and pages"
              role="combobox"
              aria-expanded="true"
              aria-controls="palette-list"
              aria-activedescendant={hits[at] ? `palette-${at}` : undefined}
              className="h-13 w-full bg-transparent text-sm outline-none placeholder:text-faint"
            />
            <kbd className="shrink-0 rounded-[6px] bg-surface-3 px-1.5 py-0.5 text-[11px] font-medium text-muted">Esc</kbd>
          </div>
          <div id="palette-list" role="listbox" aria-label="Results" className="max-h-[min(24rem,60vh)] overflow-auto p-1.5">
            {hits.map((h, i) => (
              <div
                key={h.key}
                id={`palette-${i}`}
                role="option"
                aria-selected={i === at}
                onMouseMove={() => setActive(i)}
                onClick={() => go(h)}
                className={cn('flex cursor-pointer items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-table', i === at && 'bg-surface-2')}
              >
                <span className="min-w-0 truncate">{h.node}</span>
                <span className="flex shrink-0 items-center gap-2 text-xs text-faint">
                  {h.note}
                  {i === at && <CornerDownLeft className="size-3.5" />}
                </span>
              </div>
            ))}
            {searching ? (
              <div className="px-2.5 py-2 text-table text-muted">Searching…</div>
            ) : (
              hits.length === 0 && <div className="px-2.5 py-2 text-table text-muted">Nothing matches “{text.trim()}”.</div>
            )}
          </div>
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
