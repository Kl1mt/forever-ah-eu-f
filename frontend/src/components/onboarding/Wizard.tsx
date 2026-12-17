import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { CharactersEditor, characterErrors } from '@/components/CharactersEditor'
import { GoldAmount } from '@/components/GoldAmount'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, NativeSelect } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import {
  api,
  HOUSE_NAMES,
  type OnboardingResponse,
  type OnboardingState,
  type RiskProfile,
  type SettingsResponse,
  type UserSettings,
} from '@/lib/api'
import { formatGold, parseGold } from '@/lib/format'
import { browserZone, confirm, PROFILE_WORDS, profileSummary, WIZARD_STEPS, WIZARD_TITLES, wizardStep, type WizardStep } from '@/lib/onboarding'
import { useOnboarding, useSettings } from '@/lib/queries'
import { cn } from '@/lib/utils'

function zones(current: string): string[] {
  const list = typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : []
  return list.includes(current) ? list : [current, ...list]
}

/** Save settings and the onboarding state in one PUT (all or nothing), then refresh. */
function useSave() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Partial<UserSettings>) => api('/settings', { method: 'PUT', json: body }),
    onSuccess: () => {
      for (const key of ['settings', 'onboarding', 'plan', 'opportunities', 'crafting']) void qc.invalidateQueries({ queryKey: [key] })
    },
  })
}

interface StepProps {
  settings: SettingsResponse
  onboarding: OnboardingResponse
  state: OnboardingState
  next: () => void
}

function Footer({ onSkip, busy, ready = true, label = 'Save and continue', error }: { onSkip?: () => void; busy: boolean; ready?: boolean; label?: string; error?: string | null }) {
  return (
    <div className="flex flex-col gap-2 pt-2">
      {error && (
        <p role="alert" className="text-xs text-destructive">
          Not saved: {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={!ready || busy}>
          {busy ? 'Saving…' : label}
        </Button>
        {onSkip && (
          <Button type="button" variant="ghost" onClick={onSkip}>
            Skip this step
          </Button>
        )}
      </div>
    </div>
  )
}

function HouseStep({ settings, onboarding, state, next }: StepProps) {
  const done = onboarding.steps.find((s) => s.id === 'house')?.done ?? false
  const zone = browserZone()
  const [house, setHouse] = useState(settings.settings.home_house)
  const [tz, setTz] = useState(done || !zone ? settings.settings.time_zone : zone)
  const save = useSave()
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate({ home_house: house, time_zone: tz, onboarding: confirm(state, 'house') }, { onSuccess: next })
      }}
    >
      <p className="text-sm text-muted-foreground">
        Prices, plans and alerts are for this auction house unless you pick another one on a page. Times are shown in your time zone; we chose the
        one your browser reports.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-2">
          <Label htmlFor="wz-house">Home auction house</Label>
          <NativeSelect id="wz-house" value={house} onChange={(e) => setHouse(Number(e.target.value))}>
            {settings.options.home_house.map((h) => (
              <option key={h} value={h}>
                {HOUSE_NAMES[h] ?? h} ({h})
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="wz-tz">Time zone</Label>
          <NativeSelect id="wz-tz" value={tz} onChange={(e) => setTz(e.target.value)}>
            {zones(tz).map((z) => (
              <option key={z} value={z}>
                {z}
              </option>
            ))}
          </NativeSelect>
        </div>
      </div>
      <Footer busy={save.isPending} error={save.error?.message} />
    </form>
  )
}

function BudgetStep({ settings, onboarding, state, next }: StepProps) {
  const profileDone = onboarding.steps.find((s) => s.id === 'risk_profile')?.done ?? false
  const current = settings.settings.budget
  const [text, setText] = useState(current > 0 ? formatGold(current) : '')
  // Conservative for a new user until the backtest has measured the advice (master plan s7).
  const [profile, setProfile] = useState<RiskProfile>(profileDone ? settings.settings.risk_profile : 'conservative')
  const budget = text.trim() === '' ? 0 : parseGold(text)
  const save = useSave()
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (budget == null) return
        save.mutate({ budget, risk_profile: profile, onboarding: confirm(state, 'risk_profile') }, { onSuccess: next })
      }}
    >
      <div className="flex flex-col gap-2">
        <Label htmlFor="wz-budget">Budget</Label>
        <Input id="wz-budget" inputMode="decimal" placeholder="e.g. 300 or 300g" value={text} onChange={(e) => setText(e.target.value)} aria-invalid={budget == null} className="max-w-xs" />
        <span className={budget == null ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
          {budget == null ? (
            'Enter gold, e.g. 1500 or 12g 34s 56c'
          ) : budget === 0 ? (
            'Not set: the daily plan suggests no purchases until you enter one.'
          ) : (
            <>
              = <GoldAmount copper={budget} />
            </>
          )}
        </span>
        <p className="text-xs text-muted-foreground">
          The gold you are willing to tie up in auctions at once. The daily plan never spends more than this, and the risk profile limits how much of
          it goes into one item. You can change it any time in Settings.
        </p>
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-sm font-medium">Risk profile</legend>
        {settings.options.risk_profile.map((r) => (
          <label
            key={r}
            className={cn('flex cursor-pointer gap-3 rounded-md border p-3 text-sm', profile === r ? 'border-primary bg-primary/5' : 'hover:bg-accent')}
          >
            <input type="radio" name="risk_profile" value={r} checked={profile === r} onChange={() => setProfile(r)} className="mt-1" />
            <span className="flex flex-col gap-1">
              <span className="font-medium">
                <span className="capitalize">{r}</span> <span className="font-normal text-muted-foreground">{PROFILE_WORDS[r]}</span>
              </span>
              {settings.options.profiles?.[r] && <span className="text-xs text-muted-foreground">{profileSummary(settings.options.profiles[r], budget ?? 0)}</span>}
            </span>
          </label>
        ))}
        <p className="text-xs text-muted-foreground">
          Conservative is chosen for you until the tool has checked its advice against past prices. What tiers mean:{' '}
          <Link to="/help/glossary#tier" className="underline">
            glossary
          </Link>
          .
        </p>
      </fieldset>
      <Footer busy={save.isPending} ready={budget != null} error={save.error?.message} onSkip={next} />
    </form>
  )
}

function CharactersStep({ settings, next }: StepProps) {
  const [chars, setChars] = useState(settings.settings.characters)
  const errors = characterErrors(chars)
  const save = useSave()
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (errors.length) return
        save.mutate({ characters: chars.map((c) => ({ ...c, name: c.name.trim() })) }, { onSuccess: next })
      }}
    >
      <p className="text-sm text-muted-foreground">
        Crafting suggestions use the professions of all your characters. Add each character that has a profession; the skill is optional.
      </p>
      <CharactersEditor value={chars} onChange={setChars} houses={settings.options.home_house} professions={settings.options.professions} />
      {errors.length > 0 && (
        <ul className="text-xs text-destructive">
          {errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}
      <Footer busy={save.isPending} ready={errors.length === 0} error={save.error?.message} onSkip={next} />
    </form>
  )
}

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/

