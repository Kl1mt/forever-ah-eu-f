import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router'
import { Layout } from '@/components/Layout'
import { api, setUnauthorizedHandler } from '@/lib/api'
import { CraftingPage } from '@/pages/Crafting'
import { DashboardPage } from '@/pages/Dashboard'
import { DevComponentsPage } from '@/pages/DevComponents'
import { FlipsPage } from '@/pages/Flips'
import { HelpRecommendationsPage } from '@/pages/HelpRecommendations'
import { ItemPage } from '@/pages/Item'
import { LoginPage } from '@/pages/Login'
import { MarketPage } from '@/pages/Market'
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
  return null
}

function RequireSession() {
  const session = useQuery({ queryKey: ['session'], queryFn: () => api<{ authenticated: boolean }>('/session'), retry: false })
  if (session.isPending) return <div className="p-8 text-sm text-muted-foreground">Loading…</div>
  if (session.isError) return <Navigate to="/login" replace />
  return <Outlet />
}

export function App() {
  return (
    <BrowserRouter>
      <UnauthorizedRedirect />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireSession />}>
          <Route element={<Layout />}>
            <Route index element={<DashboardPage />} />
            <Route path="market" element={<MarketPage />} />
            <Route path="flips" element={<FlipsPage />} />
            <Route path="crafting" element={<CraftingPage />} />
            <Route path="crafting/:recipeId" element={<RecipePage />} />
            <Route path="help/how-recommendations-work" element={<HelpRecommendationsPage />} />
            <Route path="item/:skuId" element={<ItemPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="system" element={<SystemPage />} />
            <Route path="dev/components" element={<DevComponentsPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
