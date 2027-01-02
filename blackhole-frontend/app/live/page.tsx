'use client'

import { useState, useEffect } from 'react'
import Header from '../../components/Header'
import BackendStatus from '../../components/BackendStatus'
import LiveFeedViewer from '../../components/LiveFeedViewer'
import TTSPlayer from '../../components/TTSPlayer'
import PipelineViewer from '../../components/PipelineViewer'
import AIInsights from '../../components/AIInsights'
import FeedbackPanel from '../../components/FeedbackPanel'
import { checkBackendHealth, getDetailedPipelineStatus, getLiveIntelligenceFeed, type LiveFeedItem } from '../../lib/api'
import { Filter, LayoutGrid } from 'lucide-react'
import { useWebSocket } from '../../hooks/useWebSocket'

function mapFeedItem(item: LiveFeedItem) {
  const timestamp = typeof item.timestamp === 'string' && item.timestamp.trim()
    ? item.timestamp.trim()
    : undefined
  const url = typeof item.url === 'string' && item.url.trim()
    ? item.url.trim()
    : undefined
  const synthesisStatus = typeof item.synthesis_status === 'string' && item.synthesis_status.trim()
    ? item.synthesis_status.trim()
    : undefined

  return {
    id: item.id,
    title: item.title || 'Untitled article',
    source: item.source || 'Unknown source',
    category: item.category || 'general',
    origin: item.origin,
    status: undefined,
    timestamp,
    summary: item.summary_medium || item.summary_short || item.summary || item.description || item.script || '',
    url,
    priority_score: item.priority_score,
    trend_score: item.trend_score,
    audioDuration: item.audio_duration,
    synthesisStatus,
  }
}

