import { InventoryPage } from '@/pages/Inventory'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'
import { DailyPlan } from '@/components/DailyPlan'
import { GoldAmount } from '@/components/GoldAmount'
import { PageHeader } from '@/components/Layout'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox, Input, Label } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, HOUSE_NAMES, MIN_PASSWORD, type AdminUser } from '@/lib/api'
import { formatTime } from '@/lib/format'
import { useAdminFeedback, useAdminUser, useAdminUsers, useSession } from '@/lib/queries'

type Patch = { disabled?: boolean; is_admin?: boolean; password?: string }

function useUserMutations() {
  const qc = useQueryClient()
  const done = () => void qc.invalidateQueries({ queryKey: ['admin-users'] })
  const create = useMutation({
    mutationFn: (body: { username: string; password: string; is_admin: boolean }) =>
      api<{ user: AdminUser }>('/admin/users', { method: 'POST', json: body }),
    onSuccess: (r) => {
      toast.success(`Account ${r.user.username} created; they choose their own password at the first login`)
      done()
    },
    onError: (e) => toast.error(`Not created: ${e.message}`),
  })
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Patch }) => api<{ user: AdminUser }>(`/admin/users/${id}`, { method: 'PATCH', json: body }),
    onSuccess: (r, v) => {
      toast.success(v.body.password ? `New password set for ${r.user.username}; their sessions have ended${r.user.must_change_password ? " and they choose their own at the next login" : ""}` : `${r.user.username} updated`)
      done()
    },
    onError: (e) => toast.error(`Not changed: ${e.message}`),
  })
  return { create, patch }
}

function CreateUser() {
  const { create } = useUserMutations()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [isAdmin, setIsAdmin] = useState(false)
  const nameOk = /^[A-Za-z0-9_.-]{1,32}$/.test(username)
  const pwOk = password.length >= MIN_PASSWORD
  return (
    <Card>
      <CardHeader>
        <CardTitle infoTo="/help/admin#users" info="Give the person their username and first password; they change it under Settings.">
          New account
        </CardTitle>
        <p className="text-label text-muted">Usernames: letters, digits, “.”, “_”, “-”.</p>
      </CardHeader>
      <CardContent>
        <form
          className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto_auto]"
          onSubmit={(e) => {
            e.preventDefault()
            if (!nameOk || !pwOk) return
            create.mutate(
              { username, password, is_admin: isAdmin },
              {
                onSuccess: () => {
                  setUsername('')
                  setPassword('')
                  setIsAdmin(false)
                },
              },
            )
          }}
        >
          <div className="flex flex-col gap-2">
            <Label htmlFor="new-username">Username</Label>
            <Input id="new-username" autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="new-password">First password</Label>
            <Input id="new-password" type="text" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <label className="flex h-9 items-center gap-2 text-sm">
            <Checkbox checked={isAdmin} onChange={(e) => setIsAdmin(e.target.checked)} /> Admin
          </label>
          <Button type="submit" disabled={!nameOk || !pwOk || create.isPending}>
            Create
          </Button>
          {password && !pwOk && <p className="text-xs text-neg sm:col-span-4">At least {MIN_PASSWORD} characters.</p>}
        </form>
      </CardContent>
    </Card>
  )
}

