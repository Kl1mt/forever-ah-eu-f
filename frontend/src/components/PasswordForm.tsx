import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input, Label } from '@/components/ui/input'
import { api, MIN_PASSWORD } from '@/lib/api'
import { cn } from '@/lib/utils'

/** Why a new password cannot be sent yet, or null (P09B rule: at least MIN_PASSWORD characters). */
export function passwordProblem(current: string, next: string, repeat: string): string | null {
  if (next && next.length < MIN_PASSWORD) return `At least ${MIN_PASSWORD} characters.`
  if (repeat && repeat !== next) return 'The two entries differ.'
  if (current && next && next === current) return 'Choose a password different from the current one.'
  return null
}

/** Current, new and repeat fields with the change button (`POST /api/password`). The API
 * ends every other session of the user and sets a new cookie for this one. */
export function PasswordForm({
  onDone,
  onError,
  submitLabel = 'Change password',
  currentLabel = 'Current password',
  columns = true,
}: {
  onDone: () => void
  onError?: (message: string) => void
  submitLabel?: string
  currentLabel?: string
  /** Three columns from the small breakpoint up (Settings), or one (the first-login step). */
  columns?: boolean
}) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState<string | null>(null)
  const change = useMutation({
    mutationFn: () => api('/password', { method: 'POST', json: { current, new: next } }),
    onSuccess: () => {
      setCurrent('')
      setNext('')
      setRepeat('')
      setError(null)
      onDone()
    },
    onError: (e) => {
      setError(e.message)
      onError?.(e.message)
    },
  })
  const problem = passwordProblem(current, next, repeat)
  const ready = !!current && !!next && next === repeat && !problem && !change.isPending
  return (
    <form
      className={cn('grid gap-4', columns && 'sm:grid-cols-3')}
      onSubmit={(e) => {
        e.preventDefault()
        if (ready) change.mutate()
      }}
    >
      <div className="flex flex-col gap-2">
        <Label htmlFor="pw-current">{currentLabel}</Label>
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
      {(problem || error) && (
        <p role="alert" className={cn('text-xs text-destructive', columns && 'sm:col-span-3')}>
          {problem ?? `Not changed: ${error}`}
        </p>
      )}
      <div className={cn(columns && 'sm:col-span-3')}>
        <Button type="submit" variant={columns ? 'outline' : 'default'} disabled={!ready}>
          {change.isPending ? 'Changing…' : submitLabel}
        </Button>
      </div>
    </form>
  )
}
