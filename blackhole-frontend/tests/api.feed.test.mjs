import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { createRequire } from 'node:module'
import { afterEach, beforeEach, describe, it } from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(__dirname, '..')
const require = createRequire(import.meta.url)

function loadApiModule() {
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'samachar-api-test-'))
  try {
    for (const name of ['bhivFetch.ts', 'security.ts', 'api.ts']) {
      const srcPath = path.join(frontendRoot, 'lib', name)
      const source = fs.readFileSync(srcPath, 'utf8')
      const { outputText } = ts.transpileModule(source, {
        compilerOptions: {
          module: ts.ModuleKind.CommonJS,
          target: ts.ScriptTarget.ES2020,
          esModuleInterop: true,
        },
        fileName: srcPath,
      })
      const outPath = path.join(tempDir, name.replace(/\.ts$/, '.js'))
      fs.writeFileSync(outPath, outputText, 'utf8')
    }
    const apiPath = path.join(tempDir, 'api.js')
    return require(apiPath)
  } finally {
    fs.rmSync(tempDir, { recursive: true, force: true })
  }
}

function makeJsonResponse(body, init = {}) {
  return new Response(JSON.stringify(body), {
    status: init.status ?? 200,
    statusText: init.statusText ?? 'OK',
    headers: { 'Content-Type': 'application/json' },
  })
}

const originalFetch = globalThis.fetch
const originalConsoleWarn = console.warn
const api = loadApiModule()

