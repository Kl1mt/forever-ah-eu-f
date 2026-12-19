import { Component, type ErrorInfo, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import { Button } from '@/components/ui/button'

interface Props {
  children: ReactNode
  /** When this changes after a failure, the children are tried again (a new page). */
  resetKey?: string
}

/**
 * Catches an error thrown while a page renders. Without it React removes the whole app
 * and leaves a blank screen. The message says what to do and never shows the error's own
 * text (it is internal; the browser console has it).
 */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack)
  }

  componentDidUpdate(prev: Props) {
    if (this.state.failed && prev.resetKey !== this.props.resetKey) this.setState({ failed: false })
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" className="mx-auto flex max-w-md flex-col items-start gap-3 p-8 text-sm">
        <h1 className="text-lg font-semibold">Something went wrong on this page</h1>
        <p className="text-muted">
          The page could not be shown. Reload it, or open another page. What you typed and did not save is lost. If it happens again, tell the
          admin what you did just before.
        </p>
        <div className="flex items-center gap-3">
          <Button type="button" onClick={() => window.location.reload()}>
            Reload
          </Button>
          <a href="/" className="text-accent-ink hover:underline">
            Open the Dashboard
          </a>
        </div>
      </div>
    )
  }
}

/** The boundary of the routes: opening another page leaves the message. */
export function PageBoundary({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  return <ErrorBoundary resetKey={pathname}>{children}</ErrorBoundary>
}
