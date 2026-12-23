import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import { useMeQuery, useWorkspaceQuery, useWorkspacesQuery } from '../features/workspaces/queries'
import { WorkspaceContext, type WorkspaceContextValue } from './workspace-context'

const STORAGE_KEY = 'dueboard.selectedWorkspaceId'
const EMPTY_WORKSPACES: never[] = []

function readStoredWorkspace(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [storedWorkspaceId, setStoredWorkspaceId] = useState<string | null>(readStoredWorkspace)
  const meQuery = useMeQuery()
  const workspacesQuery = useWorkspacesQuery()
  const workspaces = useMemo(
    () => workspacesQuery.data?.workspaces ?? EMPTY_WORKSPACES,
    [workspacesQuery.data],
  )
  const selectedWorkspaceId = workspaces.some((workspace) => workspace.id === storedWorkspaceId)
    ? storedWorkspaceId
    : (workspaces[0]?.id ?? null)
  const workspaceQuery = useWorkspaceQuery(selectedWorkspaceId)

  const setSelectedWorkspaceId = useCallback((workspaceId: string | null) => {
    setStoredWorkspaceId(workspaceId)
    try {
      if (workspaceId) window.localStorage.setItem(STORAGE_KEY, workspaceId)
      else window.localStorage.removeItem(STORAGE_KEY)
    } catch {
      // Storage can be unavailable in private browsing; selection still works in memory.
    }
  }, [])

  useEffect(() => {
    try {
      if (selectedWorkspaceId) window.localStorage.setItem(STORAGE_KEY, selectedWorkspaceId)
      else window.localStorage.removeItem(STORAGE_KEY)
    } catch {
      // Ignore unavailable storage.
    }
  }, [selectedWorkspaceId])

  const selectedWorkspace =
    workspaces.find((workspace) => workspace.id === selectedWorkspaceId) ?? null
  const detail = workspaceQuery.data ?? null
  const role = detail?.role ?? selectedWorkspace?.role ?? null
  const isLoading = meQuery.isLoading || workspacesQuery.isLoading
  const error = meQuery.error ?? workspacesQuery.error ?? workspaceQuery.error ?? null

  const refetchMe = meQuery.refetch
  const refetchWorkspaces = workspacesQuery.refetch
  const refetchWorkspace = workspaceQuery.refetch
  const refetch = useCallback(() => {
    void refetchMe()
    void refetchWorkspaces()
    if (selectedWorkspaceId) void refetchWorkspace()
  }, [refetchMe, refetchWorkspace, refetchWorkspaces, selectedWorkspaceId])

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      selectedWorkspaceId,
      selectedWorkspace,
      detail,
      role,
      workspaces,
      isLoading,
      error,
      setSelectedWorkspaceId,
      refetch,
    }),
    [
      detail,
      error,
      isLoading,
      refetch,
      role,
      selectedWorkspace,
      selectedWorkspaceId,
      setSelectedWorkspaceId,
      workspaces,
    ],
  )

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>
}

export function DemoWorkspaceProvider({ children }: { children: ReactNode }) {
  const value = useMemo<WorkspaceContextValue>(
    () => ({
      selectedWorkspaceId: null,
      selectedWorkspace: null,
      detail: null,
      role: null,
      workspaces: [],
      isLoading: false,
      error: null,
      setSelectedWorkspaceId: () => undefined,
      refetch: () => undefined,
    }),
    [],
  )
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>
}