describe('WK-TAN-04 frontend feed helpers', () => {
  beforeEach(() => {
    console.warn = () => {}
  })

  afterEach(() => {
    globalThis.fetch = originalFetch
    console.warn = originalConsoleWarn
  })

  it('getSamacharNewsFeed preserves successful response shape', async () => {
    globalThis.fetch = async () =>
      makeJsonResponse({
        success: true,
        count: 1,
        refreshed: false,
        generated_at: '2027-01-02T10:00:00Z',
        sources_count: 3,
        items: [{ id: 'n-1', title: 'Maritime update', category: 'business' }],
      })

    const result = await api.getSamacharNewsFeed({ category: 'business', limit: 10 })
    assert.deepEqual(result, {
      success: true,
      count: 1,
      refreshed: false,
      generated_at: '2027-01-02T10:00:00Z',
      sources_count: 3,
      items: [{ id: 'n-1', title: 'Maritime update', category: 'business' }],
    })
  })

  it('getSamacharNewsFeed throws FeedHttpError with status and detail on HTTP error', async () => {
    globalThis.fetch = async () =>
      makeJsonResponse(
        { detail: 'Feed upstream unavailable' },
        { status: 503, statusText: 'Service Unavailable' }
      )

    await assert.rejects(
      () => api.getSamacharNewsFeed({ limit: 5 }),
      (err) => {
        assert.equal(err instanceof api.FeedHttpError, true)
        assert.equal(err.status, 503)
        assert.match(err.message, /HTTP 503 Service Unavailable/)
        assert.match(err.message, /Feed upstream unavailable/)
        return true
      }
    )
  })

  it('getSamacharNewsFeed handles non-JSON HTTP error body without returning empty items', async () => {
    globalThis.fetch = async () =>
      new Response('<html>500 Error</html>', { status: 500, statusText: 'Internal Server Error' })

    await assert.rejects(
      () => api.getSamacharNewsFeed(),
      (err) => {
        assert.equal(err instanceof api.FeedHttpError, true)
        assert.equal(err.status, 500)
        assert.match(err.message, /HTTP 500 Internal Server Error/)
        return true
      }
    )
  })

  it('getLiveIntelligenceFeed returns live-feed payload on HTTP 200', async () => {
    globalThis.fetch = async (url) => {
      assert.match(String(url), /\/api\/v1\/live-feed$/)
      return makeJsonResponse({
        generated_at: '2027-01-02T10:01:00Z',
        items: [{ id: 'live-1', title: 'Live dispatch' }],
      })
    }

    const result = await api.getLiveIntelligenceFeed()
    assert.deepEqual(result, {
      items: [{ id: 'live-1', title: 'Live dispatch' }],
      generated_at: '2027-01-02T10:01:00Z',
    })
  })

  it('getLiveIntelligenceFeed preserves fallback to news-feed when live-feed fails', async () => {
    const calledUrls = []
    globalThis.fetch = async (url) => {
      const target = String(url)
      calledUrls.push(target)
      if (target.endsWith('/api/v1/live-feed')) {
        return makeJsonResponse({ detail: 'Not Found' }, { status: 404, statusText: 'Not Found' })
      }
      if (target.endsWith('/api/v1/news-feed')) {
        return makeJsonResponse({
          success: true,
          count: 1,
          generated_at: '2027-01-02T10:02:00Z',
          items: [{ id: 'fb-1', title: 'Fallback news item' }],
        })
      }
      throw new Error(`Unexpected URL: ${target}`)
    }

    const result = await api.getLiveIntelligenceFeed()
    assert.equal(calledUrls.length, 2)
    assert.equal(result.items.length, 1)
    assert.equal(result.items[0].id, 'fb-1')
  })

  it('getLiveIntelligenceFeed throws HTTP error when both live-feed and news-feed fail', async () => {
    globalThis.fetch = async (url) => {
      const target = String(url)
      if (target.endsWith('/api/v1/live-feed')) {
        return makeJsonResponse({ detail: 'Live down' }, { status: 502, statusText: 'Bad Gateway' })
      }
      if (target.endsWith('/api/v1/news-feed')) {
        return makeJsonResponse({ error: 'News down' }, { status: 503, statusText: 'Service Unavailable' })
      }
      throw new Error(`Unexpected URL: ${target}`)
    }

    await assert.rejects(
      () => api.getLiveIntelligenceFeed(),
      (err) => {
        assert.equal(err instanceof api.FeedHttpError, true)
        assert.equal(err.status, 503)
        assert.match(err.message, /HTTP 503 Service Unavailable/)
        assert.match(err.message, /News down/)
        return true
      }
    )
  })

  it('refreshSamacharNewsFeed returns refreshed response on POST 200', async () => {
    globalThis.fetch = async (url, init) => {
      assert.match(String(url), /\/api\/v1\/news-feed\/refresh$/)
      assert.equal(init.method, 'POST')
      return makeJsonResponse({
        fetched_count: 2,
        items: [{ id: 'r-1' }, { id: 'r-2' }],
      })
    }

    const result = await api.refreshSamacharNewsFeed()
    assert.deepEqual(result, {
      success: true,
      count: 2,
      refreshed: true,
      items: [{ id: 'r-1' }, { id: 'r-2' }],
    })
  })

  it('refreshSamacharNewsFeed falls back to GET refresh and throws if both fail', async () => {
    const calledUrls = []
    globalThis.fetch = async (url, init) => {
      calledUrls.push(`${init.method} ${url}`)
      if (init.method === 'POST') {
        return makeJsonResponse({ detail: 'Refresh failed' }, { status: 500, statusText: 'Internal Server Error' })
      }
      return makeJsonResponse({ detail: 'GET refresh failed' }, { status: 502, statusText: 'Bad Gateway' })
    }

    await assert.rejects(
      () => api.refreshSamacharNewsFeed(),
      (err) => {
        assert.equal(err instanceof api.FeedHttpError, true)
        assert.equal(err.status, 502)
        assert.match(err.message, /HTTP 502 Bad Gateway/)
        assert.match(err.message, /GET refresh failed/)
        return true
      }
    )
    assert.equal(calledUrls.length, 2)
    assert.match(calledUrls[0], /^POST .*\/api\/v1\/news-feed\/refresh$/)
    assert.match(calledUrls[1], /^GET .*\/api\/v1\/news-feed\?refresh=true$/)
  })
})