function UserRow({ u, me }: { u: AdminUser; me: number | undefined }) {
  const { patch } = useUserMutations()
  const [resetting, setResetting] = useState(false)
  const [pw, setPw] = useState('')
  const self = u.user_id === me
  return (
    <>
      <TableRow data-testid={`user-${u.username}`}>
        <TableCell className="font-medium">
          <Link to={`/admin/users/${u.user_id}`} className="underline-offset-2 hover:underline">
            {u.username}
          </Link>
          {self && <span className="ml-1 text-xs text-muted">(you)</span>}
        </TableCell>
        <TableCell>
          <div className="flex gap-1">
            {u.is_admin && <Badge variant="warn">admin</Badge>}
            {u.disabled ? <Badge variant="bad">disabled</Badge> : <Badge variant="ok">active</Badge>}
            {u.must_change_password && (
              <Badge variant="outline" title="Chooses a new password at the next login">
                new password due
              </Badge>
            )}
          </div>
        </TableCell>
        <TableCell className="text-right">{u.budget ? <GoldAmount copper={u.budget} compact /> : <span className="text-muted">not set</span>}</TableCell>
        <TableCell>{u.risk_profile ?? 'balanced'}</TableCell>
        <TableCell>{HOUSE_NAMES[u.home_house ?? 111] ?? u.home_house}</TableCell>
        <TableCell className="text-right">{u.characters}</TableCell>
        <TableCell className="whitespace-nowrap">{u.last_login_at ? formatTime(u.last_login_at) : 'never'}</TableCell>
        <TableCell>
          <div className="flex flex-wrap justify-end gap-1">
            <Button size="sm" variant="outline" onClick={() => setResetting((v) => !v)}>
              Reset password
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={self}
              title={self ? 'You cannot change your own admin rights' : undefined}
              onClick={() => patch.mutate({ id: u.user_id, body: { is_admin: !u.is_admin } })}
            >
              {u.is_admin ? 'Remove admin' : 'Make admin'}
            </Button>
            <Button
              size="sm"
              variant={u.disabled ? 'outline' : 'destructive'}
              disabled={self}
              onClick={() => patch.mutate({ id: u.user_id, body: { disabled: !u.disabled } })}
            >
              {u.disabled ? 'Enable' : 'Disable'}
            </Button>
          </div>
        </TableCell>
      </TableRow>
      {resetting && (
        <TableRow>
          <TableCell colSpan={8}>
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                if (pw.length < MIN_PASSWORD) return
                patch.mutate(
                  { id: u.user_id, body: { password: pw } },
                  {
                    onSuccess: () => {
                      setPw('')
                      setResetting(false)
                    },
                  },
                )
              }}
            >
              <Label htmlFor={`pw-${u.user_id}`}>New password for {u.username}</Label>
              <Input id={`pw-${u.user_id}`} className="max-w-xs" autoComplete="off" value={pw} onChange={(e) => setPw(e.target.value)} />
              <Button type="submit" size="sm" disabled={pw.length < MIN_PASSWORD || patch.isPending}>
                Set
              </Button>
              <span className="text-xs text-muted">At least {MIN_PASSWORD} characters; ends their sessions.</span>
            </form>
          </TableCell>
        </TableRow>
      )}
    </>
  )
}

