import { FileUp } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { EmptyState, Panel, PanelHeader } from '@/components/shell/states'

/** TODO(stub): shaped empty state. Upload, table and chunk viewer arrive with the documents task. */
export default function Documents() {
  return (
    <Panel aria-label="Documents">
      <PanelHeader
        title="Documents"
        action={
          <Button disabled className="h-8 rounded-control px-3 text-data">
            Upload manuals
          </Button>
        }
      />
      <div className="p-4">
        <div className="rounded-panel border border-dashed border-control bg-well shadow-well">
          <EmptyState icon={FileUp} className="py-12">
            No manuals yet. Upload one and the copilot can answer from it right away.
          </EmptyState>
        </div>
        <p className="mt-3 text-caption text-ink-muted">PDF, Markdown or text files, up to 5 files, 10 MB each.</p>
      </div>
    </Panel>
  )
}
