import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type SettingsResponse, type UserSettings } from '@/lib/api'
import { useSettings } from '@/lib/queries'

/** The Crafting page's sourcing switches (settings `allow_subcraft`, `cooldowns_ready`).
 * Saving recalculates every recipe on the server, so the table refreshes afterwards. */
export function SourcingSwitches() {
  const qc = useQueryClient()
  const settings = useSettings()
  const save = useMutation({
    mutationFn: (body: Partial<UserSettings>) =>
      api<Pick<SettingsResponse, 'settings' | 'professions'> & { recalculated: boolean }>('/settings', { method: 'PUT', json: body }),
    onSuccess: (res) => {
      qc.setQueryData<SettingsResponse>(['settings'], (old) => (old ? { ...old, settings: res.settings, professions: res.professions } : old))
      void qc.invalidateQueries({ queryKey: ['crafting'] })
      void qc.invalidateQueries({ queryKey: ['recipe'] })
      void qc.invalidateQueries({ queryKey: ['opportunities'] })
      void qc.invalidateQueries({ queryKey: ['plan'] })
    },
    onError: (e) => toast.error(`Not saved: ${e.message}`),
  })
  const s = settings.data?.settings
  if (!s) return null
  const busy = save.isPending
  const noProfs = (settings.data?.professions.length ?? 0) === 0
  return (
    <div className="mb-3 flex flex-wrap items-start gap-x-6 gap-y-2 rounded-md border px-3 py-2 text-sm" data-testid="sourcing">
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" checked={s.allow_subcraft} disabled={busy} onChange={(e) => save.mutate({ allow_subcraft: e.target.checked })} />
        <span>
          Craft reagents myself when that is cheaper
          <span className="block text-xs text-muted-foreground">
            {noProfs ? 'No professions set: add your characters in Settings.' : 'With recipes of your professions, up to three levels deep.'}
          </span>
        </span>
      </label>
      <label className={s.allow_subcraft ? 'flex items-start gap-2' : 'flex items-start gap-2 opacity-50'}>
        <input
          type="checkbox"
          className="mt-1"
          checked={s.cooldowns_ready}
          disabled={busy || !s.allow_subcraft}
          onChange={(e) => save.mutate({ cooldowns_ready: e.target.checked })}
        />
        <span>
          My cooldowns are up
          <span className="block text-xs text-muted-foreground">
            Also craft reagents with a cooldown (Mooncloth, transmutes), at most what the cooldown allows in two days.
          </span>
        </span>
      </label>
      {busy && <span className="text-xs text-muted-foreground">Recalculating…</span>}
    </div>
  )
}
