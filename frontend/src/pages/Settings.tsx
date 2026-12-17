import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { X } from 'lucide-react'
import { toast } from 'sonner'
import { CharactersEditor, characterErrors } from '@/components/CharactersEditor'
import { GoldAmount } from '@/components/GoldAmount'
import { PageHeader } from '@/components/Layout'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, NativeSelect } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { api, HOUSE_NAMES, MIN_PASSWORD, type RiskProfile, type SettingsResponse, type UserSettings } from '@/lib/api'
import { formatGold, parseGold } from '@/lib/format'
import { useSettings } from '@/lib/queries'

const RISK_TEXT: Record<RiskProfile, string> = {
  conservative: 'Fewer, safer recommendations: high confidence and fast sellers only.',
  balanced: 'The default trade-off between profit and risk.',
  aggressive: 'More recommendations, including slower and less certain ones.',
}

function zones(current: string): string[] {
  const list = typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : []
  return list.includes(current) ? list : [current, ...list]
}

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/

function alertSettingErrors(f: UserSettings, digestProfit: number | null): string[] {
  const out: string[] = []
  if (f.quiet_hours && (!HHMM.test(f.quiet_hours.start) || !HHMM.test(f.quiet_hours.end))) out.push('Quiet hours need a start and an end time.')
  if (f.briefing_times.some((t) => !HHMM.test(t))) out.push('Each daily plan time needs hours and minutes.')
  if (digestProfit == null) out.push('Digest: enter the minimum profit in gold, e.g. 1 or 1g 50s.')
  if (!(f.digest_min_confidence >= 0 && f.digest_min_confidence <= 1)) out.push('Digest: confidence is a number from 0 to 1.')
  return out
}

