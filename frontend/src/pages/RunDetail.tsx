import { useParams } from 'react-router-dom'
import { ApiException } from '@/api/client'
import { useRun } from '@/api/hooks'
import { ErrorState, Panel } from '@/components/shell/states'
import { BackToHistory, RunDetailSkeleton, RunDetailView, RunNotFound } from '@/features/runs/run-detail'

export default function RunDetailPage() {
  const { id } = useParams<{ id: string }>()
  const run = useRun(id)
  const notFound = run.error instanceof ApiException && run.error.status === 404
  return (
    <div className="grid min-w-0 gap-4">
      <BackToHistory />
      {run.isPending && <RunDetailSkeleton />}
      {notFound && <RunNotFound />}
      {run.isError && !notFound && (
        <Panel aria-label="Run error">
          <ErrorState message="Couldn't load this run. Check that the API is running." onRetry={() => void run.refetch()} />
        </Panel>
      )}
      {run.isSuccess && <RunDetailView run={run.data} />}
    </div>
  )
}
