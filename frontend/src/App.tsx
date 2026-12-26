import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router'
import { PageBoundary } from '@/components/ErrorBoundary'
import { Layout } from '@/components/Layout'
import { PasswordRequiredPage } from '@/components/onboarding/PasswordRequired'
import { WizardPage } from '@/components/onboarding/Wizard'
import { Button } from '@/components/ui/button'
import { ApiError, setPasswordRequiredHandler, setUnauthorizedHandler } from '@/lib/api'
import { useOnboarding, useSession } from '@/lib/queries'
import { AlertsPage } from '@/pages/Alerts'
import { AdminFeedbackPage, AdminPage, AdminUserInventoryPage, AdminUserPage } from '@/pages/Admin'
import { CraftingPage } from '@/pages/Crafting'
import { DashboardPage } from '@/pages/Dashboard'
import { DevComponentsPage } from '@/pages/DevComponents'
import { FlipsPage } from '@/pages/Flips'
import { HelpArticlePage, HelpIndexPage, HelpReportPage } from '@/pages/Help'
import { ImportPage } from '@/pages/Import'
import { InventoryPage } from '@/pages/Inventory'
import { ItemPage } from '@/pages/Item'
import { LoginPage } from '@/pages/Login'
import { MarketPage } from '@/pages/Market'
import { ModelPage } from '@/pages/Model'
import { NotFoundPage } from '@/pages/NotFound'
import { RecipePage } from '@/pages/Recipe'
import { SettingsPage } from '@/pages/Settings'
import { SystemPage } from '@/pages/System'

/** Any 401 from the API clears the cache and goes to /login, keeping the target page. */
function UnauthorizedRedirect() {
  const navigate = useNavigate()
  const location = useLocation()
  const qc = useQueryClient()
  useEffect(() => {
    setUnauthorizedHandler(() => {
      if (location.pathname === '/login') return
      qc.clear()
      navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}`, { replace: true })
    })
    return () => setUnauthorizedHandler(null)
  }, [navigate, location, qc])
  useEffect(() => {
    // P12: the password was reset by an admin while this tab was open.
    setPasswordRequiredHandler(() => void qc.invalidateQueries({ queryKey: ['session'] }))
    return () => setPasswordRequiredHandler(null)
  }, [qc])
  return null
}

function RequireSession() {
  const session = useSession()
  if (session.isPending) return <div className="p-8 text-sm text-muted">Loading…</div>
  // A session that was read once stays on screen when a later check of it fails (the API
  // restarting during an update, a phone waking up before its network is back): the user
  // is still signed in. A session that has ended is a 401, and any 401 clears the cache
  // and goes to the login page (`UnauthorizedRedirect`).
  if (!session.data) {
    const refused = session.error instanceof ApiError && session.error.status < 500
    if (refused) return <Navigate to="/login" replace />
    // The first check got no answer: nobody was signed out, so no login form (it could
    // not reach the server either).
    return (
      <div role="alert" className="mx-auto flex max-w-md flex-col items-start gap-3 p-8 text-sm">
        <h1 className="text-lg font-semibold">The server does not answer</h1>
        <p className="text-muted">This usually passes within a minute, for example while an update is installed.</p>
        <Button type="button" disabled={session.isFetching} onClick={() => void session.refetch()}>
          Try again
        </Button>
      </div>
    )
  }
  if (session.data.user.must_change_password) return <PasswordRequiredPage username={session.data.user.username} />
  return <WizardGate />
}

/** P12: until the setup wizard is finished or skipped, every page leads to it. */
function WizardGate() {
  const onboarding = useOnboarding()
  const location = useLocation()
  // Wait for the first answer, so a page does not flash before the redirect; an error
  // (an older API) lets the app through.
  if (onboarding.isPending) return <div className="p-8 text-sm text-muted">Loading…</div>
  if (onboarding.data?.show_wizard && location.pathname !== '/welcome') return <Navigate to="/welcome" replace />
  return <Outlet />
}

/** System and admin pages: other users get a "not found" page, as the API answers 403. */
function RequireAdmin() {
  const session = useSession()
  return session.data?.user.is_admin ? <Outlet /> : <NotFoundPage />
}

export function App() {
  return (
    <BrowserRouter>
      <UnauthorizedRedirect />
      {/* A page that throws while rendering shows a message, not a blank screen. The
          Layout has a second boundary around the page, so its navigation stays. */}
      <PageBoundary>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireSession />}>
            <Route path="welcome" element={<WizardPage />} />
            <Route element={<Layout />}>
              <Route index element={<DashboardPage />} />
              <Route path="market" element={<MarketPage />} />
              <Route path="flips" element={<FlipsPage />} />
              <Route path="model" element={<ModelPage />} />
              <Route path="crafting" element={<CraftingPage />} />
              <Route path="crafting/:recipeId" element={<RecipePage />} />
              <Route path="help" element={<HelpIndexPage />} />
              <Route path="help/report" element={<HelpReportPage />} />
              <Route path="help/:slug" element={<HelpArticlePage />} />
              <Route path="item/:skuId" element={<ItemPage />} />
              <Route path="inventory" element={<InventoryPage />} />
              <Route path="inventory/import" element={<ImportPage />} />
              <Route path="alerts" element={<AlertsPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route element={<RequireAdmin />}>
                <Route path="system" element={<SystemPage />} />
                <Route path="admin" element={<AdminPage />} />
                <Route path="admin/feedback" element={<AdminFeedbackPage />} />
                <Route path="admin/users/:userId" element={<AdminUserPage />} />
                <Route path="admin/users/:userId/inventory" element={<AdminUserInventoryPage />} />
              </Route>
              <Route path="dev/components" element={<DevComponentsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Route>
        </Routes>
      </PageBoundary>
    </BrowserRouter>
  )
}
