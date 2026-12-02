import { FlaskConical } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { EmptyState, Panel, PanelHeader } from '@/components/shell/states'

/** TODO(stub): shaped empty state. Pass-rate comparison, metrics and case table arrive with the evals task. */
export default function Evals() {
  return (
    <Panel aria-label="Evals">
      <PanelHeader title="Evals" caption="No runs yet" />
      <EmptyState
        icon={FlaskConical}
        className="py-16"
        action={
          <Button disabled className="h-8 rounded-control px-3 text-data">
            Run evals
          </Button>
        }
      >
        No eval runs yet. Run the golden cases to score the agent.
      </EmptyState>
    </Panel>
  )
}
