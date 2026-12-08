import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { GraphNode } from '@/lib/types/brain-graph'

import { ChunkPanel } from './ChunkPanel'

const chunk: GraphNode = {
  id: 'chunk:note:alpha',
  kind: 'chunk',
  title: 'Alpha',
  notebook: 'Site',
  degree: 1,
  updated: '',
  chunk_id: 'note:alpha',
  doc_id: 'note:alpha',
  doc_kind: 'note',
  doc_title: 'Alpha',
  order: 2,
  text_preview: 'short preview',
}

const neighbor: GraphNode = {
  id: 'chunk:source_embedding:c1',
  kind: 'chunk',
  title: 'Clip',
  notebook: 'Voice',
  degree: 1,
  updated: '',
  doc_id: 'source:beta',
  doc_kind: 'source',
  doc_title: 'Clip',
  order: 0,
  text_preview: 'clip preview',
}

describe('ChunkPanel', () => {
  it('shows the stored text, the parent link, and similar previews', () => {
    const onOpenParent = vi.fn()
    render(
      <ChunkPanel
        node={chunk}
        neighbors={[{ node: neighbor, score: 0.77 }]}
        text="the full stored passage"
        onOpenParent={onOpenParent}
      />,
    )
    expect(screen.getByTestId('graph-chunk-text')).toHaveTextContent('the full stored passage')
    expect(screen.queryByText('short preview')).not.toBeInTheDocument()
    expect(screen.getByTestId('graph-chunk-meta')).toHaveTextContent('Site · Chunk 3')
    expect(screen.getByTestId('graph-chunk-panel')).toHaveTextContent('Chunk 1')
    expect(screen.getByTestId('graph-chunk-panel')).toHaveTextContent('clip preview')
    expect(screen.getByTestId('graph-chunk-panel')).toHaveTextContent('0.77')
    fireEvent.click(screen.getByTestId('graph-chunk-parent'))
    expect(onOpenParent).toHaveBeenCalledTimes(1)
  })

  it('falls back to the preview when the stored text has not arrived', () => {
    render(<ChunkPanel node={chunk} neighbors={[]} text="" onOpenParent={vi.fn()} />)
    expect(screen.getByTestId('graph-chunk-text')).toHaveTextContent('short preview')
    expect(screen.queryByText('Similar chunks')).not.toBeInTheDocument()
  })
})
