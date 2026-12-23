import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { useApi } from '../../app/api-context'
import { useAuth } from '../auth/auth-context'
import {
  createStudentInputSchema,
  studentListResponseSchema,
  studentSchema,
  updateStudentInputSchema,
  type CreateStudentInput,
  type Student,
  type StudentListParams,
  type StudentListResponse,
  type UpdateStudentInput,
} from './contracts'

export const studentKeys = {
  root: (workspaceId: string) => ['workspace', workspaceId, 'students'] as const,
  lists: (workspaceId: string) => [...studentKeys.root(workspaceId), 'list'] as const,
  list: (workspaceId: string, params: StudentListParams) =>
    [
      ...studentKeys.lists(workspaceId),
      params.search,
      params.status,
      params.page,
      params.pageSize,
    ] as const,
  detail: (workspaceId: string, studentId: string) =>
    [...studentKeys.root(workspaceId), 'detail', studentId] as const,
}

function listPath(workspaceId: string, params: StudentListParams): string {
  const query = new URLSearchParams({
    status: params.status,
    page: String(params.page),
    page_size: String(params.pageSize),
  })
  const search = params.search.trim()
  if (search) query.set('search', search)
  return `/api/v1/workspaces/${workspaceId}/students?${query.toString()}`
}

function useStudentsEnabled(workspaceId: string | null): boolean {
  const auth = useAuth()
  return workspaceId !== null && auth.mode !== 'demo'
}

export function useStudentsQuery(workspaceId: string | null, params: StudentListParams) {
  const api = useApi()
  const enabled = useStudentsEnabled(workspaceId)
  return useQuery<StudentListResponse>({
    queryKey: studentKeys.list(workspaceId ?? 'none', params),
    queryFn: () => {
      if (!workspaceId) throw new Error('A workspace is required.')
      return api.request(listPath(workspaceId, params), studentListResponseSchema)
    },
    enabled,
  })
}

export function useStudentQuery(
  workspaceId: string | null,
  studentId: string | null,
  enabled = true,
) {
  const api = useApi()
  const demoDisabled = useAuth().mode === 'demo'
  return useQuery<Student>({
    queryKey: studentKeys.detail(workspaceId ?? 'none', studentId ?? 'none'),
    queryFn: () => {
      if (!workspaceId || !studentId) throw new Error('A workspace and student are required.')
      return api.request(`/api/v1/workspaces/${workspaceId}/students/${studentId}`, studentSchema)
    },
    enabled: enabled && workspaceId !== null && studentId !== null && !demoDisabled,
  })
}

export function useCreateStudentMutation(workspaceId: string | null) {
  const api = useApi()
  const auth = useAuth()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateStudentInput) => {
      if (!workspaceId) throw new Error('A workspace is required.')
      if (auth.mode === 'demo') {
        throw new Error('Student management is not available in demo mode.')
      }
      const parsed = createStudentInputSchema.parse(input)
      return api.request(`/api/v1/workspaces/${workspaceId}/students`, studentSchema, {
        method: 'POST',
        body: parsed,
      })
    },
    onSuccess: (student) => {
      if (!workspaceId) return
      queryClient.setQueryData(studentKeys.detail(workspaceId, student.id), student)
      void queryClient.invalidateQueries({ queryKey: studentKeys.lists(workspaceId) })
    },
  })
}

function useUpdateLikeMutation<TInput>(
  workspaceId: string | null,
  mutationFn: (input: TInput) => Promise<Student>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: (student) => {
      if (!workspaceId) return
      queryClient.setQueryData(studentKeys.detail(workspaceId, student.id), student)
      void queryClient.invalidateQueries({ queryKey: studentKeys.lists(workspaceId) })
    },
  })
}

export function useUpdateStudentMutation(workspaceId: string | null) {
  const api = useApi()
  const auth = useAuth()
  return useUpdateLikeMutation(
    workspaceId,
    (input: { studentId: string; patch: UpdateStudentInput }) => {
      if (!workspaceId) throw new Error('A workspace is required.')
      if (auth.mode === 'demo') {
        throw new Error('Student management is not available in demo mode.')
      }
      const patch = updateStudentInputSchema.parse(input.patch)
      return api.request(
        `/api/v1/workspaces/${workspaceId}/students/${input.studentId}`,
        studentSchema,
        { method: 'PATCH', body: patch },
      )
    },
  )
}

export function useArchiveStudentMutation(workspaceId: string | null) {
  const api = useApi()
  const auth = useAuth()
  return useUpdateLikeMutation(workspaceId, (studentId: string) => {
    if (!workspaceId) throw new Error('A workspace is required.')
    if (auth.mode === 'demo') {
      throw new Error('Student management is not available in demo mode.')
    }
    return api.request(
      `/api/v1/workspaces/${workspaceId}/students/${studentId}/archive`,
      studentSchema,
      { method: 'POST' },
    )
  })
}

export function useRestoreStudentMutation(workspaceId: string | null) {
  const api = useApi()
  const auth = useAuth()
  return useUpdateLikeMutation(workspaceId, (studentId: string) => {
    if (!workspaceId) throw new Error('A workspace is required.')
    if (auth.mode === 'demo') {
      throw new Error('Student management is not available in demo mode.')
    }
    return api.request(
      `/api/v1/workspaces/${workspaceId}/students/${studentId}/restore`,
      studentSchema,
      { method: 'POST' },
    )
  })
}
