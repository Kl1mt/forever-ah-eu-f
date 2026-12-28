import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { X } from 'lucide-react'
import { toast } from 'sonner'
import { CharactersEditor, characterErrors } from '@/components/CharactersEditor'
import { DiscordSwitch } from '@/components/DiscordSwitch'
import { GoldAmount } from '@/components/GoldAmount'
import { PageHeader } from '@/components/Layout'
import { PasswordForm } from '@/components/PasswordForm'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { InfoPopover } from '@/components/ui/popover'
import { Checkbox, Input, Label } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { api, BLACKWATER, HOUSE_NAMES, type RiskProfile, type SettingsResponse, type UserSettings } from '@/lib/api'
import { formatGold, goldError, parseGold } from '@/lib/format'
import { settingsSaved, useSettings } from '@/lib/queries'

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

function alertSettingErrors(f: UserSettings, digestProfit: number | null, digestText: string): string[] {
  const out: string[] = []
  if (f.quiet_hours && (!HHMM.test(f.quiet_hours.start) || !HHMM.test(f.quiet_hours.end))) out.push('Quiet hours need a start and an end time.')
  if (f.briefing_times.some((t) => !HHMM.test(t))) out.push('Each daily plan time needs hours and minutes.')
  if (digestProfit == null) out.push(`Digest: ${goldError(digestText, 'enter the minimum profit in gold, e.g. 1 or 1g 50s')}.`)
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
        <CardTitle
          infoTo="/help/alerts"
          info={
            <p>
              Where and when your alerts, the daily plan and the digest reach you. Your rules are on the{' '}
              <Link to="/alerts" className="underline">
                Alerts page
              </Link>
              .
            </p>
          }
        >
          Alerts
        </CardTitle>
        <p className="text-label text-muted">Times are in your time zone ({form.time_zone}).</p>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <DiscordSwitch checked={form.discord} onChange={(discord) => setForm({ ...form, discord })} label="Send my alerts, daily plan and digest to my Discord channel" />
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-2 text-sm font-medium">
              <Checkbox checked={quiet != null}
                onChange={(e) => setForm({ ...form, quiet_hours: e.target.checked ? { start: '23:00', end: '08:00' } : null })}
              />
              Quiet hours
            </label>
            <InfoPopover label="About quiet hours" to="/help/alerts">
              Your alerts and the digest wait during quiet hours; an alert whose condition still holds when they end fires then. System alerts are never held.
            </InfoPopover>
          </div>
          {quiet && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Input type="time" aria-label="Quiet from" className="w-32" value={quiet.start} onChange={(e) => setForm({ ...form, quiet_hours: { ...quiet, start: e.target.value } })} />
              to
              <Input type="time" aria-label="Quiet until" className="w-32" value={quiet.end} onChange={(e) => setForm({ ...form, quiet_hours: { ...quiet, end: e.target.value } })} />
            </div>
          )}
        </div>
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <Label>Daily plan message</Label>
            <InfoPopover label="About the daily plan message" to="/help/alerts">
              Top buys, crafts and sells with limit prices, and yesterday’s realized profit.
            </InfoPopover>
          </div>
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
          {form.briefing_times.length === 0 && <span className="text-xs text-muted">No time: no daily plan message.</span>}
        </div>
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-2 text-sm font-medium">
              <Checkbox checked={form.digest} onChange={(e) => setForm({ ...form, digest: e.target.checked })} />
              New-snapshot digest
            </label>
            <InfoPopover label="About the new-snapshot digest" to="/help/alerts">
              After each snapshot of your home house, one message with up to ten opportunities not listed before.
            </InfoPopover>
          </div>
          {form.digest && (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-2">
                <Label htmlFor="digest_min_profit">Conservative profit at least</Label>
                <Input id="digest_min_profit" inputMode="decimal" value={digestText} onChange={(e) => setDigestText(e.target.value)} aria-invalid={digestProfit == null} />
                {digestProfit != null && (
                  <span className="text-xs text-muted">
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
          <ul className="text-xs text-neg">
            {errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

/**
 * The settings this page edits as they are (the two gold amounts are typed text and are
 * handled apart). Save sends only the ones the user changed. Every other key (`views`,
 * `onboarding`, the two switches of the Crafting page) belongs to another page and may
 * have changed since this page was opened; sending the copy of that moment back would
 * undo the change (a saved view deleted, the dismissed card back).
 */
const EDITED = ['home_house', 'risk_profile', 'trade_blackwater', 'time_zone', 'characters', 'quiet_hours', 'briefing_times', 'digest', 'digest_min_confidence', 'discord'] as const

/** The keys of `EDITED` whose value in `form` differs from the stored one. */
export function changedSettings(saved: UserSettings, form: UserSettings): Partial<UserSettings> {
  const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
  return Object.fromEntries(EDITED.filter((k) => !same(form[k], saved[k])).map((k) => [k, form[k]]))
}

function SettingsForm({ data }: { data: SettingsResponse }) {
  const qc = useQueryClient()
  const saved = data.settings
  // What the user changed and has not saved yet, laid over the stored settings. A field
  // the user did not touch follows the stored value when the settings are read again
  // (another tab or the phone changed it), and does not count as a change.
  const [edits, setEdits] = useState<Partial<UserSettings>>({})
  const form: UserSettings = { ...saved, ...edits }
  const setForm = (next: UserSettings) => setEdits(changedSettings(saved, next))
  // The typed gold amounts: null while untouched, then the text as typed.
  const [budgetTyped, setBudgetText] = useState<string | null>(null)
  const budgetText = budgetTyped ?? formatGold(saved.budget)
  const budget = parseGold(budgetText)
  const [digestTyped, setDigestText] = useState<string | null>(null)
  const digestText = digestTyped ?? formatGold(saved.digest_min_profit)
  const digestProfit = parseGold(digestText)
  const reset = () => {
    setEdits({})
    setBudgetText(null)
    setDigestText(null)
  }
  const save = useMutation({
    mutationFn: (body: Partial<UserSettings>) =>
      api<Pick<SettingsResponse, 'settings' | 'professions'> & { recalculated: boolean }>('/settings', { method: 'PUT', json: body }),
    onSuccess: (res) => {
      qc.setQueryData<SettingsResponse>(['settings'], (old) => (old ? { ...old, settings: res.settings, professions: res.professions } : old))
      settingsSaved(qc)
      reset()
      toast.success(res.recalculated ? 'Settings saved; recipes recalculated' : 'Settings saved')
    },
    onError: (e) => toast.error(`Not saved: ${e.message}`),
  })
  const errors = characterErrors(form.characters)
  const alertErrors = alertSettingErrors(form, digestProfit, digestText)
  const invalid = budget == null || digestProfit == null || errors.length > 0 || alertErrors.length > 0
  // The request body: the changed keys only (an edit that the stored value has caught up
  // with is no change).
  const body = changedSettings(saved, form)
  if (body.characters) body.characters = body.characters.map((c) => ({ ...c, name: c.name.trim() }))
  if (budget != null && budget !== saved.budget) body.budget = budget
  if (digestProfit != null && digestProfit !== saved.digest_min_profit) body.digest_min_profit = digestProfit
  const dirty = Object.keys(body).length > 0 || budget == null || digestProfit == null
  const profName = new Map(data.options.professions.map((p) => [p.id, p.name]))

  return (
    <form
      className="flex max-w-2xl flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (invalid || !dirty) return
        save.mutate(body)
      }}
    >
      <Card>
        <CardHeader>
          <CardTitle infoTo="/help/getting-started" info="Used by the daily plan, Flips and Crafting.">
            Trading
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <Label htmlFor="home_house">Home auction house</Label>
            <Select id="home_house" value={form.home_house} onChange={(e) => setForm({ ...form, home_house: Number(e.target.value) })}>
              {data.options.home_house.map((h) => (
                <option key={h} value={h}>
                  {HOUSE_NAMES[h] ?? h} ({h})
                </option>
              ))}
            </Select>
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="budget">Budget</Label>
            <Input id="budget" inputMode="decimal" value={budgetText} onChange={(e) => setBudgetText(e.target.value)} aria-invalid={budget == null} />
            <span className={budget == null ? 'text-xs text-neg' : 'text-xs text-muted'}>
              {budget == null ? goldError(budgetText, 'Enter gold, e.g. 1500 or 12g 34s 56c') : <>= <GoldAmount copper={budget} /></>}
            </span>
          </div>
          <div className="flex flex-col gap-2 sm:col-span-2">
            <Label htmlFor="risk_profile">Risk profile</Label>
            <Select id="risk_profile" value={form.risk_profile} onChange={(e) => setForm({ ...form, risk_profile: e.target.value as RiskProfile })}>
              {data.options.risk_profile.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </Select>
            <span className="text-xs text-muted">{RISK_TEXT[form.risk_profile]}</span>
          </div>
          {/* At home on Blackwater there is nothing to switch on. */}
          {form.home_house !== BLACKWATER && (
            <label className="flex items-start gap-2 text-sm sm:col-span-2">
              <Checkbox className="mt-1" checked={form.trade_blackwater} onChange={(e) => setForm({ ...form, trade_blackwater: e.target.checked })} />
              <span>
                Trade on Blackwater
                <span className="block text-xs text-muted">
                  Off: no plan buys or sells on the neutral house. On: cross-house trades and vendor flips there too; you need a character on both
                  houses.
                </span>
              </span>
            </label>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle info="Day boundaries for statistics always use realm time (Europe/Paris).">Display</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex max-w-sm flex-col gap-2">
            <Label htmlFor="time_zone">Time zone</Label>
            <Select id="time_zone" value={form.time_zone} onChange={(e) => setForm({ ...form, time_zone: e.target.value })}>
              {zones(form.time_zone).map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </Select>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle
            infoTo="/help/crafting"
            info={
              <>
                <p>
                  Crafting recommendations use the professions of your characters on your home auction house and on Blackwater (the highest skill
                  when two share one): goods of the other faction do not get there.
                </p>
                <p>
                  Enter the skill, too: a recipe is recommended only when one of them has the skill it needs. Without a skill, a character counts as
                  able to make everything.
                </p>
                <p>
                  Whether reagents are crafted rather than bought, and whether your cooldowns are up, is set on the{' '}
                  <Link to="/crafting" className="underline">
                    Crafting page
                  </Link>
                  .
                </p>
              </>
            }
          >
            Characters and professions
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <CharactersEditor
            value={form.characters}
            onChange={(characters) => setForm({ ...form, characters })}
            home={form.home_house}
            houses={data.options.home_house}
            professions={data.options.professions}
          />
          {data.options.professions.length === 0 && (
            <p className="text-xs text-muted">No professions loaded yet: run `fah recipes load` on the server.</p>
          )}
          {errors.length > 0 && (
            <ul className="text-xs text-neg">
              {errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted" data-testid="professions-union">
            Used for crafting on {HOUSE_NAMES[data.settings.home_house] ?? data.settings.home_house}:{' '}
            {data.professions.length
              ? data.professions.map((p) => `${profName.get(p.id) ?? p.id}${p.skill != null ? ` ${p.skill}` : ''}`).join(', ')
              : 'none (every profession counts until you add one there)'}
            {dirty ? ' (before your unsaved changes)' : ''}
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
          onClick={reset}
        >
          Reset
        </Button>
      </div>
    </form>
  )
}

/** Change the own password (P09B). The API ends every other session of the user. */
function PasswordCard() {
  return (
    <Card className="mt-4 max-w-2xl">
      <CardHeader>
        <CardTitle>Password</CardTitle>
        <p className="text-label text-muted">Changing it signs you out everywhere else.</p>
      </CardHeader>
      <CardContent>
        <PasswordForm
          onDone={() => toast.success('Password changed; your other sessions are signed out')}
          onError={(m) => toast.error(`Not changed: ${m}`)}
        />
      </CardContent>
    </Card>
  )
}

export function SettingsPage() {
  const settings = useSettings()
  return (
    <div>
      <PageHeader title="Settings">
        <Link to="/welcome" className="text-sm text-muted underline">
          Open the setup wizard
        </Link>
      </PageHeader>
      {settings.data ? <SettingsForm data={settings.data} /> : <Skeleton className="h-96 max-w-2xl" />}
      <PasswordCard />
    </div>
  )
}
