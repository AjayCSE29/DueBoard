import { FeatureShell } from '../shared/feature-shell'

export function RemindersPage() {
  return (
    <FeatureShell
      eyebrow="Follow-up"
      title="Reminders"
      description="Prepare concise follow-ups for outstanding fees without claiming a message was delivered."
      backendDescription="Reminder draft and outcome endpoints are not implemented yet. No message is sent and no delivery status is shown."
      planned={[
        'Outstanding-fee reminder drafts using approved fields',
        'Prefilled WhatsApp links opened by the tutor',
        'Explicit link-opened and marked-sent-by-user states',
        'No delivery claim without a verified provider',
      ]}
    />
  )
}