/** P11: quiet hours, daily plan times, the digest and the Discord switch (spec 09 section 4). */
function AlertSettings({
  form,
  setForm,
  digestText,
  setDigestText,
  digestProfit,
  errors,
}: {
  form: UserSettings
  setForm: (f: UserSettings) => void
  digestText: string
  setDigestText: (t: string) => void
  digestProfit: number | null
  errors: string[]
}) {
  const quiet = form.quiet_hours
  return (
    <Card data-testid="alert-settings">
      <CardHeader>
        <CardTitle>Alerts</CardTitle>
        <CardDescription>
          Times are in your time zone ({form.time_zone}). Your rules are on the{' '}
          <Link to="/alerts" className="underline">
            Alerts page
          </Link>
          .
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.discord} onChange={(e) => setForm({ ...form, discord: e.target.checked })} />
          Send my alerts, daily plan and digest to the shared Discord channel
        </label>
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-2 text-sm font-medium">
            <input
              type="checkbox"
              checked={quiet != null}
              onChange={(e) => setForm({ ...form, quiet_hours: e.target.checked ? { start: '23:00', end: '08:00' } : null })}
            />
            Quiet hours
          </label>
          {quiet && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Input type="time" aria-label="Quiet from" className="w-32" value={quiet.start} onChange={(e) => setForm({ ...form, quiet_hours: { ...quiet, start: e.target.value } })} />
              to
              <Input type="time" aria-label="Quiet until" className="w-32" value={quiet.end} onChange={(e) => setForm({ ...form, quiet_hours: { ...quiet, end: e.target.value } })} />
            </div>
          )}
          <span className="text-xs text-muted-foreground">
            Your alerts wait during quiet hours; one whose condition still holds when they end fires then. System alerts are never held.
          </span>
        </div>
        <div className="flex flex-col gap-2">
          <Label>Daily plan message</Label>
          <div className="flex flex-wrap items-center gap-2">
            {form.briefing_times.map((t, i) => (
              <div key={i} className="flex items-center gap-1">
                <Input
                  type="time"
                  aria-label={`Daily plan time ${i + 1}`}
                  className="w-32"
                  value={t}
                  onChange={(e) => setForm({ ...form, briefing_times: form.briefing_times.map((x, j) => (j === i ? e.target.value : x)) })}
                />
                <Button type="button" size="icon" variant="ghost" aria-label={`Remove time ${i + 1}`} onClick={() => setForm({ ...form, briefing_times: form.briefing_times.filter((_, j) => j !== i) })}>
                  <X className="size-4" />
                </Button>
              </div>
            ))}
            {form.briefing_times.length < 4 && (
              <Button type="button" size="sm" variant="outline" onClick={() => setForm({ ...form, briefing_times: [...form.briefing_times, '08:00'] })}>
                Add time
              </Button>
            )}
          </div>
          <span className="text-xs text-muted-foreground">
            Top buys, crafts and sells with limit prices, and yesterday’s realized profit. {form.briefing_times.length === 0 ? 'No time: no daily plan message.' : ''}
          </span>
        </div>
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-2 text-sm font-medium">
            <input type="checkbox" checked={form.digest} onChange={(e) => setForm({ ...form, digest: e.target.checked })} />
            New-snapshot digest
          </label>
          <span className="text-xs text-muted-foreground">After each snapshot of your home house, one message with up to ten opportunities not listed before.</span>
          {form.digest && (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-2">
                <Label htmlFor="digest_min_profit">Conservative profit at least</Label>
                <Input id="digest_min_profit" inputMode="decimal" value={digestText} onChange={(e) => setDigestText(e.target.value)} aria-invalid={digestProfit == null} />
                {digestProfit != null && (
                  <span className="text-xs text-muted-foreground">
                    = <GoldAmount copper={digestProfit} />
                  </span>
                )}
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="digest_min_confidence">Confidence at least (0 to 1)</Label>
                <Input
                  id="digest_min_confidence"
                  type="number"
                  min={0}
                  max={1}
                  step={0.05}
                  value={form.digest_min_confidence}
                  onChange={(e) => setForm({ ...form, digest_min_confidence: e.target.value === '' ? NaN : Number(e.target.value) })}
                />
              </div>
            </div>
          )}
        </div>
        {errors.length > 0 && (
          <ul className="text-xs text-destructive">
            {errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

function SettingsForm({ data }: { data: SettingsResponse }) {
  const qc = useQueryClient()
  const [form, setForm] = useState<UserSettings>(data.settings)
  const [budgetText, setBudgetText] = useState(formatGold(data.settings.budget))
  const budget = parseGold(budgetText)
  const [digestText, setDigestText] = useState(formatGold(data.settings.digest_min_profit))
  const digestProfit = parseGold(digestText)
  const save = useMutation({
    mutationFn: (body: Partial<UserSettings>) =>
      api<Pick<SettingsResponse, 'settings' | 'professions'> & { recalculated: boolean }>('/settings', { method: 'PUT', json: body }),
    onSuccess: (res) => {
      qc.setQueryData<SettingsResponse>(['settings'], (old) => (old ? { ...old, settings: res.settings, professions: res.professions } : old))
      void qc.invalidateQueries({ queryKey: ['crafting'] })
      void qc.invalidateQueries({ queryKey: ['recipe'] })
      setForm(res.settings)
      setBudgetText(formatGold(res.settings.budget))
      setDigestText(formatGold(res.settings.digest_min_profit))
      toast.success(res.recalculated ? 'Settings saved; recipes recalculated' : 'Settings saved')
    },
    onError: (e) => toast.error(`Not saved: ${e.message}`),
  })
  const errors = characterErrors(form.characters)
  const alertErrors = alertSettingErrors(form, digestProfit)
  const invalid = budget == null || errors.length > 0 || alertErrors.length > 0
  const typed = new Set<keyof UserSettings>(['budget', 'digest_min_profit'])
  const dirty =
    budget !== data.settings.budget ||
    digestProfit !== data.settings.digest_min_profit ||
    (Object.keys(form) as (keyof UserSettings)[]).some((k) => !typed.has(k) && JSON.stringify(form[k]) !== JSON.stringify(data.settings[k]))
  const profName = new Map(data.options.professions.map((p) => [p.id, p.name]))

  return (
    <form
      className="flex max-w-2xl flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (invalid || digestProfit == null) return
        save.mutate({ ...form, budget, digest_min_profit: digestProfit, characters: form.characters.map((c) => ({ ...c, name: c.name.trim() })) })
      }}
    >
      <Card>
        <CardHeader>
          <CardTitle>Trading</CardTitle>
          <CardDescription>Used by the recommendations from P08 on.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <Label htmlFor="home_house">Home auction house</Label>
            <NativeSelect id="home_house" value={form.home_house} onChange={(e) => setForm({ ...form, home_house: Number(e.target.value) })}>
              {data.options.home_house.map((h) => (
                <option key={h} value={h}>
                  {HOUSE_NAMES[h] ?? h} ({h})
                </option>
              ))}
            </NativeSelect>
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="budget">Budget</Label>
            <Input id="budget" inputMode="decimal" value={budgetText} onChange={(e) => setBudgetText(e.target.value)} aria-invalid={budget == null} />
            <span className={budget == null ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
              {budget == null ? 'Enter gold, e.g. 1500 or 12g 34s 56c' : <>= <GoldAmount copper={budget} /></>}
            </span>
          </div>
          <div className="flex flex-col gap-2 sm:col-span-2">
            <Label htmlFor="risk_profile">Risk profile</Label>
            <NativeSelect id="risk_profile" value={form.risk_profile} onChange={(e) => setForm({ ...form, risk_profile: e.target.value as RiskProfile })}>
              {data.options.risk_profile.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </NativeSelect>
            <span className="text-xs text-muted-foreground">{RISK_TEXT[form.risk_profile]}</span>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Display</CardTitle>
          <CardDescription>Day boundaries for statistics always use realm time (Europe/Paris).</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex max-w-sm flex-col gap-2">
            <Label htmlFor="time_zone">Time zone</Label>
            <NativeSelect id="time_zone" value={form.time_zone} onChange={(e) => setForm({ ...form, time_zone: e.target.value })}>
              {zones(form.time_zone).map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </NativeSelect>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Characters and professions</CardTitle>
          <CardDescription>
            Crafting recommendations use every profession your characters have (the highest skill when two share one). Skill is optional and
            not used yet: Blizzard’s recipe data does not say which skill a recipe needs.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <CharactersEditor
            value={form.characters}
            onChange={(characters) => setForm({ ...form, characters })}
            houses={data.options.home_house}
            professions={data.options.professions}
          />
          {data.options.professions.length === 0 && (
            <p className="text-xs text-muted-foreground">No professions loaded yet: run `fah recipes load` on the server.</p>
          )}
          {errors.length > 0 && (
            <ul className="text-xs text-destructive">
              {errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted-foreground" data-testid="professions-union">
            Used for crafting:{' '}
            {data.professions.length
              ? data.professions.map((p) => `${profName.get(p.id) ?? p.id}${p.skill != null ? ` ${p.skill}` : ''}`).join(', ')
              : 'none (every profession counts until you add one)'}
            {dirty ? ' (before your unsaved changes)' : ''}
          </p>
          <p className="text-xs text-muted-foreground">
            Whether reagents are crafted rather than bought, and whether your cooldowns are up, is set on the{' '}
            <Link to="/crafting" className="underline">
              Crafting page
            </Link>
            .
          </p>
        </CardContent>
      </Card>
      <AlertSettings form={form} setForm={setForm} digestText={digestText} setDigestText={setDigestText} digestProfit={digestProfit} errors={alertErrors} />
      <div className="flex gap-2">
        <Button type="submit" disabled={!dirty || invalid || save.isPending}>
          {save.isPending ? 'Saving…' : 'Save'}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={!dirty}
          onClick={() => {
            setForm(data.settings)
            setBudgetText(formatGold(data.settings.budget))
            setDigestText(formatGold(data.settings.digest_min_profit))
          }}
        >
          Reset
        </Button>
      </div>
    </form>
  )
}

/** Change the own password (P09B). The API ends every other session of the user. */
function PasswordCard() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const change = useMutation({
    mutationFn: () => api('/password', { method: 'POST', json: { current, new: next } }),
    onSuccess: () => {
      setCurrent('')
      setNext('')
      setRepeat('')
      toast.success('Password changed; your other sessions are signed out')
    },
    onError: (e) => toast.error(`Not changed: ${e.message}`),
  })
  const problem =
    next && next.length < MIN_PASSWORD ? `At least ${MIN_PASSWORD} characters.` : repeat && repeat !== next ? 'The two entries differ.' : null
  return (
    <form
      className="mt-4 max-w-2xl"
      onSubmit={(e) => {
        e.preventDefault()
        if (!problem && current && next && next === repeat) change.mutate()
      }}
    >
      <Card>
        <CardHeader>
          <CardTitle>Password</CardTitle>
          <CardDescription>Changing it signs you out everywhere else.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <div className="flex flex-col gap-2">
            <Label htmlFor="pw-current">Current password</Label>
            <Input id="pw-current" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="pw-new">New password</Label>
            <Input id="pw-new" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="pw-repeat">Repeat</Label>
            <Input id="pw-repeat" type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} />
          </div>
          {problem && <p className="text-xs text-destructive sm:col-span-3">{problem}</p>}
          <div className="sm:col-span-3">
            <Button type="submit" variant="outline" disabled={!current || !next || next !== repeat || !!problem || change.isPending}>
              {change.isPending ? 'Changing…' : 'Change password'}
            </Button>
          </div>
        </CardContent>
      </Card>
    </form>
  )
}

export function SettingsPage() {
  const settings = useSettings()
  return (
    <div>
      <PageHeader title="Settings" />
      {settings.data ? <SettingsForm data={settings.data} /> : <Skeleton className="h-96 max-w-2xl" />}
      <PasswordCard />
    </div>
  )
}
