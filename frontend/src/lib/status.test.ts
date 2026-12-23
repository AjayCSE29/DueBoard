import { describe, expect, it } from 'vitest'

import { describeStatus } from './status'

describe('describeStatus', () => {
  it('returns human-readable labels and tones for known statuses', () => {
    expect(describeStatus('partially_paid')).toEqual({
      label: 'Partially paid',
      tone: 'info',
    })
    expect(describeStatus('confirmed')).toEqual({ label: 'Confirmed', tone: 'success' })
    expect(describeStatus('owner')).toEqual({ label: 'Owner', tone: 'success' })
  })

  it('normalizes unknown statuses into readable text with a neutral tone', () => {
    expect(describeStatus('unexpected_new_state')).toEqual({
      label: 'Unexpected New State',
      tone: 'neutral',
    })
    expect(describeStatus('')).toEqual({ label: '', tone: 'neutral' })
  })

  it('keeps status understandable without color', () => {
    for (const status of ['paid', 'rejected', 'needs_review']) {
      expect(describeStatus(status).label.length).toBeGreaterThan(0)
    }
  })
})