/** Admin panel (P09B): accounts and a read-only look at each user's data. */
export function AdminPage() {
  const list = useAdminUsers()
  const me = useSession().data?.user.user_id
  const reports = useAdminFeedback(false).data?.open
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="Users">
        <Button variant="outline" size="sm" asChild>
          <Link to="/admin/feedback" data-testid="feedback-link">
            Problem reports{reports ? ` (${reports} open)` : ''}
          </Link>
        </Button>
      </PageHeader>
      <Card>
        <CardHeader>
          <CardTitle infoTo="/help/admin#users" info="Users see only their own settings, characters and plans. Open a name for a read-only view.">
            Accounts
          </CardTitle>
        </CardHeader>
        <CardContent>
          {!list.data ? (
            <Skeleton className="h-32" />
          ) : (
            <div className="overflow-x-auto">
              <Table cards>
                <TableHeader>
                  <TableRow>
                    <TableHead>User</TableHead>
                    <TableHead>State</TableHead>
                    <TableHead className="text-right">Budget</TableHead>
                    <TableHead>Profile</TableHead>
                    <TableHead>Home</TableHead>
                    <TableHead className="text-right">Characters</TableHead>
                    <TableHead>Last login</TableHead>
                    <TableHead />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {list.data.items.map((u) => (
                    <UserRow key={u.user_id} u={u} me={me} />
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
      <CreateUser />
    </div>
  )
}

/** One user's settings, characters and today's plan, read-only (decision 2). */
export function AdminUserPage() {
  const id = Number(useParams().userId)
  const view = useAdminUser(id)
  const v = view.data
  const profName = new Map((v?.options.professions ?? []).map((p) => [p.id, p.name]))
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={v ? `User ${v.user.username}` : 'User'}>
        <div className="flex gap-2">
          <Button asChild variant="outline" size="sm">
            <Link to={`/admin/users/${id}/inventory`}>Inventory</Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link to="/admin">All users</Link>
          </Button>
        </div>
      </PageHeader>
      {!v ? (
        view.isError ? (
          <p className="text-sm text-neg">{view.error.message}</p>
        ) : (
          <Skeleton className="h-64" />
        )
      ) : (
        <>
          <Card data-testid="admin-user-settings">
            <CardHeader>
              <CardTitle>Settings</CardTitle>
              <p className="text-label text-muted">Read-only. {v.user.disabled ? 'This account is disabled.' : ''}</p>
            </CardHeader>
            <CardContent className="grid gap-3 text-sm sm:grid-cols-4">
              <div>
                <div className="text-xs text-muted">Home house</div>
                {HOUSE_NAMES[v.settings.home_house] ?? v.settings.home_house}
              </div>
              <div>
                <div className="text-xs text-muted">Budget</div>
                {v.settings.budget ? <GoldAmount copper={v.settings.budget} /> : 'not set'}
              </div>
              <div>
                <div className="text-xs text-muted">Risk profile</div>
                {v.settings.risk_profile}
              </div>
              <div>
                <div className="text-xs text-muted">Trades on Blackwater</div>
                {v.settings.trade_blackwater ? 'yes' : 'no'}
              </div>
              <div>
                <div className="text-xs text-muted">Time zone</div>
                {v.settings.time_zone}
              </div>
              <div className="sm:col-span-4">
                <div className="text-xs text-muted">Characters</div>
                {v.settings.characters.length === 0 ? (
                  'none'
                ) : (
                  <ul className="list-inside list-disc">
                    {v.settings.characters.map((c) => (
                      <li key={c.name}>
                        {c.name} ({HOUSE_NAMES[c.house_id] ?? c.house_id}):{' '}
                        {c.professions.length
                          ? c.professions.map((p) => `${profName.get(p.id) ?? p.id}${p.skill != null ? ` ${p.skill}` : ''}`).join(', ')
                          : 'no professions'}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </CardContent>
          </Card>
          <DailyPlan given={v.plan} owner={v.user.username} />
        </>
      )}
    </div>
  )
}

/** The admin's read-only view of one user's positions, ledger and profit (P10). */
export function AdminUserInventoryPage() {
  const id = Number(useParams().userId)
  const view = useAdminUser(id)
  return <InventoryPage user={id} owner={view.data?.user.username ?? `user ${id}`} />
}

/** `/admin/feedback`: the problem reports users sent from the help section (P12). */
export function AdminFeedbackPage() {
  const [showAll, setShowAll] = useState(false)
  const list = useAdminFeedback(showAll ? null : false)
  const qc = useQueryClient()
  const resolve = useMutation({
    mutationFn: ({ id, resolved }: { id: number; resolved: boolean }) =>
      api(`/admin/feedback/${id}`, { method: 'PATCH', json: { resolved } }),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['admin-feedback'] }),
  })
  return (
    <div className="flex max-w-4xl flex-col gap-4">
      <PageHeader title="Problem reports">
        <Button variant="outline" size="sm" onClick={() => setShowAll((v) => !v)}>
          {showAll ? 'Open only' : 'Show resolved too'}
        </Button>
        <Button variant="ghost" size="sm" asChild>
          <Link to="/admin">Users</Link>
        </Button>
      </PageHeader>
      {!list.data ? (
        <Skeleton className="h-32" />
      ) : list.data.items.length === 0 ? (
        <p className="text-sm text-muted">No {showAll ? '' : 'open '}reports.</p>
      ) : (
        <div className="flex flex-col gap-2" data-testid="feedback-list">
          {list.data.items.map((f) => (
            <Card key={f.feedback_id} className={f.resolved ? 'opacity-60' : undefined} data-testid="feedback-item">
              <CardContent className="flex flex-col gap-2">
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  <span className="font-medium text-text">{f.username ?? 'deleted user'}</span>
                  <span>{formatTime(f.created_at, { withDate: true })}</span>
                  {f.page &&
                    (/^\/(?![/\\])/.test(f.page) ? (
                      <Link to={f.page} className="underline">
                        {f.page}
                      </Link>
                    ) : (
                      <span>{f.page}</span>
                    ))}
                  {f.resolved && <Badge variant="outline">resolved</Badge>}
                  <Button
                    variant="ghost"
                    size="sm"
                    className="ml-auto"
                    disabled={resolve.isPending}
                    onClick={() => resolve.mutate({ id: f.feedback_id, resolved: !f.resolved })}
                  >
                    {f.resolved ? 'Reopen' : 'Mark resolved'}
                  </Button>
                </div>
                <p className="text-sm whitespace-pre-wrap">{f.body}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
