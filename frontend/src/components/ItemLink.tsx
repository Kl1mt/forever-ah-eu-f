import { HoverCard } from 'radix-ui'
import { useState } from 'react'
import { Link } from 'react-router'
import { QUALITY_NAMES } from '@/lib/api'
import { overlayClass } from '@/components/ui/popover'
import { useTooltip } from '@/lib/queries'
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

/** The quality colour class of a Blizzard quality (a name or the numeric id). */
export function qualityTone(quality?: string | number | null): string {
  const q = typeof quality === 'number' ? (QUALITY_NAMES[quality] ?? 'Common') : (quality ?? 'COMMON')
  return QUALITY_CLASS[q.toUpperCase()] ?? 'text-q-common'
}

/** An item's icon with the quality colour as its frame: 20 px, or the 38 px tile. */
export function ItemIcon({ icon, quality, size = 'sm', className }: { icon?: string | null; quality?: string | number | null; size?: 'sm' | 'lg'; className?: string }) {
  const px = size === 'lg' ? 38 : 20
  return (
    <img
      src={iconUrl(icon)}
      alt=""
      width={px}
      height={px}
      loading="lazy"
      // the quality colour frames the icon (currentColor of the quality class)
      className={cn(qualityTone(quality), 'shrink-0 bg-surface-3 ring-[1.5px] ring-current/55', size === 'lg' ? 'size-[38px] rounded-md' : 'size-5 rounded-[5px]', className)}
      onError={(e) => {
        if (!e.currentTarget.src.endsWith(PLACEHOLDER_ICON)) e.currentTarget.src = PLACEHOLDER_ICON
      }}
    />
  )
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
  link: asLink = true,
  size = 'sm',
  showIcon = true,
}: {
  skuId: number
  name: string
  /** Blizzard quality: a name (`EPIC`) or the numeric id stored in item.quality. */
  quality?: string | number | null
  icon?: string | null
  suffix?: string | null
  className?: string
  /** False: the same look without the link (a picker's option). */
  link?: boolean
  /** `sm`: a 20 px icon in a table row. `lg`: the 38 px tile of an action row (spec 09 section 2a). */
  size?: 'sm' | 'lg'
  /** False: the name alone (an action row draws the icon in its own column). */
  showIcon?: boolean
}) {
  const tone = qualityTone(quality)
  const inner = (
    <>
      {showIcon && <ItemIcon icon={icon} quality={quality} size={size} />}
      <span className={cn('truncate font-medium', tone)}>
        {name}
        {suffix ? ` ${suffix}` : ''}
      </span>
    </>
  )
  const cls = cn('inline-flex max-w-full items-center', size === 'lg' ? 'gap-3' : 'gap-2', asLink && 'hover:underline', className)
  const link = asLink ? (
    <Link to={`/item/${skuId}`} className={cls}>
      {inner}
    </Link>
  ) : (
    <span className={cls}>{inner}</span>
  )
  return <ItemTooltipHover skuId={skuId}>{link}</ItemTooltipHover>
}

/** Shows the sku's stored tooltip when `children` (one element) is hovered. */
export function ItemTooltipHover({ skuId, children }: { skuId: number; children: React.ReactElement }) {
  const [open, setOpen] = useState(false)
  return (
    <HoverCard.Root openDelay={250} closeDelay={80} open={open} onOpenChange={setOpen}>
      <HoverCard.Trigger asChild>{children}</HoverCard.Trigger>
      {open && <ItemTooltip skuId={skuId} />}
    </HoverCard.Root>
  )
}

/** The stored Wowhead tooltip (sanitised by the API, spec 01 section 5), fetched on the
 * first hover; nothing at all when the item has none. */
function ItemTooltip({ skuId }: { skuId: number }) {
  const tip = useTooltip(skuId, true)
  const html = tip.data?.html
  if (!html) return null
  return (
    <HoverCard.Portal>
      <HoverCard.Content
        side="right"
        align="start"
        sideOffset={8}
        collisionPadding={8}
        className={cn(overlayClass, 'max-w-80 px-3 py-2.5')}
        data-testid="item-tooltip"
      >
        {/* HTML sanitised by the API to an allow list (fah.metadata.tooltip) */}
        <div className="wh-tooltip" dangerouslySetInnerHTML={{ __html: html }} />
        {tip.data?.suffix && (
          <p className="mt-1 text-[11px] text-muted">
            Random suffix {tip.data.suffix}: its stats are not shown.
          </p>
        )}
      </HoverCard.Content>
    </HoverCard.Portal>
  )
}
