import { Checkbox } from '@/components/ui/input'
import { NO_DISCORD_CHANNEL } from '@/lib/alerts'
import { useAlerts } from '@/lib/queries'

/** The switch "my alerts also go to my Discord channel" (Settings, the setup wizard). When the
 * admin has set up no channel for the account it is one sentence instead: a switch would do
 * nothing. */
export function DiscordSwitch({ checked, onChange, label }: { checked: boolean; onChange: (on: boolean) => void; label: string }) {
  const hasChannel = useAlerts().data?.discord
  if (hasChannel === false)
    return (
      <p className="text-sm text-muted" data-testid="no-discord-channel">
        {NO_DISCORD_CHANNEL}
      </p>
    )
  return (
    <label className="flex items-center gap-2 text-sm">
      <Checkbox checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}
