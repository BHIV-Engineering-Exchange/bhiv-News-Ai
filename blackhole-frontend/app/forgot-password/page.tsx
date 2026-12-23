'use client'

import { useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/lib/auth'

export default function ForgotPasswordPage() {
  const router = useRouter()
  const { isAuthenticated } = useAuth()

  useEffect(() => {
    router.replace(isAuthenticated ? '/' : '/login')
  }, [isAuthenticated, router])

  return null
}
