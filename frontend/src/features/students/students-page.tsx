import { FeatureShell } from '../shared/feature-shell'

export function StudentsPage() {
  return (
    <FeatureShell
      eyebrow="Student records"
      title="Students"
      description="Maintain the student profiles and fee structures that the reconciliation workspace will rely on."
      backendDescription="Student CRUD endpoints are not implemented on the backend yet, so this screen does not show a student list or accept additions."
      planned={[
        'Searchable student list with active and archived states',
        'Student profile and contact details',
        'Recurring fee structure per student',
        'Archive and restore with audit history',
      ]}
    />
  )
}
