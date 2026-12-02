import type { ReactNode } from 'react'
import { CircleAlert, type LucideIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

/** Skeletons are `raised` blocks without shimmer (DESIGN 3). */
export function Bone({ className }: { className?: string }) {
  return <Skeleton className={cn('animate-none rounded-chip bg-raised', className)} />
}

export function Panel({ className, ...props }: React.ComponentProps<'section'>) {
  return (
    <section
      className={cn('rounded-panel border border-edge bg-panel', className)}
      {...props}
    />
  )
}

export function PanelHeader({ title, caption, action }: { title: string; caption?: string; action?: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 px-4 pt-4">
      <h2 className="text-title text-ink">{title}</h2>
      {action ?? (caption ? <span className="text-caption text-ink-muted">{caption}</span> : null)}
    </div>
  )
}

export function EmptyState({
  icon: Icon,
  children,
  action,
  className,
}: {
  icon: LucideIcon
  children: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex flex-col items-center gap-3 px-6 py-8 text-center', className)}>
      <Icon className="size-5 text-ink-muted" strokeWidth={1.5} aria-hidden="true" />
      <p className="max-w-[44ch] text-body text-ink-2">{children}</p>
      {action}
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
  className,
}: {
  message: string
  onRetry?: () => void
  className?: string
}) {
  return (
    <div role="alert" className={cn('flex flex-wrap items-center gap-3 px-4 py-4', className)}>
      <CircleAlert className="size-4 shrink-0 text-danger" strokeWidth={1.5} aria-hidden="true" />
      <p className="min-w-0 flex-1 text-data text-danger">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry} className="rounded-control border-control">
          Retry
        </Button>
      )}
    </div>
  )
}
