import { FlaskConical, RotateCcw, X } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { Button } from '../../components/ui/button'
import { useToast } from '../../components/ui/toast-context'
import { useAuth } from '../auth/auth-context'
import { userFacingError } from '../../lib/api-client'
import { formatDateTime, minutesUntil } from '../../lib/format'

export function DemoBanner() {
  const auth = useAuth()
  const navigate = useNavigate()
  const { showToast } = useToast()
  const [exiting, setExiting] = useState(false)
  const [resetting, setResetting] = useState(false)

  if (!auth.demo) return null

  const remaining = minutesUntil(auth.demo.expiresAt)

  const exitDemo = async () => {
    setExiting(true)
    try {
      const result = await auth.exitDemo()
      showToast({
        title: 'Left the synthetic demo',
        description: result.confirmed
          ? 'The demo session was revoked.'
          : 'The local token was cleared, but server-side revocation could not be confirmed.',
        variant: result.confirmed ? 'success' : 'error',
      })
      void navigate('/sign-in', { replace: true })
    } finally {
      setExiting(false)
    }
  }

  const resetDemo = async () => {
    setResetting(true)
    try {
      await auth.resetDemo()
      showToast({
        title: 'Demo session reset',
        description: 'A fresh isolated synthetic workspace is ready.',
        variant: 'success',
      })
    } catch (error) {
      showToast({
        title: 'Could not reset the demo',
        description: userFacingError(error),
        variant: 'error',
      })
    } finally {
      setResetting(false)
    }
  }

  return (
    <section
      aria-label="Synthetic demo session"
      className="border-b border-amber-300 bg-amber-50 px-4 py-3 text-amber-950 sm:px-6 lg:px-8"
    >
      <div className="mx-auto flex max-w-[1180px] flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 items-start gap-2.5">
          <FlaskConical aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-semibold">Synthetic demo — not real data</p>
            <p className="text-xs leading-5 text-amber-900">
              All records are fictional. Session expires {formatDateTime(auth.demo.expiresAt)}
              {remaining > 0 ? ` (about ${remaining} min remaining)` : ' (expired)'}. Business-data
              APIs are not available in this phase.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 sm:justify-end">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => void resetDemo()}
            loading={resetting}
          >
            <RotateCcw aria-hidden="true" className="size-4" />
            Reset demo
          </Button>
          <Button size="sm" variant="secondary" onClick={() => void exitDemo()} loading={exiting}>
            <X aria-hidden="true" className="size-4" />
            Exit demo
          </Button>
        </div>
      </div>
    </section>
  )
}
