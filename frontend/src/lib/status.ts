export type StatusTone = 'success' | 'warning' | 'danger' | 'info' | 'neutral'

export interface StatusDescriptor {
  label: string
  tone: StatusTone
}

const KNOWN_STATUSES: Record<string, StatusDescriptor> = {
  active: { label: 'Active', tone: 'success' },
  archived: { label: 'Archived', tone: 'neutral' },
  pending: { label: 'Pending', tone: 'warning' },
  partially_paid: { label: 'Partially paid', tone: 'info' },
  paid: { label: 'Paid', tone: 'success' },
  overdue: { label: 'Overdue', tone: 'danger' },
  waived: { label: 'Waived', tone: 'neutral' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
  unmatched: { label: 'Unmatched', tone: 'warning' },
  candidate_found: { label: 'Candidate found', tone: 'info' },
  needs_review: { label: 'Needs review', tone: 'warning' },
  confirmed: { label: 'Confirmed', tone: 'success' },
  rejected: { label: 'Rejected', tone: 'danger' },
  duplicate_or_already_allocated: { label: 'Already allocated', tone: 'neutral' },
  suggested: { label: 'Suggested', tone: 'info' },
  superseded: { label: 'Superseded', tone: 'neutral' },
  posted: { label: 'Posted', tone: 'success' },
  reversed: { label: 'Reversed', tone: 'danger' },
  issued: { label: 'Issued', tone: 'success' },
  voided: { label: 'Voided', tone: 'neutral' },
  drafted: { label: 'Drafted', tone: 'neutral' },
  link_opened: { label: 'Link opened', tone: 'info' },
  marked_sent_by_user: { label: 'Marked sent by user', tone: 'neutral' },
  uploaded: { label: 'Uploaded', tone: 'info' },
  previewed: { label: 'Previewed', tone: 'info' },
  committed: { label: 'Committed', tone: 'success' },
  failed: { label: 'Failed', tone: 'danger' },
  owner: { label: 'Owner', tone: 'success' },
  admin: { label: 'Admin', tone: 'info' },
  tutor: { label: 'Tutor', tone: 'neutral' },
  viewer: { label: 'Viewer', tone: 'neutral' },
}

export function describeStatus(value: string): StatusDescriptor {
  const normalized = value.trim().toLowerCase()
  const known = KNOWN_STATUSES[normalized]
  if (known) return known
  return {
    label: value
      .replace(/[_-]+/g, ' ')
      .trim()
      .replace(/\b\w/g, (letter) => letter.toUpperCase()),
    tone: 'neutral',
  }
}
