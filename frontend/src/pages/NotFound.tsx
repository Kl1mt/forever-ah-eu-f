import { Link } from 'react-router'
import { PageHeader } from '@/components/Layout'

export function NotFoundPage() {
  return (
    <div>
      <PageHeader title="Not here yet" />
      <p className="text-sm text-muted-foreground">
        This page does not exist, or a later phase builds it. <Link to="/" className="text-primary hover:underline">Back to the dashboard</Link>.
      </p>
    </div>
  )
}
