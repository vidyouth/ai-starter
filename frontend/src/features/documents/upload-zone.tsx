import { useState, type RefObject } from 'react'
import { CircleAlert, FileUp, X } from 'lucide-react'
import type { UploadRejection } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { cn } from '@/lib/utils'
import { ACCEPT, MAX_FILES } from './logic'

const HINT = `Drop PDF, Markdown or text files here, up to ${MAX_FILES} files, 10 MB each.`

/** Dashed well that takes dropped or picked files; fills the panel when there are no documents. */
export function DropZone({
  inputRef,
  onFiles,
  uploading,
  progress,
  empty,
  noun = 'documents',
}: {
  inputRef: RefObject<HTMLInputElement | null>
  onFiles: (files: File[]) => void
  uploading: boolean
  progress: number
  empty: boolean
  /** Plural doc noun from the domain pack. */
  noun?: string
}) {
  const [over, setOver] = useState(false)
  const pct = Math.round(progress * 100)
  return (
    <div
      data-testid="drop-zone"
      onDragOver={(e) => {
        e.preventDefault()
        if (!uploading) setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        if (!uploading) onFiles(Array.from(e.dataTransfer.files))
      }}
      className={cn(
        'flex flex-col items-center justify-center gap-3 rounded-panel border border-dashed bg-well px-6 text-center shadow-well transition-colors duration-(--duration-state)',
        empty ? 'py-12' : 'py-5',
        over ? 'border-agent bg-agent-wash' : 'border-control',
      )}
    >
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={ACCEPT}
        className="sr-only"
        aria-label="Choose files to upload"
        tabIndex={-1}
        onChange={(e) => {
          onFiles(Array.from(e.target.files ?? []))
          e.target.value = ''
        }}
      />
      {uploading ? (
        <div className="w-full max-w-sm" role="status">
          <p className="mb-2 text-data text-ink-2">Uploading… {pct}%</p>
          <Progress value={pct} aria-label="Upload progress" className="h-1 bg-raised [&>div]:bg-agent" />
        </div>
      ) : (
        <>
          <FileUp className="size-5 text-ink-muted" strokeWidth={1.5} aria-hidden="true" />
          {empty && (
            <p className="max-w-[44ch] text-body text-ink-2">
              No {noun} yet. Upload one and the copilot can answer from it right away.
            </p>
          )}
          <p className={`max-w-[52ch] text-ink-muted ${empty ? 'text-caption' : 'text-data'}`}>{HINT}</p>
          {empty && (
            <Button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="h-8 rounded-control bg-agent px-3 text-data text-on-agent hover:bg-agent/90"
            >
              Upload {noun}
            </Button>
          )}
        </>
      )}
    </div>
  )
}

/** Per-file rejection reasons, in plain words, under the drop zone (DESIGN 3.3). */
export function Rejections({ items, onDismiss }: { items: UploadRejection[]; onDismiss: () => void }) {
  if (items.length === 0) return null
  return (
    <div
      role="alert"
      className="mt-3 flex items-start gap-3 rounded-control border border-danger/40 bg-danger/10 px-3 py-2"
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0 text-danger" strokeWidth={1.5} aria-hidden="true" />
      <ul className="min-w-0 flex-1 space-y-1">
        {items.map((r, i) => (
          <li key={`${r.filename}-${i}`} className="break-words text-data text-ink">
            {r.message}
          </li>
        ))}
      </ul>
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        onClick={onDismiss}
        aria-label="Dismiss upload messages"
        className="size-6 shrink-0 text-ink-2"
      >
        <X strokeWidth={1.5} />
      </Button>
    </div>
  )
}
