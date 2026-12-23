import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { DesktopSidebar, MobileBottomNavigation } from '../../app/app-shell'
import { fakeAuth, fakeWorkspace, withContexts } from '../../test/test-contexts'

function renderDesktop(path = '/overview') {
  return render(
    withContexts({
      children: (
        <MemoryRouter initialEntries={[path]}>
          <DesktopSidebar />
        </MemoryRouter>
      ),
    }),
  )
}

describe('application navigation', () => {
  it('renders the exact desktop destinations', () => {
    renderDesktop()
    const nav = screen.getByRole('navigation', { name: 'Primary' })
    const labels = Array.from(nav.querySelectorAll('a')).map((link) => link.textContent?.trim())
    expect(labels).toEqual([
      'Overview',
      'Students',
      'Fee Ledger',
      'Reconciliation',
      'Reminders',
      'Reports',
      'Settings',
    ])
  })

  it('marks the active desktop route', () => {
    renderDesktop('/students')
    expect(screen.getByRole('link', { name: 'Students' })).toHaveAttribute('aria-current', 'page')
  })

  it('renders four mobile destinations and the More menu', async () => {
    const user = userEvent.setup()
    render(
      withContexts({
        children: (
          <MemoryRouter initialEntries={['/overview']}>
            <MobileBottomNavigation />
          </MemoryRouter>
        ),
      }),
    )

    const mobileNav = screen.getByRole('navigation', { name: 'Primary mobile' })
    expect(
      Array.from(mobileNav.querySelectorAll('a')).map((link) => link.textContent?.trim()),
    ).toEqual(['Overview', 'Students', 'Reconcile'])
    expect(screen.getByRole('button', { name: 'More' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'More' }))
    const moreNav = screen.getByRole('navigation', { name: 'More destinations' })
    expect(
      Array.from(moreNav.querySelectorAll('a')).map((link) => link.textContent?.trim()),
    ).toEqual(['Fee Ledger', 'Reminders', 'Reports', 'Settings'])
    expect(screen.getByRole('dialog')).toHaveAccessibleName('More')
  })

  it('marks More active for its sub-destinations', () => {
    render(
      withContexts({
        auth: fakeAuth(),
        workspace: fakeWorkspace(),
        children: (
          <MemoryRouter initialEntries={['/settings']}>
            <MobileBottomNavigation />
          </MemoryRouter>
        ),
      }),
    )
    expect(screen.getByRole('button', { name: 'More' })).toHaveClass('text-[#2E7D32]')
  })
})
