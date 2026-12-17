import { useMutation, useQueryClient } from '@tanstack/react-query'
import { PasswordForm } from '@/components/PasswordForm'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api, MIN_PASSWORD } from '@/lib/api'

/** The only screen while the account's password was chosen by an admin (P12). The API
 * refuses everything else until the user picks their own. */
export function PasswordRequiredPage({ username }: { username: string }) {
  const qc = useQueryClient()
  const logout = useMutation({
    mutationFn: () => api('/logout', { method: 'POST' }),
    onSettled: () => {
      qc.clear()
      window.location.assign('/login')
    },
  })
  return (
    <div className="grid min-h-screen place-items-center p-4">
      <Card className="w-full max-w-sm" data-testid="password-required">
        <CardHeader>
          <div className="mb-2 grid size-10 place-items-center rounded-lg bg-primary text-lg font-bold text-primary-foreground">F</div>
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
          <Button variant="ghost" size="sm" className="self-start" onClick={() => logout.mutate()}>
            Sign out
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}
