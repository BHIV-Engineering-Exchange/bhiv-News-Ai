'use client'

import { useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { Lock, LogIn, ArrowRight } from 'lucide-react'
import { useAuth } from '@/lib/auth'

export default function LoginPage() {
  const router = useRouter()
  const { isAuthenticated, openSignInPopup, redirectToSignIn } = useAuth()

  useEffect(() => {
    if (isAuthenticated) {
      router.push('/')
    }
  }, [isAuthenticated, router])

  const handlePopupLogin = async () => {
    const ok = await openSignInPopup()
    if (ok) {
      router.push('/')
    }
  }

  return (
    <div className="min-h-screen flex flex-col">
      <main className="flex-1 flex items-center justify-center p-6 relative overflow-hidden">
        <div className="absolute inset-0 bg-gradient-to-br from-purple-900/10 via-black to-pink-900/10"></div>

        <div className="w-full max-w-md relative z-10">
          <div className="glass-effect p-8 rounded-2xl border border-white/10 shadow-2xl text-center space-y-6">
            <div className="w-16 h-16 bg-gradient-to-br from-purple-500 to-pink-500 rounded-xl flex items-center justify-center mx-auto shadow-lg">
              <Lock className="w-8 h-8 text-white" />
            </div>

            <div>
              <h1 className="text-3xl font-bold text-white mb-2">BHIV Samachar SSO</h1>
              <p className="text-gray-400 text-sm">
                Authentication is managed centrally via BHIV Auth (Pravesh / Blackhole ID).
              </p>
            </div>

            <div className="space-y-3">
              <button
                onClick={() => void handlePopupLogin()}
                className="w-full bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-500 hover:to-pink-500 text-white font-semibold py-3.5 rounded-xl shadow-lg transition-all flex items-center justify-center space-x-2"
              >
                <LogIn className="w-5 h-5" />
                <span>Sign In with BHIV Auth</span>
              </button>

              <button
                onClick={() => redirectToSignIn('/')}
                className="w-full bg-white/5 hover:bg-white/10 border border-white/10 text-gray-300 font-medium py-3 rounded-xl transition-all flex items-center justify-center space-x-2 text-sm"
              >
                <span>Open Full BHIV Auth Portal</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
