import { useRef, useState } from 'react'
import { useDeleteDocument, useDocuments, useDomain, useUploadDocuments } from '@/api/hooks'
import { ApiException } from '@/api/client'
import type { DocumentOut, UploadRejection } from '@/api/types'
import { ErrorState, Panel, PanelHeader } from '@/components/shell/states'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { ChunkSheet } from '@/features/documents/chunk-sheet'
import { DocumentsSkeleton, DocumentsTable } from '@/features/documents/documents-table'
import { docNoun, precheck, rejectionMessage } from '@/features/documents/logic'
import { DropZone, Rejections } from '@/features/documents/upload-zone'

export default function Documents() {
  const docs = useDocuments()
  const noun = docNoun(useDomain().data?.vocabulary)
  const inputRef = useRef<HTMLInputElement>(null)
  const [progress, setProgress] = useState(0)
  const [rejections, setRejections] = useState<UploadRejection[]>([])
  const [openId, setOpenId] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<DocumentOut | null>(null)
  const upload = useUploadDocuments(setProgress)
  const remove = useDeleteDocument()

  const items = docs.data?.items ?? []
  const openDoc = items.find((d) => d.id === openId) ?? null
  const showEmpty = docs.isSuccess && items.length === 0

  function onFiles(files: File[]) {
    if (files.length === 0) return
    const { ok, rejected } = precheck(files)
    setRejections(rejected)
    if (ok.length === 0) return
    setProgress(0)
    upload.mutate(ok, {
      onSuccess: (res) => setRejections([...rejected, ...res.rejected.map((r) => ({
        ...r,
        message: rejectionMessage(r.filename, r.code, r.message),
      }))]),
      onError: (err) => {
        const code = err instanceof ApiException ? err.code : 'internal_error'
        const message = err instanceof Error ? err.message : 'Upload failed.'
        const only = ok.length === 1 ? ok[0].name : null
        setRejections([
          ...rejected,
          {
            filename: only ?? '',
            code,
            message: only ? rejectionMessage(only, code, message) : message,
          },
        ])
      },
    })
  }

  function confirmDelete() {
    if (!pendingDelete) return
    const id = pendingDelete.id
    remove.mutate(id, {
      onSuccess: () => {
        if (openId === id) setOpenId(null)
        setPendingDelete(null)
      },
    })
  }

  return (
    <>
      <Panel aria-label="Documents">
        <PanelHeader
          title="Documents"
          action={
            <Button
              type="button"
              disabled={upload.isPending}
              onClick={() => inputRef.current?.click()}
              className="h-8 rounded-control bg-agent px-3 text-data text-on-agent hover:bg-agent/90"
            >
              Upload {noun}
            </Button>
          }
        />
        <div className="p-4">
          <DropZone
            inputRef={inputRef}
            onFiles={onFiles}
            uploading={upload.isPending}
            progress={progress}
            empty={showEmpty}
            noun={noun}
          />
          <Rejections items={rejections} onDismiss={() => setRejections([])} />
        </div>
        <div className="border-t border-edge">
          {docs.isPending && <DocumentsSkeleton />}
          {docs.isError && (
            <ErrorState
              message="Couldn't load documents. Check that the API is running."
              onRetry={() => void docs.refetch()}
            />
          )}
          {docs.isSuccess && items.length > 0 && (
            <DocumentsTable items={items} onOpen={(d) => setOpenId(d.id)} onDelete={(d) => { remove.reset(); setPendingDelete(d) }} />
          )}
        </div>
      </Panel>

      <ChunkSheet doc={openDoc} onClose={() => setOpenId(null)} />

      <AlertDialog open={pendingDelete !== null} onOpenChange={(o) => !o && !remove.isPending && setPendingDelete(null)}>
        <AlertDialogContent className="rounded-dialog border-edge bg-raised">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-title text-ink">Delete {pendingDelete?.title}?</AlertDialogTitle>
            <AlertDialogDescription className="text-data text-ink-2">
              This removes the document and its chunks. The copilot can no longer cite it. Past answers keep their saved citations.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {remove.isError && (
            <p role="alert" className="text-data text-danger">
              Couldn&apos;t delete: {remove.error.message}
            </p>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={remove.isPending} className="rounded-control border-control">
              Cancel
            </AlertDialogCancel>
            <Button
              type="button"
              variant="destructive"
              disabled={remove.isPending}
              onClick={confirmDelete}
              className="rounded-control"
            >
              {remove.isPending ? 'Deleting…' : 'Delete document'}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
