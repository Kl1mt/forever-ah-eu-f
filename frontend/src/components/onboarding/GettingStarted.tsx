import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Circle, X } from 'lucide-react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api, type OnboardingResponse, type OnboardingState } from '@/lib/api'
import { confirm, STEP_TEXT } from '@/lib/onboarding'
import { useOnboarding } from '@/lib/queries'
import { cn } from '@/lib/utils'

/** Write the onboarding state (one settings key) and refresh the card. */
export function useOnboardingWrite() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (state: OnboardingState) => api('/settings', { method: 'PUT', json: { onboarding: state } }),
    onMutate: (state) => {
      qc.setQueryData<OnboardingResponse>(['onboarding'], (old) => (old ? { ...old, state } : old))
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['onboarding'] })
      void qc.invalidateQueries({ queryKey: ['settings'] })
    },
  })
}

/** The Dashboard's "getting started" card (P12): the open setup steps and three first
 * actions. Each step's state comes from the real data (GET /api/onboarding). */
export function GettingStarted({ force = false }: { force?: boolean }) {
  const onboarding = useOnboarding()
  const write = useOnboardingWrite()
  const d = onboarding.data
  if (!d || (!d.show_card && !force)) return null
  const setup = d.steps.filter((s) => s.kind === 'setup')
  const actions = d.steps.filter((s) => s.kind === 'action')
  const done = d.steps.filter((s) => s.done).length
  const item = (s: (typeof d.steps)[number]) => (
    <li key={s.id} className="flex items-center gap-2 text-sm" data-step={s.id} data-done={s.done}>
      {s.done ? <CheckCircle2 className="size-4 shrink-0 text-ok" aria-label="done" /> : <Circle className="size-4 shrink-0 text-muted-foreground" aria-label="open" />}
      {s.done ? (
        <span className="text-muted-foreground line-through">{STEP_TEXT[s.id].label}</span>
      ) : (
        <Link
          to={STEP_TEXT[s.id].to}
          className="underline-offset-2 hover:underline"
          onClick={() => {
            if (s.id === 'plan') {
              write.mutate(confirm(d.state, 'plan'))
              document.getElementById('plan')?.scrollIntoView({ behavior: 'smooth' })
            }
          }}
        >
          {STEP_TEXT[s.id].label}
        </Link>
      )}
    </li>
  )
  return (
    <Card data-testid="getting-started">
      <CardHeader className="flex-row items-start justify-between gap-2">
        <div className="flex flex-col gap-1">
          <CardTitle>Getting started</CardTitle>
          <CardDescription>
            {done} of {d.steps.length} done. Each item ticks itself once the setting or the first trade is there.
          </CardDescription>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Hide getting started"
          title="Hide (Help brings it back)"
          onClick={() => write.mutate({ ...d.state, dismissed: true })}
        >
          <X />
        </Button>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-2">
          <h4 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Set up</h4>
          <ul className="flex flex-col gap-1.5">{setup.map(item)}</ul>
        </div>
        <div className="flex flex-col gap-2">
          <h4 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">First steps</h4>
          <ul className="flex flex-col gap-1.5">{actions.map(item)}</ul>
          <p className={cn('mt-auto text-xs text-muted-foreground')}>
            <Link to="/welcome" className="underline">
              Open the setup wizard again
            </Link>{' '}
            · <Link to="/help" className="underline">Help</Link>
          </p>
        </div>
      </CardContent>
    </Card>
  )
}
