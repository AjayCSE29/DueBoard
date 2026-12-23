import type { ReactNode } from 'react'

import { ErrorState } from '../components/states'
import { PageSkeleton } from '../components/ui/skeleton'
import { NoWorkspaceState } from '../features/workspaces/no-workspace-state'
import { userFacingError } from '../lib/api-client'
import { useWorkspace } from './workspace-context'

export function WorkspaceBoundary({ children }: { children: ReactNode }) {
  const { isLoading, error, workspaces, refetch } = useWorkspace()

  if (isLoading) return <PageSkeleton />
  if (error) {
    return (
      <ErrorState
        title="Could not load workspace"
        message={userFacingError(error)}
        onRetry={refetch}
      />
    )
  }
  if (workspaces.length === 0) return <NoWorkspaceState />
  return <>{children}</>
}
