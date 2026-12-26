import { Link } from 'react-router'
import { shortTime } from '@/lib/addonImport'
import { cn } from '@/lib/utils'

/** How far the trades from the game go: stock, budget and sell advice are as old as the last upload. */
export function GameTrades({ ts, className }: { ts: string | null | undefined; className?: string }) {
  if (!ts) return null
  return (
    <p className={cn('text-table text-muted', className)} data-testid="game-trades">
      Trades from the game up to {shortTime(ts)}
      <Link to="/inventory/import" className="ml-2.5 font-medium text-accent-ink hover:underline max-md:py-2.5">
        Import
      </Link>
    </p>
  )
}
