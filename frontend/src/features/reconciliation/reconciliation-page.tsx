import { FeatureShell } from '../shared/feature-shell'

export function ReconciliationPage() {
  return (
    <FeatureShell
      eyebrow="Statement review"
      title="Reconciliation"
      description="Review imported bank or UPI evidence, inspect suggested fee matches, and confirm or reject each match yourself."
      backendDescription="Statement import, candidate generation and confirmation endpoints are not implemented yet. No suggested or confirmed payments are simulated on this screen."
      planned={[
        'Statement upload with validation and duplicate detection',
        'Unmatched and needs-review queues',
        'Evidence and transparent candidate scoring',
        'Human confirmation or rejection with an audit trail',
      ]}
    />
  )
}