function ExtrasStep({ settings, state, next }: StepProps) {
  const [wallet, setWallet] = useState('')
  const [time, setTime] = useState(settings.settings.briefing_times[0] ?? '')
  const [discord, setDiscord] = useState(settings.settings.discord)
  const copper = wallet.trim() === '' ? null : parseGold(wallet)
  const walletBad = wallet.trim() !== '' && copper == null
  const timeBad = time !== '' && !HHMM.test(time)
  const save = useSave()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (walletBad || timeBad) return
        setBusy(true)
        setError(null)
        const wrote = copper != null ? api('/wallet', { method: 'PUT', json: { copper } }) : Promise.resolve(null)
        wrote
          .then(() =>
            save.mutateAsync({
              briefing_times: time ? [time] : [],
              discord,
              onboarding: confirm(state, 'notifications'),
            }),
          )
          .then(next, (err: Error) => setError(err.message))
          .finally(() => setBusy(false))
      }}
    >
      <p className="text-sm text-muted-foreground">All optional. You can change each of these later in Settings and Inventory.</p>
      <div className="flex flex-col gap-2">
        <Label htmlFor="wz-wallet">Gold on your characters now</Label>
        <Input id="wz-wallet" inputMode="decimal" placeholder="e.g. 250" value={wallet} onChange={(e) => setWallet(e.target.value)} aria-invalid={walletBad} className="max-w-xs" />
        <span className={walletBad ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
          {walletBad ? 'Enter gold, e.g. 1500 or 12g 34s 56c' : 'With it, Inventory shows your net worth, not only the items you hold.'}
        </span>
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="wz-time">Daily plan message at</Label>
        <Input id="wz-time" type="time" value={time} onChange={(e) => setTime(e.target.value)} className="max-w-[10rem]" aria-invalid={timeBad} />
        <span className="text-xs text-muted-foreground">In your time zone. Empty: no daily message.</span>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={discord} onChange={(e) => setDiscord(e.target.checked)} />
        Send my alerts and the daily plan to the shared Discord channel too
      </label>
      <Footer busy={busy} ready={!walletBad && !timeBad} error={error} onSkip={next} />
    </form>
  )
}

