import { Spinner } from '../components/ui/spinner'

export function LoadingPage({ label = 'Loading DueBoard' }: { label?: string }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#FAFAF5] px-6">
      <div className="flex items-center gap-3 text-sm text-neutral-600">
        <Spinner />
        <span>{label}</span>
      </div>
    </div>
  )
}
