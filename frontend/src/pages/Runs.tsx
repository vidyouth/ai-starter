import { History } from 'lucide-react'
import { useRuns } from '@/api/hooks'
import { EmptyState, ErrorState, Panel, PanelHeader } from '@/components/shell/states'
import { RunsSkeleton, RunsTable } from '@/features/runs/runs-table'

export default function Runs() {
  const runs = useRuns()
  const items = runs.data ?? []
  const caption = runs.isSuccess && items.length > 0 ? `${items.length} ${items.length === 1 ? 'run' : 'runs'}, newest first` : undefined
  return (
    <Panel aria-label="Run history">
      <PanelHeader title="Run history" caption={caption} />
      <div className="mt-3 border-t border-edge">
        {runs.isPending && <RunsSkeleton />}
        {runs.isError && (
          <ErrorState message="Couldn't load run history. Check that the API is running." onRetry={() => void runs.refetch()} />
        )}
        {runs.isSuccess && items.length === 0 && (
          <EmptyState icon={History} className="py-16">
            No runs yet. Ask the copilot a question on the dashboard.
          </EmptyState>
        )}
        {runs.isSuccess && items.length > 0 && <RunsTable items={items} />}
      </div>
    </Panel>
  )
}