function NextStep({ finish, busy }: { finish: () => void; busy: boolean }) {
  return (
    <div className="flex flex-col gap-4 text-sm">
      <p>You are set up. Three things to do from here:</p>
      <ol className="flex list-decimal flex-col gap-2 pl-5">
        <li>
          Read <strong>today's plan</strong> on the Dashboard: what to buy, up to how many, at or below which price, and where to list it.
        </li>
        <li>
          When you buy or sell in the game, <strong>log the trade</strong> (the plan's "I bought this" button, or Inventory). The tool then tracks
          what you hold and advises when to sell.
        </li>
        <li>
          Questions? The <strong>Help</strong> section in the menu explains every page and term. "Not enough history" is normal in the first weeks:
          the Dashboard shows what is ready.
        </li>
      </ol>
      <div>
        <Button onClick={finish} disabled={busy}>
          {busy ? 'Saving…' : 'Go to the Dashboard'}
        </Button>
      </div>
    </div>
  )
}

/** The setup wizard (`/welcome`, P12): shown after the first login until finished or
 * skipped, and reachable again from Help and Settings. */
export function WizardPage() {
  const settings = useSettings()
  const onboarding = useOnboarding()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const step = wizardStep(params.get('step'))
  const index = WIZARD_STEPS.indexOf(step)
  const go = (s: WizardStep) => setParams({ step: s }, { replace: false })
  const next = () => go(WIZARD_STEPS[Math.min(index + 1, WIZARD_STEPS.length - 1)])
  const save = useSave()
  const qc = useQueryClient()
  const state = onboarding.data?.state
  const finish = () => {
    if (!state) return
    const done = { ...state, wizard_done: true }
    save.mutate(
      { onboarding: done },
      {
        onSuccess: () => {
          // Before navigating: the app sends users with an open wizard back here.
          qc.setQueryData<OnboardingResponse>(['onboarding'], (old) => (old ? { ...old, state: done, show_wizard: false } : old))
          navigate('/')
        },
      },
    )
  }
  const ready = settings.data && onboarding.data && state
  return (
    <div className="mx-auto flex min-h-screen max-w-2xl flex-col gap-4 p-4 sm:py-10">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="grid size-8 place-items-center rounded-lg bg-primary text-sm font-bold text-primary-foreground">F</div>
          <span className="text-sm font-semibold">Set up Forever AH Trader</span>
        </div>
        <Button variant="ghost" size="sm" onClick={finish} disabled={!state || save.isPending}>
          Skip setup
        </Button>
      </div>
      <ol className="flex gap-1" aria-label="Setup steps">
        {WIZARD_STEPS.map((s, i) => (
          <li key={s} className="flex-1">
            <button
              type="button"
              onClick={() => go(s)}
              aria-current={s === step ? 'step' : undefined}
              className={cn(
                'flex w-full flex-col gap-1 border-t-2 pt-2 text-left text-xs',
                i < index ? 'border-primary text-muted-foreground' : s === step ? 'border-primary font-medium' : 'border-border text-muted-foreground',
              )}
            >
              <span className="flex items-center gap-1">
                {i < index ? <Check className="size-3" /> : <span>{i + 1}.</span>}
                <span className="hidden sm:inline">{WIZARD_TITLES[s]}</span>
              </span>
            </button>
          </li>
        ))}
      </ol>
      <Card data-testid="wizard">
        <CardHeader>
          <CardTitle className="text-base">{WIZARD_TITLES[step]}</CardTitle>
          <CardDescription>
            Step {index + 1} of {WIZARD_STEPS.length}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {!ready ? (
            <Skeleton className="h-48" />
          ) : step === 'next' ? (
            <NextStep finish={finish} busy={save.isPending} />
          ) : (
            (() => {
              const props = { settings: settings.data, onboarding: onboarding.data, state, next }
              // key: a fresh form per step, so its fields start from the saved settings
              if (step === 'house') return <HouseStep key={step} {...props} />
              if (step === 'budget') return <BudgetStep key={step} {...props} />
              if (step === 'characters') return <CharactersStep key={step} {...props} />
              return <ExtrasStep key={step} {...props} />
            })()
          )}
        </CardContent>
      </Card>
      {index > 0 && (
        <Button variant="ghost" size="sm" className="self-start" onClick={() => go(WIZARD_STEPS[index - 1])}>
          Back
        </Button>
      )}
    </div>
  )
}
