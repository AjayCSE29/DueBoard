import { describe, expect, it } from 'vitest'

import { can, capabilitiesFor } from './permissions'

describe('frontend capability mirror', () => {
  it('grants owner all capabilities', () => {
    expect(capabilitiesFor('owner').size).toBe(11)
    expect(can('owner', 'manage_workspace')).toBe(true)
    expect(can('owner', 'manage_members')).toBe(true)
    expect(can('owner', 'manage_ai')).toBe(true)
  })

  it('keeps admin read-only for settings and membership', () => {
    expect(can('admin', 'manage_students')).toBe(true)
    expect(can('admin', 'manage_reminders')).toBe(true)
    expect(can('admin', 'view_members')).toBe(true)
    expect(can('admin', 'view_audit')).toBe(true)
    expect(can('admin', 'manage_workspace')).toBe(false)
    expect(can('admin', 'manage_members')).toBe(false)
    expect(can('admin', 'manage_ai')).toBe(false)
  })

  it('gives tutor business access without member or audit access', () => {
    expect(can('tutor', 'manage_imports')).toBe(true)
    expect(can('tutor', 'manage_reconciliation')).toBe(true)
    expect(can('tutor', 'view_members')).toBe(false)
    expect(can('tutor', 'view_audit')).toBe(false)
    expect(can('tutor', 'manage_members')).toBe(false)
  })

  it('makes viewer read-only', () => {
    expect(can('viewer', 'view_workspace')).toBe(true)
    expect(can('viewer', 'view_audit')).toBe(true)
    expect(can('viewer', 'manage_students')).toBe(false)
    expect(can('viewer', 'view_members')).toBe(false)
  })
})
