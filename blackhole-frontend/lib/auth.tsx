'use client'

import { createContext, useCallback, useContext, useEffect, useRef, useState, ReactNode } from 'react'
import { useRouter } from 'next/navigation'
import { registerSignInPopupHandler } from '@/lib/bhivFetch'

export interface BhivUser {
  id: string
  email: string
  name?: string
  roles?: string[]
  tenantId?: string
  allowedApps?: string[]
}

interface AuthContextType {
  user: BhivUser | null
  isGuest: boolean
  isAuthenticated: boolean
  isStrictMode: boolean
  isLoading: boolean
  authError: string | null
  openSignInPopup: () => Promise<boolean>
  redirectToSignIn: (redirectPath?: string) => void
  refreshSession: () => Promise<void>
  login: (_email?: string, _password?: string) => Promise<{ success: boolean; error?: string }>
  signup: (_email?: string, _password?: string, _name?: string) => Promise<{ success: boolean; error?: string }>
  logout: () => Promise<void>
}

const AUTH_API_URL = (process.env.NEXT_PUBLIC_AUTH_API_URL || 'http://localhost:8080').replace(/\/$/, '')
const AUTH_LAUNCHER_URL = (process.env.NEXT_PUBLIC_AUTH_LAUNCHER_URL || 'http://localhost:5173').replace(/\/$/, '')
const APP_KEY = process.env.NEXT_PUBLIC_BHIV_APP_KEY || 'samachar'
const IS_STRICT_MODE = (process.env.NEXT_PUBLIC_BHIV_AUTH_STRICT || 'false').toLowerCase() === 'true'

const AuthContext = createContext<AuthContextType | undefined>(undefined)

