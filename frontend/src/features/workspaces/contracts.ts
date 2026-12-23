import { z } from 'zod'

export const workspaceRoleSchema = z.enum(['owner', 'admin', 'tutor', 'viewer'])

export const meSchema = z.object({
  user_id: z.string().uuid(),
})

export const workspaceSummarySchema = z.object({
  id: z.string().uuid(),
  name: z.string(),
  role: workspaceRoleSchema,
  timezone: z.string(),
  currency: z.string(),
  is_demo: z.boolean(),
})

export const workspaceDetailSchema = workspaceSummarySchema.extend({
  created_at: z.string(),
})

export const workspaceListSchema = z.object({
  workspaces: z.array(workspaceSummarySchema),
})

export const workspaceMemberSchema = z.object({
  id: z.string().uuid(),
  user_id: z.string().uuid(),
  role: workspaceRoleSchema,
  created_at: z.string(),
})

export const workspaceMemberListSchema = z.object({
  members: z.array(workspaceMemberSchema),
})

export const createWorkspaceInputSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, 'Workspace name is required.')
    .max(120, 'Use 120 characters or fewer.'),
  timezone: z.string().min(1, 'Timezone is required.'),
})

export const addMemberInputSchema = z.object({
  user_id: z.string().uuid('Enter an existing user UUID.'),
  role: workspaceRoleSchema,
})

export const updateMemberInputSchema = z.object({
  role: workspaceRoleSchema,
})

export type WorkspaceRole = z.infer<typeof workspaceRoleSchema>
export type Me = z.infer<typeof meSchema>
export type WorkspaceSummary = z.infer<typeof workspaceSummarySchema>
export type WorkspaceDetail = z.infer<typeof workspaceDetailSchema>
export type WorkspaceMember = z.infer<typeof workspaceMemberSchema>
export type CreateWorkspaceInput = z.infer<typeof createWorkspaceInputSchema>
export type AddMemberInput = z.infer<typeof addMemberInputSchema>
