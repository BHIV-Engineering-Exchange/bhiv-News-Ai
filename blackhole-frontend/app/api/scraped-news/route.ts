import { NextRequest, NextResponse } from 'next/server'
import { bhivAuthErrorResponse, verifyBhivApiRequest } from '@/lib/bhivServerAuth'

function getInternalBackendUrl(): string {
  const candidate = (
    process.env.BACKEND_INTERNAL_URL ||
    process.env.API_BASE_URL ||
    'http://127.0.0.1:8000'
  ).replace(/\/$/, '')
  return candidate
}

function buildForwardHeaders(request: NextRequest): HeadersInit {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  }
  const auth = request.headers.get('authorization')
  if (auth) headers['Authorization'] = auth
  const cookie = request.headers.get('cookie')
  if (cookie) headers['Cookie'] = cookie
  return headers
}

export async function GET(request: NextRequest) {
  const auth = verifyBhivApiRequest(request, { requireRealUser: false })
  if (!auth.ok) {
    return bhivAuthErrorResponse(auth)
  }

  try {
    const { searchParams } = new URL(request.url)
    const params = new URLSearchParams()
    const limit = searchParams.get('limit')
    const offset = searchParams.get('offset')
    if (limit) params.set('limit', limit)
    if (offset) params.set('offset', offset)

    const qs = params.toString()
    const targetUrl = `${getInternalBackendUrl()}/api/scraped-news${qs ? `?${qs}` : ''}`
    const upstream = await fetch(targetUrl, {
      method: 'GET',
      headers: buildForwardHeaders(request),
      cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    })

    const data = await upstream.json().catch(() => ({
      success: false,
      message: 'Invalid backend response',
    }))
    return NextResponse.json(data, { status: upstream.status })
  } catch (error) {
    console.error('Failed to load articles from backend:', error)
    return NextResponse.json(
      { success: false, message: 'Failed to load articles' },
      { status: 502 }
    )
  }
}

export async function POST(request: NextRequest) {
  const auth = verifyBhivApiRequest(request, { requireRealUser: true })
  if (!auth.ok) {
    return bhivAuthErrorResponse(auth)
  }

  try {
    const body = await request.json()
    if (!body || !body.url) {
      return NextResponse.json({ success: false, message: 'Invalid payload' }, { status: 400 })
    }

    const upstream = await fetch(`${getInternalBackendUrl()}/api/scraped-news`, {
      method: 'POST',
      headers: buildForwardHeaders(request),
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(8000),
    })

    const data = await upstream.json().catch(() => ({
      success: false,
      message: 'Invalid backend response',
    }))
    return NextResponse.json(data, { status: upstream.status })
  } catch (error) {
    console.error('Failed to store article via backend:', error)
    return NextResponse.json(
      { success: false, message: 'Failed to store article' },
      { status: 502 }
    )
  }
}

export async function DELETE(request: NextRequest) {
  const auth = verifyBhivApiRequest(request, { requireRealUser: true })
  if (!auth.ok) {
    return bhivAuthErrorResponse(auth)
  }

  try {
    const { searchParams } = new URL(request.url)
    const id = searchParams.get('id')
    if (!id) {
      return NextResponse.json({ success: false, message: 'Article ID required' }, { status: 400 })
    }

    const upstream = await fetch(
      `${getInternalBackendUrl()}/api/scraped-news?id=${encodeURIComponent(id)}`,
      {
        method: 'DELETE',
        headers: buildForwardHeaders(request),
        signal: AbortSignal.timeout(8000),
      }
    )

    const data = await upstream.json().catch(() => ({
      success: false,
      message: 'Invalid backend response',
    }))
    return NextResponse.json(data, { status: upstream.status })
  } catch (error) {
    console.error('Failed to delete article via backend:', error)
    return NextResponse.json(
      { success: false, message: 'Failed to delete article' },
      { status: 502 }
    )
  }
}
