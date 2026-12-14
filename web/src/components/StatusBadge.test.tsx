import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import StatusBadge from './StatusBadge'

describe('StatusBadge', () => {
  it('mostra a etiqueta em português', () => {
    render(<StatusBadge status="pending_review" />)
    expect(screen.getByText('Por rever')).toHaveClass('badge-pending_review')
  })
})
