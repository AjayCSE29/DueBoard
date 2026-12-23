import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { ConfigScreen } from './config-screen'

describe('ConfigScreen', () => {
  it('explains missing public configuration without pretending to be authenticated', () => {
    render(<ConfigScreen issues={['VITE_API_BASE_URL: Required']} />)
    expect(screen.getByRole('heading', { name: 'Configuration required' })).toBeVisible()
    expect(screen.getByText('VITE_API_BASE_URL: Required')).toBeVisible()
    expect(screen.getByText(/Never add a service-role/i)).toBeVisible()
    expect(screen.queryByRole('button', { name: /sign in/i })).not.toBeInTheDocument()
  })
})