function getLauncherOrigin(): string {
  try {
    return new URL(AUTH_LAUNCHER_URL).origin
  } catch {
    return AUTH_LAUNCHER_URL
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<BhivUser | null>(null)
  const [isGuest, setIsGuest] = useState<boolean>(!IS_STRICT_MODE)
  const [isLoading, setIsLoading] = useState<boolean>(true)
  const [authError, setAuthError] = useState<string | null>(null)
  const popupInFlightRef = useRef<Promise<boolean> | null>(null)
  const router = useRouter()

  const refreshSession = useCallback(async () => {
    try {
      setAuthError(null)
      const query = new URLSearchParams({ app: APP_KEY })
      if (IS_STRICT_MODE) {
        query.set('strict', '1')
      }

      const response = await fetch(`${AUTH_API_URL}/api/sso/session?${query.toString()}`, {
        method: 'GET',
        credentials: 'include',
      })

      if (!response.ok) {
        setUser(null)
        setIsGuest(!IS_STRICT_MODE)
        return
      }

      const data = await response.json().catch(() => null)
      const guestFlag = Boolean(data?.guest ?? data?.isGuest ?? data?.user?.isGuest)
      const rawUser = data?.user

      if (data?.authenticated && !guestFlag && rawUser) {
        setUser({
          id: String(rawUser.user_id || rawUser.id || rawUser.sub || ''),
          email: String(rawUser.email || ''),
          name: rawUser.name ? String(rawUser.name) : undefined,
          roles: Array.isArray(rawUser.roles)
            ? rawUser.roles.map(String)
            : rawUser.role
              ? [String(rawUser.role)]
              : [],
          tenantId: rawUser.tenant_id ? String(rawUser.tenant_id) : undefined,
          allowedApps: Array.isArray(rawUser.allowedApps) ? rawUser.allowedApps.map(String) : undefined,
        })
        setIsGuest(false)
      } else {
        setUser(null)
        setIsGuest(guestFlag || !IS_STRICT_MODE)
      }
    } catch (error) {
      console.warn('BHIV Auth session check unavailable:', error)
      setUser(null)
      setIsGuest(!IS_STRICT_MODE)
      setAuthError('Unable to reach BHIV Auth service')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    // Clear legacy local auth storage keys so BHIV Auth cookie is the single source of truth.
    if (typeof window !== 'undefined') {
      localStorage.removeItem('auth_token')
      localStorage.removeItem('auth_user')
      localStorage.removeItem('jwt_token')
    }
    refreshSession()
  }, [refreshSession])

  const openSignInPopup = useCallback((): Promise<boolean> => {
    if (typeof window === 'undefined') {
      return Promise.resolve(false)
    }
    if (popupInFlightRef.current) {
      return popupInFlightRef.current
    }

    const promise = new Promise<boolean>((resolve) => {
      const popupUrl = `${AUTH_LAUNCHER_URL}/login?embed=1&app=${encodeURIComponent(APP_KEY)}`
      const popup = window.open(popupUrl, 'bhiv-signin', 'width=420,height=520')
      const expectedOrigin = getLauncherOrigin()

      if (!popup) {
        window.location.href = `${AUTH_LAUNCHER_URL}/login?app=${encodeURIComponent(APP_KEY)}&redirect=${encodeURIComponent(window.location.href)}`
        resolve(false)
        return
      }

      let settled = false
      const cleanup = () => {
        window.removeEventListener('message', onMessage)
        window.clearInterval(pollTimer)
        popupInFlightRef.current = null
      }

      const finish = async (didAuthenticate: boolean) => {
        if (settled) return
        settled = true
        cleanup()
        if (didAuthenticate) {
          await refreshSession()
        }
        resolve(didAuthenticate)
      }

      const onMessage = (event: MessageEvent) => {
        if (event.origin !== expectedOrigin) return
        if (event.data?.type === 'blackhole-auth-success') {
          try {
            popup.close()
          } catch {
            // ignore cross-window close restriction
          }
          void finish(true)
        }
      }

      window.addEventListener('message', onMessage)

      const pollTimer = window.setInterval(async () => {
        if (popup.closed) {
          await refreshSession()
          void finish(false)
        }
      }, 500)
    })

    popupInFlightRef.current = promise
    return promise
  }, [refreshSession])

  useEffect(() => {
    registerSignInPopupHandler(openSignInPopup)
    return () => registerSignInPopupHandler(null)
  }, [openSignInPopup])

  const redirectToSignIn = useCallback((redirectPath?: string) => {
    if (typeof window === 'undefined') return
    const target = redirectPath
      ? new URL(redirectPath, window.location.origin).toString()
      : window.location.href
    window.location.href = `${AUTH_LAUNCHER_URL}/login?app=${encodeURIComponent(APP_KEY)}&redirect=${encodeURIComponent(target)}`
  }, [])

  const login = useCallback(async (): Promise<{ success: boolean; error?: string }> => {
    const ok = await openSignInPopup()
    return ok ? { success: true } : { success: false, error: 'Sign-in was not completed' }
  }, [openSignInPopup])

  const signup = useCallback(async (): Promise<{ success: boolean; error?: string }> => {
    const ok = await openSignInPopup()
    return ok ? { success: true } : { success: false, error: 'Sign-up was not completed' }
  }, [openSignInPopup])

  const logout = useCallback(async () => {
    try {
      await fetch(`${AUTH_API_URL}/api/logout`, {
        method: 'POST',
        credentials: 'include',
      })
    } catch (error) {
      console.error('BHIV Auth logout error:', error)
    }

    setUser(null)
    setIsGuest(!IS_STRICT_MODE)

    if (IS_STRICT_MODE) {
      router.push('/login')
    } else {
      await refreshSession()
    }
  }, [refreshSession, router])

  return (
    <AuthContext.Provider
      value={{
        user,
        isGuest,
        isAuthenticated: Boolean(user && !isGuest),
        isStrictMode: IS_STRICT_MODE,
        isLoading,
        authError,
        openSignInPopup,
        redirectToSignIn,
        refreshSession,
        login,
        signup,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}
