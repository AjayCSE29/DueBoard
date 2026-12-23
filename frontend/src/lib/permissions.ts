export type WorkspaceRole = 'owner' | 'admin' | 'tutor' | 'viewer'

export type Capability =
  | 'view_workspace'
  | 'manage_workspace'
  | 'manage_members'
  | 'view_members'
  | 'manage_students'
  | 'manage_fees'
  | 'manage_imports'
  | 'manage_reconciliation'
  | 'manage_reminders'
  | 'view_audit'
  | 'manage_ai'

const BUSINESS: readonly Capability[] = [
  'manage_students',
  'manage_fees',
  'manage_imports',
  'manage_reconciliation',
  'manage_reminders',
]

const ROLE_CAPABILITIES: Record<WorkspaceRole, ReadonlySet<Capability>> = {
  owner: new Set<Capability>([
    'view_workspace',
    'manage_workspace',
    'manage_members',
    'view_members',
    'view_audit',
    'manage_ai',
    ...BUSINESS,
  ]),
  admin: new Set<Capability>(['view_workspace', 'view_members', 'view_audit', ...BUSINESS]),
  tutor: new Set<Capability>(['view_workspace', ...BUSINESS]),
  viewer: new Set<Capability>(['view_workspace', 'view_audit']),
}

export function capabilitiesFor(role: WorkspaceRole): ReadonlySet<Capability> {
  return ROLE_CAPABILITIES[role]
}

export function can(role: WorkspaceRole, capability: Capability): boolean {
  return ROLE_CAPABILITIES[role].has(capability)
}

export const ROLE_LABELS: Record<WorkspaceRole, string> = {
  owner: 'Owner',
  admin: 'Admin',
  tutor: 'Tutor',
  viewer: 'Viewer',
}
