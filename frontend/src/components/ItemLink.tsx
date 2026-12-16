import { Link } from 'react-router'
import { QUALITY_NAMES } from '@/lib/api'
import { cn } from '@/lib/utils'

/** Blizzard quality ids (item.quality) and their in-game colours. */
export const QUALITY_CLASS: Record<string, string> = {
  POOR: 'text-q-poor',
  COMMON: 'text-q-common',
  UNCOMMON: 'text-q-uncommon',
  RARE: 'text-q-rare',
  EPIC: 'text-q-epic',
  LEGENDARY: 'text-q-legendary',
  ARTIFACT: 'text-q-artifact',
  HEIRLOOM: 'text-q-heirloom',
}

// Shipped with the frontend, so it works before the metadata job has written any icon.
export const PLACEHOLDER_ICON = '/icon-placeholder.svg'

/** URL of an item icon: the worker stores `data/icons/{icon}.jpg` (P03), served at /icons. */
export function iconUrl(icon: string | null | undefined, status?: string | null): string {
  return icon && status !== 'missing' ? `/icons/${encodeURIComponent(icon)}.jpg` : PLACEHOLDER_ICON
}

/** An item with icon and quality colour, linking to its page (P06). `icon` is the file
 * name stem in data/icons (served at /icons/{icon}.jpg); null, or a file that fails to load, shows
 * the placeholder. */
export function ItemLink({
  skuId,
  name,
  quality,
  icon,
  suffix,
  className,
}: {
  skuId: number
  name: string
  /** Blizzard quality: a name (`EPIC`) or the numeric id stored in item.quality. */
  quality?: string | number | null
  icon?: string | null
  suffix?: string | null
  className?: string
}) {
  const q = typeof quality === 'number' ? (QUALITY_NAMES[quality] ?? 'Common') : (quality ?? 'COMMON')
  const src = iconUrl(icon)
  return (
    <Link
      to={`/item/${skuId}`}
      className={cn('inline-flex max-w-full items-center gap-2 hover:underline', className)}
    >
      <img
        src={src}
        alt=""
        width={20}
        height={20}
        loading="lazy"
        className="size-5 shrink-0 rounded-sm border border-black/60 bg-muted"
        onError={(e) => {
          if (!e.currentTarget.src.endsWith(PLACEHOLDER_ICON)) e.currentTarget.src = PLACEHOLDER_ICON
        }}
      />
      <span className={cn('truncate', QUALITY_CLASS[q.toUpperCase()] ?? 'text-q-common')}>
        {name}
        {suffix ? ` ${suffix}` : ''}
      </span>
    </Link>
  )
}