function isValidHttpUrl(value?: string): value is string {
  if (!value) return false
  try {
    const parsed = new URL(value)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

export default function LiveDashboard() {
  const [backendStatus, setBackendStatus] = useState<'online' | 'offline' | 'checking'>('checking')
  const [newsItems, setNewsItems] = useState<any[]>([])
  const [selectedItem, setSelectedItem] = useState<any | null>(null)
  const [selectedCategory, setSelectedCategory] = useState('all')
  const [categories, setCategories] = useState<any[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [feedError, setFeedError] = useState<string | null>(null)

  // Optional WebSocket integration (only active when NEXT_PUBLIC_WS_URL is explicitly configured)
  const wsUrl = process.env.NEXT_PUBLIC_WS_URL || null
  const { lastMessage, status: wsStatus } = useWebSocket(wsUrl)

  useEffect(() => {
    if (lastMessage) {
      const { type, data } = lastMessage
      console.log('📡 Live Dashboard WS Message:', type, data)

      if (type === 'bhiv_status_update' || type === 'news_published') {
        const newsId = data.newsItemId || data.id

        // Update the list
        setNewsItems(prevItems => prevItems.map(item => {
          if (item.id === newsId || item._id === newsId) {
            return {
              ...item,
              status: data.status || item.status,
              // If we have more detailed info, update it
              ...data.article
            }
          }
          return item
        }))

        // Update selected item if it's the one that changed
        if (selectedItem && (selectedItem.id === newsId || selectedItem._id === newsId)) {
          // If it's a major update, we might want to refetch or just patch
          setSelectedItem((prev: any) => ({
            ...prev,
            status: data.status || prev.status,
            ...data.article
          }))

          // Also fetch detailed pipeline status to update PipelineViewer
          fetchDetailedStatus(newsId)
        }
      }
    }
  }, [lastMessage])

  const fetchDetailedStatus = async (id: string) => {
    const status = await getDetailedPipelineStatus(id)
    if (status && status.success) {
      setSelectedItem((prev: any) => {
        if (prev && (prev.id === id || prev._id === id)) {
          return { ...prev, pipeline: status.pipeline }
        }
        return prev
      })
    }
  }

  useEffect(() => {
    checkBackend()
    loadNews()

    const interval = setInterval(checkBackend, 30000)
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    loadNews()
  }, [selectedCategory])

  const checkBackend = async () => {
    try {
      const isHealthy = await checkBackendHealth()
      setBackendStatus(isHealthy ? 'online' : 'offline')
    } catch (error) {
      setBackendStatus('offline')
    }
  }

  const loadNews = async () => {
    setIsLoading(true)
    setFeedError(null)
    try {
      const feed = await getLiveIntelligenceFeed()
      const hasBackendMetadata =
        Boolean(feed.generated_at) ||
        Boolean('success' in feed && (feed as { success?: boolean }).success)
      if (feed.items.length === 0 && !hasBackendMetadata) {
        setNewsItems([])
        setCategories([])
        setSelectedItem(null)
        setFeedError('Unable to load the live intelligence feed. Please check backend connectivity and try again.')
        return
      }

      const mappedItems = feed.items.map(mapFeedItem)
      const categoryCounts = mappedItems.reduce<Record<string, number>>((counts, item) => {
        counts[item.category] = (counts[item.category] || 0) + 1
        return counts
      }, {})

      setCategories([
        { id: 'all', name: 'All', count: mappedItems.length },
        ...Object.entries(categoryCounts).map(([id, count]) => ({
          id,
          name: id.charAt(0).toUpperCase() + id.slice(1),
          count
        }))
      ])

      const filteredItems = selectedCategory === 'all'
        ? mappedItems
        : mappedItems.filter(item => item.category === selectedCategory)
      setNewsItems(filteredItems)

      // Auto-select the first item if none is selected or it is no longer visible.
      if (filteredItems.length > 0 && (!selectedItem || !filteredItems.some(item => item.id === selectedItem.id))) {
        setSelectedItem(filteredItems[0])
      } else if (filteredItems.length === 0) {
        setSelectedItem(null)
      }
    } catch (error) {
      console.error('Failed to load news:', error)
      setNewsItems([])
      setCategories([])
      setSelectedItem(null)
      setFeedError(
        error instanceof Error && error.message
          ? error.message
          : 'Failed to fetch live intelligence feed from the backend.'
      )
    } finally {
      setIsLoading(false)
    }
  }

  const handleFeedbackSubmit = async (type: string, response?: any) => {
    console.log('📝 Feedback recorded locally:', type, response)
  }

  const handleItemSelect = async (item: any) => {
    setSelectedItem(item)
  }

  return (
    <div className="min-h-screen">
      <Header backendStatus={backendStatus} />

      <main className="container mx-auto px-6 py-8">
        <BackendStatus status={backendStatus} onRetry={checkBackend} />

        {/* Page Header */}
        <div className="mb-8">
          <div className="flex items-center justify-between">
            <div>
              <div className="flex items-center space-x-3 mb-2">
                <LayoutGrid className="w-10 h-10 text-purple-400" />
                <h1 className="text-4xl font-bold text-white">Live Dashboard</h1>
                <span className={`px-3 py-1 rounded-full text-sm font-semibold flex items-center ${
                  wsStatus === 'open'
                    ? 'bg-green-500/20 text-green-400'
                    : 'bg-blue-500/20 text-blue-300'
                }`}>
                  <span className={`w-2 h-2 rounded-full mr-2 ${
                    wsStatus === 'open' ? 'bg-green-400 animate-pulse' : 'bg-blue-400'
                  }`}></span>
                  {wsStatus === 'open' ? 'Live Stream' : 'API Polling'}
                </span>
              </div>
              <p className="text-gray-400 text-lg">
                Real-time AI-powered news processing pipeline
              </p>
            </div>
          </div>
        </div>

        {/* Category Filter */}
        <div className="mb-6">
          <div className="flex items-center space-x-2 mb-3">
            <Filter className="w-5 h-5 text-gray-400" />
            <span className="text-sm text-gray-400 font-medium">Filter by Category</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {categories.map((category) => (
              <button
                key={category.id}
                onClick={() => setSelectedCategory(category.id)}
                className={`px-4 py-2 rounded-lg font-medium transition-all ${selectedCategory === category.id
                  ? 'bg-gradient-to-r from-purple-500 to-pink-500 text-white'
                  : 'bg-black/40 text-gray-300 hover:bg-black/60 border border-white/10'
                  }`}
              >
                {category.name}
                <span className="ml-2 text-xs opacity-70">({category.count})</span>
              </button>
            ))}
          </div>
        </div>

        {/* Feed Error Banner */}
        {feedError && (
          <div
            role="alert"
            className="mb-6 bg-red-500/15 border border-red-500/40 rounded-lg p-4 flex items-center justify-between gap-4"
          >
            <p className="text-sm text-red-200">{feedError}</p>
            <button
              onClick={loadNews}
              disabled={isLoading}
              className="px-4 py-2 bg-red-500/30 hover:bg-red-500/50 text-red-100 rounded-lg text-sm font-medium transition-colors disabled:opacity-50"
            >
              Retry Feed
            </button>
          </div>
        )}

        {/* Main Content Grid */}
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          {/* Left Column - Live Feed */}
          <div className="xl:col-span-1">
            <LiveFeedViewer
              items={newsItems}
              onItemSelect={handleItemSelect}
              selectedId={selectedItem?.id}
              error={feedError}
              onRetry={loadNews}
            />
          </div>

          {/* Right Column - Details */}
          <div className="xl:col-span-2 space-y-6">
            {selectedItem ? (
              <>
                {/* Article Header */}
                <div className="glass-effect rounded-xl p-6 border border-white/20">
                  <div className="flex items-start justify-between mb-4">
                    <div className="flex-1">
                      <div className="flex items-center space-x-2 mb-3">
                        <span className="px-3 py-1 bg-purple-500/20 text-purple-400 rounded-full text-xs font-semibold">
                          {selectedItem.category}
                        </span>
                        <span className="text-sm text-gray-500">{selectedItem.source}</span>
                      </div>
                      <h2 className="text-2xl font-bold text-white mb-3">
                        {selectedItem.title}
                      </h2>
                      {selectedItem.summary && (
                        <p className="text-gray-300 leading-relaxed">
                          {selectedItem.summary}
                        </p>
                      )}
                    </div>
                  </div>

                  {isValidHttpUrl(selectedItem.url) && (
                    <a
                      href={selectedItem.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-sm text-purple-400 hover:text-purple-300 transition-colors"
                    >
                      View Original Article →
                    </a>
                  )}
                </div>

                {/* Pipeline Viewer */}
                {selectedItem.pipeline && (
                  <PipelineViewer pipeline={selectedItem.pipeline} />
                )}

                {/* TTS Player */}
                {selectedItem.audioUrl && (
                  <TTSPlayer
                    audioUrl={selectedItem.audioUrl}
                    title={selectedItem.title}
                    duration={selectedItem.audioDuration}
                    newsId={selectedItem.id}
                  />
                )}

                {/* AI Insights */}
                {selectedItem.insights && (
                  <AIInsights insights={selectedItem.insights} />
                )}

                {/* Feedback Panel */}
                <FeedbackPanel
                  newsId={selectedItem.id}
                  currentFeedback={selectedItem.feedback}
                  onFeedbackSubmit={handleFeedbackSubmit}
                />
              </>
            ) : feedError ? (
              <div className="glass-effect rounded-xl p-12 border border-red-500/30 text-center">
                <LayoutGrid className="w-16 h-16 text-red-400/70 mx-auto mb-4" />
                <h3 className="text-xl font-semibold text-red-300 mb-2">
                  Feed unavailable
                </h3>
                <p className="text-gray-400 mb-4">
                  {feedError}
                </p>
                <button
                  onClick={loadNews}
                  disabled={isLoading}
                  className="px-4 py-2 bg-purple-500/20 hover:bg-purple-500/40 text-purple-200 rounded-lg text-sm font-medium transition-colors disabled:opacity-50"
                >
                  Retry
                </button>
              </div>
            ) : (
              <div className="glass-effect rounded-xl p-12 border border-white/20 text-center">
                <LayoutGrid className="w-16 h-16 text-gray-600 mx-auto mb-4" />
                <h3 className="text-xl font-semibold text-gray-400 mb-2">
                  {newsItems.length === 0 ? 'No feed items available' : 'Select a news item'}
                </h3>
                <p className="text-gray-500">
                  {newsItems.length === 0
                    ? 'The backend returned an empty live feed.'
                    : 'Choose an article from the feed to view details, insights, and controls'}
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Loading State */}
        {isLoading && (
          <div className="fixed inset-0 bg-black/50 backdrop-blur-sm flex items-center justify-center z-50">
            <div className="glass-effect rounded-xl p-8 text-center">
              <div className="w-12 h-12 border-4 border-purple-400 border-t-transparent rounded-full animate-spin mx-auto mb-4"></div>
              <p className="text-white font-semibold">Loading news items...</p>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
