import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { GraphLevel } from '@/lib/types/brain-graph'

import { GraphFilters } from './GraphFilters'

function renderFilters(level: GraphLevel, kinds: string[], pendingOnly: boolean) {
  const view = render(
    <GraphFilters
      notebookOptions={['Site']}
      notebooks={[]}
      kinds={kinds}
      minScore={0.2}
      pendingOnly={pendingOnly}
      level={level}
      onNotebooks={vi.fn()}
      onKinds={vi.fn()}
      onMinScore={vi.fn()}
      onPendingOnly={vi.fn()}
      onLevel={vi.fn()}
    />,
  )
  return view
}

describe('GraphFilters', () => {
  it('hides link types and suggestions on the chunk level', () => {
    renderFilters('chunk', ['related', 'contradicts', 'extends'], false)
    expect(screen.queryByText('Link types')).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Related' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Contradicts' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Extends' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Only suggestions' })).not.toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Site' })).toBeInTheDocument()
    expect(screen.getByTestId('graph-min-score')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Chunks' })).toBeChecked()
  })

  it('shows every document filter and restores the same checks after a chunk view', () => {
    const kinds = ['contradicts']
    const view = renderFilters('doc', kinds, true)
    expect(screen.getByText('Link types')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Related' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Contradicts' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Extends' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Only suggestions' })).toBeChecked()

    view.rerender(
      <GraphFilters
        notebookOptions={['Site']}
        notebooks={[]}
        kinds={kinds}
        minScore={0.2}
        pendingOnly
        level="chunk"
        onNotebooks={vi.fn()}
        onKinds={vi.fn()}
        onMinScore={vi.fn()}
        onPendingOnly={vi.fn()}
        onLevel={vi.fn()}
      />,
    )
    expect(screen.queryByText('Link types')).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Only suggestions' })).not.toBeInTheDocument()

    view.rerender(
      <GraphFilters
        notebookOptions={['Site']}
        notebooks={[]}
        kinds={kinds}
        minScore={0.2}
        pendingOnly
        level="doc"
        onNotebooks={vi.fn()}
        onKinds={vi.fn()}
        onMinScore={vi.fn()}
        onPendingOnly={vi.fn()}
        onLevel={vi.fn()}
      />,
    )
    expect(screen.getByRole('checkbox', { name: 'Related' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Contradicts' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Extends' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Only suggestions' })).toBeChecked()
  })
})
