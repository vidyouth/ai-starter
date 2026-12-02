import { Link } from 'react-router-dom'
import { CircleSlash } from 'lucide-react'
import { EmptyState, Panel } from '@/components/shell/states'

export default function NotFound() {
  return (
    <Panel>
      <EmptyState
        icon={CircleSlash}
        className="py-16"
        action={
          <Link to="/" className="text-data text-ink underline underline-offset-4">
            Back to overview
          </Link>
        }
      >
        This page doesn&apos;t exist.
      </EmptyState>
    </Panel>
  )
}
