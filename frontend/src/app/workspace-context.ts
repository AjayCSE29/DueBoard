import { createContext, useContext } from 'react'

import type {
  WorkspaceDetail,
  WorkspaceRole,
  WorkspaceSummary,
} from '../features/workspaces/contracts'

export interface WorkspaceContextValue {
  selectedWorkspaceId: string | null
  selectedWorkspace: WorkspaceSummary | null
  detail: WorkspaceDetail | null
  role: WorkspaceRole | null
  workspaces: WorkspaceSummary[]
  isLoading: boolean
  error: unknown
  setSelectedWorkspaceId: (workspaceId: string | null) => void
  refetch: () => void
}

export const WorkspaceContext = createContext<WorkspaceContextValue | undefined>(undefined)

export function useWorkspace(): WorkspaceContextValue {
  const context = useContext(WorkspaceContext)
  if (!context) throw new Error('useWorkspace must be used within WorkspaceProvider')
  return context
}
