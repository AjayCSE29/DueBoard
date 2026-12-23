import { FeatureShell } from '../shared/feature-shell'

export function FeeLedgerPage() {
  return (
    <FeatureShell
      eyebrow="Fee operations"
      title="Fee Ledger"
      description="A dense, auditable view of what is due, what has been confirmed, and what remains outstanding."
      backendDescription="Fee-structure and fee-obligation endpoints are not implemented yet. No balances or payment statuses are fabricated here."
      planned={[
        'Obligations by period, due date and lifecycle state',
        'Derived pending, partially paid and paid settlement from posted allocations',
        'Outstanding and overdue totals supplied by the server',
        'Waiver and cancellation history with audit records',
      ]}
    />
  )
}
