import { AxiosError, AxiosHeaders } from 'axios'
import { describe, expect, it } from 'vitest'

import { chunkRecordId, chunkTextPath, graphAvailability, graphQuery, graphStatusPath } from './brain-graph'

function httpError(status: number, data: Record<string, unknown>) {
  const error = new AxiosError('graph')
  error.response = {
    data,
    status,
    statusText: 'error',
    headers: {},
    config: { headers: new AxiosHeaders() },
  }
  return error
}

describe('graphQuery', () => {
  it('forwards only the whitelisted filters', () => {
    expect(
      graphQuery({ minScore: 0.4, kinds: ['extends', 'related'], notebooks: ['网站文章'] }),
    ).toEqual({
      min_score: '0.4',
      kinds: 'extends,related',
      notebook: ['网站文章'],
    })
    expect(graphQuery()).toBeUndefined()
    expect(graphQuery({ minScore: 0, kinds: ['related', 'contradicts', 'extends'], notebooks: [] })).toBeUndefined()
    expect(graphQuery({ kinds: ['secret' as 'related'], notebooks: ['  '] })).toBeUndefined()
    expect(graphQuery({ level: 'chunk' })).toEqual({ level: 'chunk' })
    expect(graphQuery({ level: 'doc', minScore: 0.4 })).toEqual({ min_score: '0.4', level: 'doc' })
    expect(
      graphQuery({ level: 'chunk', kinds: ['related', 'contradicts', 'extends'], notebooks: [] }),
    ).toEqual({ level: 'chunk' })
    expect(graphQuery({ level: 'secret' as 'doc' })).toBeUndefined()
  })
})

describe('chunkTextPath', () => {
  it('requests only a note or source-embedding id', () => {
    expect(chunkTextPath('note:abc')).toBe('/brain/chunk/note%3Aabc')
    expect(chunkTextPath('source_embedding:c1')).toBe('/brain/chunk/source_embedding%3Ac1')
    expect(chunkTextPath('notebook:alpha')).toBeNull()
    expect(chunkTextPath('../etc/passwd')).toBeNull()
    expect(chunkRecordId({ id: 'chunk:note:alpha', chunk_id: 'note:alpha' })).toBe('note:alpha')
    expect(chunkRecordId({ id: 'chunk:source_embedding:c1' })).toBe('source_embedding:c1')
    expect(chunkRecordId({ id: 'note:alpha' })).toBeNull()
  })
})

describe('graphStatusPath', () => {
  it('stays on the notebook proxy and encodes the node id', () => {
    const path = graphStatusPath('note:abc', 'source:def')
    expect(path).toBe('/brain/graph/edges/note%3Aabc/source%3Adef/status')
    expect(path.startsWith('/brain/graph/')).toBe(true)
    expect(path).not.toContain('/notes')
    expect(path).not.toContain('brain-sync')
  })
})

describe('graphAvailability', () => {
  it('treats a 502 from brain-sync as offline, including when the code is missing', () => {
    expect(graphAvailability(httpError(502, { detail: 'brain-sync unavailable' }))).toBe('graph_offline')
    expect(graphAvailability(httpError(502, { detail: 'brain-sync unavailable', code: 'graph_offline' }))).toBe(
      'graph_offline',
    )
    expect(graphAvailability(httpError(503, { code: 'graph_not_configured', detail: 'missing' }))).toBe(
      'graph_not_configured',
    )
    expect(graphAvailability(httpError(503, { code: 'graph_unauthorized', detail: 'no' }))).toBe('graph_unauthorized')
    expect(graphAvailability(httpError(500, { detail: 'boom' }))).toBeNull()
    expect(graphAvailability(new Error('nope'))).toBeNull()
  })
})
