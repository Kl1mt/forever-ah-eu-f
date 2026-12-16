import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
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

function SettingsForm({ data }: { data: SettingsResponse }) {
  const qc = useQueryClient()
  const [form, setForm] = useState<UserSettings>(data.settings)
  const [budgetText, setBudgetText] = useState(formatGold(data.settings.budget))
  const budget = parseGold(budgetText)
  const save = useMutation({
    mutationFn: (body: Partial<UserSettings>) =>
      api<Pick<SettingsResponse, 'settings' | 'professions'> & { recalculated: boolean }>('/settings', { method: 'PUT', json: body }),
    onSuccess: (res) => {
      qc.setQueryData<SettingsResponse>(['settings'], (old) => (old ? { ...old, settings: res.settings, professions: res.professions } : old))
      void qc.invalidateQueries({ queryKey: ['crafting'] })
      void qc.invalidateQueries({ queryKey: ['recipe'] })
      setForm(res.settings)
      setBudgetText(formatGold(res.settings.budget))
      toast.success(res.recalculated ? 'Settings saved; recipes recalculated' : 'Settings saved')
    },
    onError: (e) => toast.error(`Not saved: ${e.message}`),
  })
  const errors = characterErrors(form.characters)
  const dirty =
    budget !== data.settings.budget ||
    (Object.keys(form) as (keyof UserSettings)[]).some((k) => k !== 'budget' && JSON.stringify(form[k]) !== JSON.stringify(data.settings[k]))
  const profName = new Map(data.options.professions.map((p) => [p.id, p.name]))

  return (
    <form
      className="flex max-w-2xl flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (budget == null || errors.length > 0) return
        save.mutate({ ...form, budget, characters: form.characters.map((c) => ({ ...c, name: c.name.trim() })) })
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
      <Card className="border-dashed">
        <CardHeader className="pb-4">
          <CardTitle className="text-muted-foreground">Later</CardTitle>
          <CardDescription>The Discord webhook (P11) is added here by its phase.</CardDescription>
        </CardHeader>
      </Card>
      <div className="flex gap-2">
        <Button type="submit" disabled={!dirty || budget == null || errors.length > 0 || save.isPending}>
          {save.isPending ? 'Saving…' : 'Save'}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={!dirty}
          onClick={() => {
            setForm(data.settings)
            setBudgetText(formatGold(data.settings.budget))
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
