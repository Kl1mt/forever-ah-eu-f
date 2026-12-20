import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label } from '@/components/ui/input'
import { api, ApiError, OWN_ERROR } from '@/lib/api'

export function LoginPage() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const login = useMutation({
    mutationFn: (body: { username: string; password: string }) => api('/login', { method: 'POST', json: body }),
    meta: OWN_ERROR,
    onSuccess: () => {
      // Whoever used this page before may have left answers in the cache (a tab that was
      // left open); the next user starts from none, the session included.
      qc.clear()
      const next = params.get('next')
      navigate(next && next.startsWith('/') && !next.startsWith('//') ? next : '/', { replace: true })
    },
  })
  // What the API said, or 0 when the request got no answer from it (no network, or the
  // proxy's 502 while the API restarts): only the API knows that a password is wrong.
  const status = !login.isError ? null : login.error instanceof ApiError && login.error.status < 500 ? login.error.status : 0
  return (
    <div className="grid min-h-screen place-items-center p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <div className="mb-2 grid size-10 place-items-center rounded-lg bg-accent text-lg font-bold text-bg">F</div>
          <CardTitle className="text-lg">Forever AH Trader</CardTitle>
          <CardDescription>Sign in to see your auction house data.</CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              if (username.trim() && password) login.mutate({ username: username.trim(), password })
            }}
          >
            <Label htmlFor="username">Username</Label>
            <Input
              id="username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {status != null && (
              <p role="alert" className="text-sm text-neg">
                {status === 0
                  ? 'The server does not answer. Try again in a minute.'
                  : status === 429
                    ? 'Too many failed attempts. Try again in 15 minutes.'
                    : status === 403
                      ? 'This account is disabled. Ask the admin.'
                      : 'Wrong username or password.'}
              </p>
            )}
            <Button type="submit" disabled={!username.trim() || !password || login.isPending}>
              {login.isPending ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
