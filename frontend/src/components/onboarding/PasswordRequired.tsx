import { useMutation, useQueryClient } from '@tanstack/react-query'
import { PasswordForm } from '@/components/PasswordForm'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api, ApiError, MIN_PASSWORD, NOT_SIGNED_OUT, OWN_ERROR } from '@/lib/api'

/** The only screen while the account's password was chosen by an admin (P12). The API
 * refuses everything else until the user picks their own. */
export function PasswordRequiredPage({ username }: { username: string }) {
  const qc = useQueryClient()
  // As in the Layout: only an answer of the server ends the session. A 401 (it had ended
  // already) leads to the login page like every 401.
  const logout = useMutation({
    mutationFn: () => api('/logout', { method: 'POST' }),
    meta: OWN_ERROR,
    onSuccess: () => {
      qc.clear()
      window.location.assign('/login')
    },
  })
  const logoutFailed = logout.isError && !(logout.error instanceof ApiError && logout.error.status === 401)
  return (
    <div className="grid min-h-screen place-items-center p-4">
      <Card className="w-full max-w-sm" data-testid="password-required">
        <CardHeader>
          <div className="mb-2 grid size-10 place-items-center rounded-lg bg-accent text-lg font-bold text-bg">F</div>
          <CardTitle className="text-lg">Welcome, {username}</CardTitle>
          <CardDescription>
            Your password was set by the admin. Choose your own before you start: at least {MIN_PASSWORD} characters. It
            signs you out on your other devices.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <PasswordForm
            columns={false}
            currentLabel="Password you were given"
            submitLabel="Set my password"
            onDone={() => void qc.invalidateQueries({ queryKey: ['session'] })}
          />
          <Button variant="ghost" size="sm" className="self-start" disabled={logout.isPending} onClick={() => logout.mutate()}>
            Sign out
          </Button>
          {logoutFailed && (
            <p role="alert" className="text-xs text-neg">
              {NOT_SIGNED_OUT}
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
