import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { useApi } from '../../app/api-context'
import {
  addMemberInputSchema,
  meSchema,
  updateMemberInputSchema,
  workspaceDetailSchema,
  workspaceListSchema,
  workspaceMemberListSchema,
  workspaceMemberSchema,
  type AddMemberInput,
  type CreateWorkspaceInput,
  type WorkspaceMember,
} from './contracts'

export const workspaceKeys = {
  me: ['me'] as const,
  workspaces: ['workspaces'] as const,
  workspace: (workspaceId: string) => ['workspace', workspaceId] as const,
  members: (workspaceId: string) => ['workspace', workspaceId, 'members'] as const,
}

export function useMeQuery() {
  const api = useApi()
  return useQuery({
    queryKey: workspaceKeys.me,
    queryFn: () => api.request('/api/v1/me', meSchema),
  })
}

export function useWorkspacesQuery() {
  const api = useApi()
  return useQuery({
    queryKey: workspaceKeys.workspaces,
    queryFn: () => api.request('/api/v1/me/workspaces', workspaceListSchema),
  })
}

export function useWorkspaceQuery(workspaceId: string | null) {
  const api = useApi()
  return useQuery({
    queryKey: workspaceKeys.workspace(workspaceId ?? 'none'),
    queryFn: () => {
      if (!workspaceId) throw new Error('A workspace is required.')
      return api.request(`/api/v1/workspaces/${workspaceId}`, workspaceDetailSchema)
    },
    enabled: workspaceId !== null,
  })
}

export function useMembersQuery(workspaceId: string | null, enabled: boolean) {
  const api = useApi()
  return useQuery({
    queryKey: workspaceKeys.members(workspaceId ?? 'none'),
    queryFn: () => {
      if (!workspaceId) throw new Error('A workspace is required.')
      return api.request(`/api/v1/workspaces/${workspaceId}/members`, workspaceMemberListSchema)
    },
    enabled: enabled && workspaceId !== null,
  })
}

export function useCreateWorkspaceMutation() {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateWorkspaceInput) =>
      api.request('/api/v1/workspaces', workspaceDetailSchema, {
        method: 'POST',
        body: input,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.workspaces })
    },
  })
}

export function useAddMemberMutation(workspaceId: string) {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: AddMemberInput) => {
      const parsed = addMemberInputSchema.parse(input)
      return api.request(`/api/v1/workspaces/${workspaceId}/members`, workspaceMemberSchema, {
        method: 'POST',
        body: parsed,
      })
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.members(workspaceId) })
    },
  })
}

export function useUpdateMemberMutation(workspaceId: string) {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: { memberId: string; role: WorkspaceMember['role'] }) => {
      const parsed = updateMemberInputSchema.parse({ role: input.role })
      return api.request(
        `/api/v1/workspaces/${workspaceId}/members/${input.memberId}`,
        workspaceMemberSchema,
        { method: 'PATCH', body: parsed },
      )
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.members(workspaceId) })
    },
  })
}

export function useRemoveMemberMutation(workspaceId: string) {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (memberId: string) =>
      api.requestVoid(`/api/v1/workspaces/${workspaceId}/members/${memberId}`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.members(workspaceId) })
    },
  })
}
