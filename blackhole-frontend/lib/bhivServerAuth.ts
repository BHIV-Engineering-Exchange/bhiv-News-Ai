import crypto from 'crypto'
import { NextRequest, NextResponse } from 'next/server'

const REVOKED_LIFECYCLE_STATUSES = new Set(['SUSPENDED', 'WITHDRAWN', 'INACTIVE', 'REVOKED'])

export interface BhivTokenUser {
  userId: string
  email?: string
  name?: string
  tenantId?: string
  roles: string[]
  allowedApps: string[]
  isGuest: boolean
  lifecycleStatus: string
  claims: Record<string, unknown>
}

export type BhivAuthResult =
  | { ok: true; user: BhivTokenUser | null }
  | { ok: false; status: 401 | 403; body: { error: string; code: string } }

function getJwtSecret(): string {
  const secret = (process.env.JWT_SECRET || process.env.JWT_SECRET_KEY || '').trim()
  if (!secret) {
    throw new Error('JWT_SECRET is not configured for BHIV Auth token verification')
  }
  return secret
}

function getAppKey(): string {
  return (process.env.NEXT_PUBLIC_BHIV_APP_KEY || 'samachar').trim().toLowerCase()
}

function getCookieName(): string {
  return (process.env.BHIV_COOKIE_NAME || 'blackhole_token').trim()
}

export function isStrictAuthMode(): boolean {
  const raw = (process.env.NEXT_PUBLIC_BHIV_AUTH_STRICT || 'false').trim().toLowerCase()
  return raw === '1' || raw === 'true' || raw === 'yes' || raw === 'on'
}

function base64UrlToBuffer(input: string): Buffer {
  const padded = input.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (input.length % 4)) % 4)
  return Buffer.from(padded, 'base64')
}

function verifyHs256Jwt(token: string, secret: string): Record<string, unknown> {
  const parts = token.split('.')
  if (parts.length !== 3) {
    throw new Error('Malformed JWT')
  }

  const [headerB64, payloadB64, signatureB64] = parts
  const header = JSON.parse(base64UrlToBuffer(headerB64).toString('utf8')) as { alg?: string }
  if (header.alg !== 'HS256') {
    throw new Error('Unsupported JWT algorithm')
  }

  const expectedSig = crypto
    .createHmac('sha256', secret)
    .update(`${headerB64}.${payloadB64}`)
    .digest()
  const actualSig = base64UrlToBuffer(signatureB64)

  if (expectedSig.length !== actualSig.length || !crypto.timingSafeEqual(expectedSig, actualSig)) {
    throw new Error('Invalid JWT signature')
  }

  const payload = JSON.parse(base64UrlToBuffer(payloadB64).toString('utf8')) as Record<string, unknown>
  if (typeof payload.exp === 'number' && payload.exp * 1000 <= Date.now()) {
    throw new Error('Token expired')
  }

  return payload
}

function extractToken(request: NextRequest): string | null {
  const cookieToken = request.cookies.get(getCookieName())?.value
  if (cookieToken && cookieToken.trim()) {
    return cookieToken.trim()
  }

  const authHeader = request.headers.get('authorization') || ''
  if (authHeader.toLowerCase().startsWith('bearer ')) {
    const bearer = authHeader.slice(7).trim()
    if (bearer) return bearer
  }

  return null
}

export function verifyBhivApiRequest(
  request: NextRequest,
  options: { requireRealUser?: boolean; requireAdmin?: boolean } = {}
): BhivAuthResult {
  const requireReal = Boolean(options.requireRealUser || options.requireAdmin || isStrictAuthMode())
  const token = extractToken(request)

  if (!token) {
    if (!requireReal) {
      return { ok: true, user: null }
    }
    return {
      ok: false,
      status: 401,
      body: { error: 'Authentication required', code: 'auth_required' },
    }
  }

  let payload: Record<string, unknown>
  try {
    payload = verifyHs256Jwt(token, getJwtSecret())
  } catch {
    return {
      ok: false,
      status: 401,
      body: { error: 'Invalid or expired authentication token', code: 'invalid_token' },
    }
  }

  const userId = String(payload.user_id || payload.userId || payload.sub || payload.id || '').trim()
  if (!userId) {
    return {
      ok: false,
      status: 401,
      body: { error: 'Token missing user identifier', code: 'invalid_token' },
    }
  }

  const isGuest = Boolean(payload.isGuest || payload.is_guest || payload.guest || userId.startsWith('guest_'))
  const lifecycleStatus = String(payload.lifecycle_status || payload.lifecycleStatus || 'ACTIVE').trim().toUpperCase()
  if (REVOKED_LIFECYCLE_STATUSES.has(lifecycleStatus)) {
    return {
      ok: false,
      status: 403,
      body: { error: 'Account access is revoked', code: 'account_inactive' },
    }
  }

  const hasAllowedApps = 'allowedApps' in payload || 'allowed_apps' in payload
  const allowedAppsRaw = payload.allowedApps ?? payload.allowed_apps
  const allowedApps = Array.isArray(allowedAppsRaw)
    ? allowedAppsRaw.map((app) => String(app).trim().toLowerCase()).filter(Boolean)
    : []

  if (!isGuest && hasAllowedApps && !allowedApps.includes(getAppKey())) {
    return {
      ok: false,
      status: 403,
      body: { error: `User is not authorized for ${getAppKey()}`, code: 'app_not_allowed' },
    }
  }

  const roles = Array.isArray(payload.roles)
    ? payload.roles.map((r) => String(r).trim()).filter(Boolean)
    : typeof payload.role === 'string' && payload.role.trim()
      ? [payload.role.trim()]
      : []

  if ((options.requireRealUser || options.requireAdmin) && isGuest) {
    return {
      ok: false,
      status: 403,
      body: { error: 'Sign in to continue', code: 'signin_required' },
    }
  }

  if (options.requireAdmin && !roles.some((r) => r.toLowerCase() === 'admin' || r.toLowerCase() === 'superadmin')) {
    return {
      ok: false,
      status: 403,
      body: { error: 'Admin role required', code: 'admin_required' },
    }
  }

  return {
    ok: true,
    user: {
      userId,
      email: typeof payload.email === 'string' ? payload.email : undefined,
      name: typeof payload.name === 'string' ? payload.name : undefined,
      tenantId: typeof (payload.tenant_id ?? payload.tenantId) === 'string'
        ? String(payload.tenant_id ?? payload.tenantId)
        : undefined,
      roles,
      allowedApps,
      isGuest,
      lifecycleStatus,
      claims: payload,
    },
  }
}

export function bhivAuthErrorResponse(result: Extract<BhivAuthResult, { ok: false }>): NextResponse {
  return NextResponse.json(result.body, { status: result.status })
}
