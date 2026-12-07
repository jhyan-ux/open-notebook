import { describe, expect, it } from 'vitest'

import type { GraphEdge, GraphNode } from '@/lib/types/brain-graph'

import { drawScene, type Palette } from './draw'

const palette: Palette = {
  background: '#f5f5f2',
  ink: '#23252a',
  faint: '#878b92',
  destructive: '#b0432d',
  violet: '#6e51a6',
  gold: '#a97b12',
  teal: '#0e7268',
  primary: '#2e6b4f',
  color: (name: string) => name,
}

function recordingContext() {
  const calls: string[] = []
  const state: Record<string, unknown> = {}
  const ctx = new Proxy(state, {
    set(target, prop, value) {
      if (typeof prop === 'string') {
        if (prop === 'strokeStyle' || prop === 'fillStyle') calls.push(`${prop}:${String(value)}`)
        target[prop] = value
      }
      return true
    },
    get(target, prop) {
      if (typeof prop !== 'string') return undefined
      if (prop in target) return target[prop]
      return (...args: unknown[]) => {
        if (prop === 'setLineDash') calls.push(`dash:${JSON.stringify(args[0])}`)
        else if (prop === 'lineTo' || prop === 'arc' || prop === 'rect' || prop === 'beginPath') {
          calls.push(prop)
        }
      }
    },
  })
  return { ctx: ctx as unknown as CanvasRenderingContext2D, calls }
}

const note: GraphNode = {
  id: 'note:n1',
  kind: 'note',
  title: 'Alpha',
  notebook: 'Site',
  degree: 2,
  updated: '',
}
const source: GraphNode = {
  id: 'source:s1',
  kind: 'source',
  title: 'Clip',
  notebook: 'Voice',
  degree: 1,
  updated: '',
}

function scene(edge: GraphEdge) {
  return {
    width: 200,
    height: 100,
    dpr: 1,
    scale: 1,
    translateX: 0,
    translateY: 0,
    nodes: [note, source],
    edges: [edge],
    positions: new Map([
      ['note:n1', { x: 20, y: 40 }],
      ['source:s1', { x: 160, y: 40 }],
    ]),
    selectedEdgeKey: null,
    labelIds: new Set(['note:n1']),
    palette,
  }
}

function edgeGroups(calls: string[]) {
  const groups: string[][] = []
  let current: string[] | null = null
  for (const call of calls) {
    if (call === 'beginPath') {
      if (current) groups.push(current)
      current = [call]
    } else if (current) {
      current.push(call)
    }
  }
  if (current) groups.push(current)
  return groups
}

describe('drawScene', () => {
  it('dashes a suggestion, keeps an accepted link solid, and reserves red and arrows', () => {
    const suggested = recordingContext()
    drawScene(
      suggested.ctx,
      scene({
        source: 'note:n1',
        target: 'source:s1',
        kind: 'related',
        score: 0.8,
        reason: 'same',
        status: 'suggested',
      }),
    )
    const suggestedEdge = edgeGroups(suggested.calls)[0]
    expect(suggestedEdge).toContain('dash:[6,4]')
    expect(suggestedEdge.filter((call) => call === 'lineTo')).toHaveLength(1)

    const accepted = recordingContext()
    drawScene(
      accepted.ctx,
      scene({
        source: 'note:n1',
        target: 'source:s1',
        kind: 'related',
        score: 0.8,
        reason: 'same',
        status: 'accepted',
      }),
    )
    expect(edgeGroups(accepted.calls)[0]).toContain('dash:[]')

    const contradiction = recordingContext()
    drawScene(
      contradiction.ctx,
      scene({
        source: 'note:n1',
        target: 'source:s1',
        kind: 'contradicts',
        score: 0.6,
        reason: 'no',
        status: 'suggested',
      }),
    )
    expect(edgeGroups(contradiction.calls)[0]).toContain('strokeStyle:#b0432d')

    const extension = recordingContext()
    drawScene(
      extension.ctx,
      scene({
        source: 'note:n1',
        target: 'source:s1',
        kind: 'extends',
        score: 0.6,
        reason: 'more',
        status: 'accepted',
      }),
    )
    const extensionEdge = edgeGroups(extension.calls)[0]
    expect(extensionEdge.filter((call) => call === 'lineTo').length).toBeGreaterThan(1)
    expect(extensionEdge).toContain('strokeStyle:#6e51a6')

    expect(suggested.calls).toContain('arc')
    expect(suggested.calls).toContain('rect')
  })
})
