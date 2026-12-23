import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { Button } from './button'
import { Dialog } from './dialog'
import { StatusBadge } from './badge'

describe('design-system components', () => {
  it('shows a loading button as busy and disabled', () => {
    render(<Button loading>Save</Button>)
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save' })).toHaveAttribute('aria-busy', 'true')
  })

  it('renders status text in addition to color', () => {
    render(<StatusBadge status="needs_review" />)
    expect(screen.getByText('Needs review')).toBeVisible()
  })

  it('opens and closes a dialog with the close control', async () => {
    const user = userEvent.setup()
    const onClose = vi.fn()
    render(
      <Dialog open onClose={onClose} title="Confirm action">
        Dialog content
      </Dialog>,
    )
    expect(screen.getByRole('dialog')).toHaveAccessibleName('Confirm action')
    await user.click(screen.getByRole('button', { name: 'Close dialog' }))
    expect(onClose).toHaveBeenCalledOnce()
  })
})
