import { FeatureShell } from '../shared/feature-shell'

export function ReportsPage() {
  return (
    <FeatureShell
      eyebrow="Reporting"
      title="Reports"
      description="Understand collection, outstanding balances and aging from server-derived financial data."
      backendDescription="Reporting endpoints are not implemented yet. This screen intentionally shows no charts or totals that are not returned by a real workspace-scoped API."
      planned={[
        'Collection trend and outstanding aging',
        'Per-student confirmed payment history',
        'Audit-informed reconciliation outcomes',
        'CSV export with formula-injection protection',
      ]}
    />
  )
}
