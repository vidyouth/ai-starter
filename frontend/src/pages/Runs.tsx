import { History } from 'lucide-react'
import { EmptyState, Panel, PanelHeader } from '@/components/shell/states'

/** TODO(stub): shaped empty state. The RunSummary table arrives with the run history task. */
export default function Runs() {
  return (
    <Panel aria-label="Run history">
      <PanelHeader title="Run history" caption="No runs yet" />
      <EmptyState icon={History} className="py-16">
        No runs yet. Ask the copilot a question on the dashboard.
      </EmptyState>
    </Panel>
  )
}
