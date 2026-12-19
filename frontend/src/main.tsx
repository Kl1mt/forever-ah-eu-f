import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Toaster, toast } from 'sonner'
import { App } from './App'
import { ApiError, PASSWORD_CHANGE_REQUIRED } from './lib/api'
import './index.css'

// Global error toast. 401s are not toasted: the API client sends the user to /login.
function report(error: unknown) {
  if (error instanceof ApiError && error.status === 401) return
  // The app shows the password step instead (P12).
  if (error instanceof ApiError && error.message === PASSWORD_CHANGE_REQUIRED) return
  toast.error(error instanceof Error ? error.message : String(error), { id: String(error) })
}

const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: report }),
  mutationCache: new MutationCache({
    onError: (error, _variables, _context, mutation) => {
      if (!mutation.meta?.ownError) report(error)
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: true,
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
      <Toaster theme="dark" position="bottom-right" richColors closeButton />
    </QueryClientProvider>
  </StrictMode>,
)
