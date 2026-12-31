'use client'

import { useState } from 'react'
import { ThumbsUp, ThumbsDown, SkipForward, CheckCircle, Flag, MessageSquare } from 'lucide-react'
import { submitFeedback, type NewsFeedItem, type FeedbackSignals } from '@/lib/api'

interface FeedbackPanelProps {
  newsId: string
  item?: Partial<NewsFeedItem>
  currentFeedback?: {
    likes: number
    skips: number
    flags: number
  }
  onFeedbackSubmit?: (type: string, response?: any) => void
}

export default function FeedbackPanel({ 
  newsId,
  item,
  currentFeedback,
  onFeedbackSubmit 
}: FeedbackPanelProps) {
  const [feedbackGiven, setFeedbackGiven] = useState<string | null>(null)
  const [showToast, setShowToast] = useState(false)
  const [toastMessage, setToastMessage] = useState('')
  const [showFlagForm, setShowFlagForm] = useState(false)
  const [flagReason, setFlagReason] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleFeedback = async (type: 'like' | 'skip' | 'approve' | 'flag') => {
    setIsSubmitting(true)
    
    try {
      // Map frontend feedback types to Sankalp signals
      const signals: FeedbackSignals = {}
      
      if (type === 'approve') {
        signals.editor_approve = true
      } else if (type === 'like') {
        signals.user_like = true
      } else if (type === 'skip') {
        signals.user_skip = true
      } else if (type === 'flag') {
        signals.manual_override = true
      }

      // Record feedback via local client helper (not persisted to backend)
      const response = await submitFeedback(newsId, item || {}, signals)

      // Update local state
      setFeedbackGiven(type)
      
      // Show toast notification indicating local-only recording
      const messages: Record<string, string> = {
        like: `👍 Like recorded locally (backend persistence unavailable)`,
        skip: `⏭️ Skip recorded locally (backend persistence unavailable)`,
        approve: `✅ Approval recorded locally (backend persistence unavailable)`,
        flag: `🚩 Flag recorded locally (backend persistence unavailable)`
      }
      
      setToastMessage(messages[type])
      setShowToast(true)
      setTimeout(() => setShowToast(false), 3000)

      // Store in localStorage for offline sync
      try {
        const offlineActions = JSON.parse(localStorage.getItem('offline_feedback') || '[]')
        offlineActions.push({
          id: newsId,
          type,
          signals,
          timestamp: new Date().toISOString(),
          response
        })
        localStorage.setItem('offline_feedback', JSON.stringify(offlineActions.slice(-100))) // Keep last 100
      } catch (e) {
        console.warn('Failed to store offline feedback:', e)
      }

      // Callback
      if (onFeedbackSubmit) {
        onFeedbackSubmit(type, response)
      }
    } catch (error) {
      console.error('Feedback submission error:', error)
      
      // Store for offline sync if network error
      if (error instanceof Error && error.message.includes('fetch')) {
        try {
          const offlineActions = JSON.parse(localStorage.getItem('offline_feedback') || '[]')
          offlineActions.push({
            id: newsId,
            type,
            signals: type === 'approve' ? { editor_approve: true } :
                    type === 'like' ? { user_like: true } :
                    type === 'skip' ? { user_skip: true } :
                    { manual_override: true },
            timestamp: new Date().toISOString(),
            pending: true
          })
          localStorage.setItem('offline_feedback', JSON.stringify(offlineActions.slice(-100)))
          setToastMessage('📴 Stored locally only (not automatically synced)')
        } catch (e) {
          setToastMessage('❌ Failed to submit feedback')
        }
      } else {
        setToastMessage('❌ Failed to submit feedback')
      }
      
      setShowToast(true)
      setTimeout(() => setShowToast(false), 3000)
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleFlag = async () => {
    if (!flagReason.trim()) {
      setToastMessage('⚠️ Please provide a reason for flagging')
      setShowToast(true)
      setTimeout(() => setShowToast(false), 3000)
      return
    }

    setIsSubmitting(true)
    
    try {
      const signals: FeedbackSignals = { manual_override: true }
      const response = await submitFeedback(newsId, item || {}, signals, flagReason)

      setFeedbackGiven('flag')
      setToastMessage(`🚩 Flag recorded locally (backend persistence unavailable)`)
      setShowToast(true)
      setShowFlagForm(false)
      setFlagReason('')
      setTimeout(() => setShowToast(false), 3000)

      // Store offline
      try {
        const offlineActions = JSON.parse(localStorage.getItem('offline_feedback') || '[]')
        offlineActions.push({
          id: newsId,
          type: 'flag',
          signals,
          reason: flagReason,
          timestamp: new Date().toISOString(),
          response
        })
        localStorage.setItem('offline_feedback', JSON.stringify(offlineActions.slice(-100)))
      } catch (e) {
        console.warn('Failed to store offline flag:', e)
      }

      if (onFeedbackSubmit) {
        onFeedbackSubmit('flag', response)
      }
    } catch (error) {
      console.error('Flag submission error:', error)
      setToastMessage('❌ Failed to submit flag')
      setShowToast(true)
      setTimeout(() => setShowToast(false), 3000)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="glass-effect rounded-xl p-6 border border-white/20">
      {/* Header */}
      <div className="mb-6">
        <h3 className="text-lg font-semibold text-white flex items-center mb-1">
          <MessageSquare className="w-5 h-5 mr-2 text-purple-400" />
          Feedback & Learning
        </h3>
        <p className="text-sm text-gray-400">Recorded locally in browser storage (backend feedback persistence unavailable)</p>
      </div>

      {/* Feedback Actions */}
      <div className="grid grid-cols-2 gap-3 mb-6">
        {/* Like Button */}
        <button
          onClick={() => handleFeedback('like')}
          disabled={isSubmitting || feedbackGiven === 'like'}
          className={`flex flex-col items-center justify-center p-4 rounded-lg border-2 transition-all ${
            feedbackGiven === 'like'
              ? 'border-green-400 bg-green-400/20 text-green-400'
              : 'border-white/20 bg-black/20 hover:border-green-400 hover:bg-green-400/10 text-gray-300'
          } ${isSubmitting ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
        >
          <ThumbsUp className={`w-6 h-6 mb-2 ${feedbackGiven === 'like' ? 'fill-current' : ''}`} />
          <span className="text-sm font-semibold">Like</span>
          {typeof currentFeedback?.likes === 'number' && (
            <span className="text-xs text-gray-500 mt-1">{currentFeedback.likes} votes</span>
          )}
        </button>

        {/* Skip Button */}
        <button
          onClick={() => handleFeedback('skip')}
          disabled={isSubmitting || feedbackGiven === 'skip'}
          className={`flex flex-col items-center justify-center p-4 rounded-lg border-2 transition-all ${
            feedbackGiven === 'skip'
              ? 'border-yellow-400 bg-yellow-400/20 text-yellow-400'
              : 'border-white/20 bg-black/20 hover:border-yellow-400 hover:bg-yellow-400/10 text-gray-300'
          } ${isSubmitting ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
        >
          <SkipForward className="w-6 h-6 mb-2" />
          <span className="text-sm font-semibold">Skip</span>
          {typeof currentFeedback?.skips === 'number' && (
            <span className="text-xs text-gray-500 mt-1">{currentFeedback.skips} skips</span>
          )}
        </button>

        {/* Approve Button */}
        <button
          onClick={() => handleFeedback('approve')}
          disabled={isSubmitting || feedbackGiven === 'approve'}
          className={`flex flex-col items-center justify-center p-4 rounded-lg border-2 transition-all ${
            feedbackGiven === 'approve'
              ? 'border-blue-400 bg-blue-400/20 text-blue-400'
              : 'border-white/20 bg-black/20 hover:border-blue-400 hover:bg-blue-400/10 text-gray-300'
          } ${isSubmitting ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
        >
          <CheckCircle className={`w-6 h-6 mb-2 ${feedbackGiven === 'approve' ? 'fill-current' : ''}`} />
          <span className="text-sm font-semibold">Approve</span>
          <span className="text-xs text-gray-500 mt-1">High quality</span>
        </button>

        {/* Flag Button */}
        <button
          onClick={() => setShowFlagForm(!showFlagForm)}
          disabled={isSubmitting || feedbackGiven === 'flag'}
          className={`flex flex-col items-center justify-center p-4 rounded-lg border-2 transition-all ${
            feedbackGiven === 'flag'
              ? 'border-red-400 bg-red-400/20 text-red-400'
              : 'border-white/20 bg-black/20 hover:border-red-400 hover:bg-red-400/10 text-gray-300'
          } ${isSubmitting ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
        >
          <Flag className={`w-6 h-6 mb-2 ${feedbackGiven === 'flag' ? 'fill-current' : ''}`} />
          <span className="text-sm font-semibold">Flag</span>
          {typeof currentFeedback?.flags === 'number' && (
            <span className="text-xs text-gray-500 mt-1">{currentFeedback.flags} flags</span>
          )}
        </button>
      </div>

      {/* Flag Form */}
      {showFlagForm && (
        <div className="mb-6 p-4 bg-red-500/10 border border-red-500/30 rounded-lg">
          <label className="block text-sm text-white mb-2">Why are you flagging this content?</label>
          <textarea
            value={flagReason}
            onChange={(e) => setFlagReason(e.target.value)}
            placeholder="Misinformation, inappropriate content, spam, etc..."
            className="w-full px-3 py-2 bg-black/40 border border-white/20 rounded-lg text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-red-500 focus:border-transparent text-sm"
            rows={3}
          />
          <div className="flex space-x-2 mt-3">
            <button
              onClick={handleFlag}
              disabled={isSubmitting}
              className="flex-1 px-4 py-2 bg-red-500 hover:bg-red-600 text-white rounded-lg text-sm font-semibold transition-colors disabled:opacity-50"
            >
              Submit Flag
            </button>
            <button
              onClick={() => {
                setShowFlagForm(false)
                setFlagReason('')
              }}
              disabled={isSubmitting}
              className="px-4 py-2 bg-gray-600 hover:bg-gray-700 text-white rounded-lg text-sm font-semibold transition-colors"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Toast Notification */}
      {showToast && (
        <div className="fixed top-4 right-4 z-50 animate-slide-in">
          <div className="bg-gray-900 border border-white/20 rounded-lg shadow-lg px-4 py-3 flex items-center space-x-3">
            <span className="text-white text-sm">{toastMessage}</span>
          </div>
        </div>
      )}
    </div>
  )
}
