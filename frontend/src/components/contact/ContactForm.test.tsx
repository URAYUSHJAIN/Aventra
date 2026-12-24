import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { REPOSITORY_URL } from '../../data/project'
import { ContactForm } from './ContactForm'

afterEach(() => { cleanup(); vi.unstubAllEnvs() })

describe('ContactForm', () => {
  it('shows the repository link instead of a form when no address is configured', () => {
    vi.stubEnv('VITE_CONTACT_EMAIL', ' ')
    render(<ContactForm />)
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(screen.getByRole('link', { name: /Open the repository/ }).getAttribute('href')).toBe(REPOSITORY_URL)
  })

  it('shows the form when an address is configured', () => {
    vi.stubEnv('VITE_CONTACT_EMAIL', 'configured-address')
    render(<ContactForm />)
    expect(screen.getAllByRole('textbox')).toHaveLength(3)
    expect(screen.getByRole('button', { name: /Send message/ })).toBeTruthy()
  })
})
