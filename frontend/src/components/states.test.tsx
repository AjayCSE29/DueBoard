import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { EmptyState, ErrorState } from './states'
import { PageSkeleton } from './ui/skeleton'

describe('shared view states', () => {
  it('renders an empty state with an explanation', () => {
    render(
      <EmptyState title="No students yet" description="Add a student when the API is ready." />,
    )
    expect(screen.getByRole('heading', { name: 'No students yet' })).toBeVisible()
    expect(screen.getByText('Add a student when the API is ready.')).toBeVisible()
  })

  it('renders an error state and invokes retry', async () => {
    const user = userEvent.setup()
    const onRetry = vi.fn()
    render(<ErrorState message="Try again later." onRetry={onRetry} />)
    expect(screen.getByText('Try again later.')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })

  it('exposes a loading status for skeletons', () => {
    render(<PageSkeleton />)
    expect(screen.getByRole('status', { name: 'Loading page' })).toBeInTheDocument()
  })
})
