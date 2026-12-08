import { describe, expect, it } from 'vitest'

import type { GraphEdge, GraphNode } from '@/lib/types/brain-graph'

import { nodeFillVar } from './model'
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

  it('draws chunk links as thin gray lines and chunks as small circles colored by document', () => {
    const calls: string[] = []
    const state: Record<string, unknown> = {}
    const ctx = new Proxy(state, {
      set(target, prop, value) {
        if (typeof prop === 'string') {
          if (prop === 'strokeStyle' || prop === 'fillStyle' || prop === 'lineWidth') {
            calls.push(`${prop}:${String(value)}`)
          }
          target[prop] = value
        }
        return true
      },
      get(target, prop) {
        if (typeof prop !== 'string') return undefined
        if (prop in target) return target[prop]
        return (...args: unknown[]) => {
          if (prop === 'fillText') calls.push(String(args[0]))
          else if (prop === 'setLineDash') calls.push(`dash:${JSON.stringify(args[0])}`)
          else if (prop === 'rect' || prop === 'arc' || prop === 'beginPath') calls.push(prop)
        }
      },
    }) as unknown as CanvasRenderingContext2D

    const anchor: GraphNode = {
      ...note,
      id: 'note:alpha',
      title: 'Alpha',
    }
    const chunkA: GraphNode = {
      id: 'chunk:note:alpha',
      kind: 'chunk',
      title: 'Alpha',
      notebook: 'Site',
      degree: 8,
      updated: '',
      doc_id: 'note:alpha',
      doc_title: 'Alpha',
      order: 1,
      text_preview: 'one',
    }
    const chunkB: GraphNode = {
      id: 'chunk:note:beta',
      kind: 'chunk',
      title: 'Alpha',
      notebook: 'Other',
      degree: 1,
      updated: '',
      doc_id: 'note:alpha',
      doc_title: 'Alpha',
      order: 2,
      text_preview: 'two',
    }
    drawScene(ctx, {
      width: 200,
      height: 100,
      dpr: 1,
      scale: 1,
      translateX: 0,
      translateY: 0,
      nodes: [anchor, chunkA, chunkB],
      edges: [
        {
          source: chunkA.id,
          target: anchor.id,
          kind: 'belongs_to',
          type: 'belongs_to',
          score: 0,
          reason: '',
          status: 'suggested',
        },
        {
          source: chunkA.id,
          target: chunkB.id,
          kind: 'related',
          type: 'similar',
          score: 1,
          reason: '',
          status: 'suggested',
        },
      ],
      positions: new Map([
        [anchor.id, { x: 20, y: 40 }],
        [chunkA.id, { x: 80, y: 40 }],
        [chunkB.id, { x: 180, y: 40 }],
      ]),
      selectedEdgeKey: null,
      labelIds: new Set([anchor.id, chunkA.id]),
      palette,
    })

    expect(calls).toContain('lineWidth:0.6')
    expect(calls).toContain('strokeStyle:#878b92')
    expect(calls).toContain('dash:[]')
    expect(calls.filter((call) => call === 'arc').length).toBeGreaterThan(0)
    expect(calls).not.toContain('rect')
    const color = nodeFillVar(chunkA)
    expect(nodeFillVar(chunkB)).toBe(color)
    expect(calls.filter((call) => call === `fillStyle:${color}`).length).toBeGreaterThanOrEqual(2)
    expect(calls).toContain('Alpha · #1')
  })
})
