import { describe, expect, it } from 'vitest'

import { DEFAULT_SYNC_NOTEBOOKS, syncNotebooksFrom } from './sync-notebooks'

describe('sync notebook names', () => {
  it('defaults to the article notebook and the viewpoint notebook', () => {
    expect(DEFAULT_SYNC_NOTEBOOKS).toEqual({
      article: '网站文章',
      viewpoint: 'cf-export-viewpoints',
    })
    expect(syncNotebooksFrom(undefined)).toEqual(DEFAULT_SYNC_NOTEBOOKS)
    expect(syncNotebooksFrom(null)).toEqual(DEFAULT_SYNC_NOTEBOOKS)
    expect(syncNotebooksFrom({ article: '  ', viewpoint: '' })).toEqual(DEFAULT_SYNC_NOTEBOOKS)
  })

  it('keeps a configured name and fills in a blank one', () => {
    expect(syncNotebooksFrom({ article: ' Articles ', viewpoint: 1 })).toEqual({
      article: 'Articles',
      viewpoint: 'cf-export-viewpoints',
    })
  })
})
