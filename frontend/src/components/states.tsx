import { AlertTriangle, Construction, Inbox, RefreshCw } from 'lucide-react'
import type { ReactNode } from 'react'

import { Button } from './ui/button'

export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string
  description: string
  action?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 border border-dashed border-neutral-300 bg-white px-6 py-12 text-center">
      <div className="text-neutral-400">
        {icon ?? <Inbox aria-hidden="true" className="size-7" />}
      </div>
      <div className="max-w-md space-y-1">
        <h2 className="text-base font-semibold text-[#333333]">{title}</h2>
        <p className="text-sm leading-6 text-neutral-600">{description}</p>
      </div>
      {action}
    </div>
  )
}

export function ErrorState({
  title = 'Something went wrong',
  message,
  onRetry,
}: {
  title?: string
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 border border-red-200 bg-red-50 px-6 py-10 text-center">
      <AlertTriangle aria-hidden="true" className="size-7 text-red-700" />
      <div className="max-w-md space-y-1">
        <h2 className="text-base font-semibold text-red-900">{title}</h2>
        <p className="text-sm leading-6 text-red-800">{message}</p>
      </div>
      {onRetry ? (
        <Button variant="secondary" onClick={onRetry}>
          <RefreshCw aria-hidden="true" className="size-4" />
          Try again
        </Button>
      ) : null}
    </div>
  )
}

export function BackendPendingState({ area, description }: { area: string; description: string }) {
  return (
    <div className="border border-neutral-200 bg-white p-6 sm:p-8">
      <div className="flex items-start gap-4">
        <div className="rounded-md border border-amber-200 bg-amber-50 p-2 text-amber-700">
          <Construction aria-hidden="true" className="size-5" />
        </div>
        <div className="space-y-2">
          <h2 className="text-base font-semibold text-[#333333]">
            {area} is not connected to the backend yet
          </h2>
          <p className="max-w-2xl text-sm leading-6 text-neutral-600">{description}</p>
          <p className="text-xs font-medium tracking-wide text-neutral-500 uppercase">
            No sample financial data is shown here
          </p>
        </div>
      </div>
    </div>
  )
}
