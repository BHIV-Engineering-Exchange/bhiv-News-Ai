'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import Header from '@/components/Header'
import BackendStatus from '@/components/BackendStatus'
import { checkBackendHealth, getSamacharNewsFeed, type NewsFeedItem } from '@/lib/api'
import { getSavedNews, removeSavedNews } from '@/lib/newsStorage'
import { Search, Filter, TrendingUp, Clock, Globe, Newspaper, Trash2, PlayCircle, X, Trophy, Landmark, Siren, Plane, UtensilsCrossed, RefreshCw } from 'lucide-react'

interface NewsItem {
  id: string
  title: string
  description: string
  url: string
  source: string
  category: string
  imageUrl?: string
  publishedAt: string
  readTime?: string
  isScraped?: boolean
  origin?: 'rss_feed' | 'scraped_db' | 'output_store' | 'market_api'
  tickers?: string[]
  market_sentiment?: string
  trend_score?: number
  trend_sources?: number
  is_trending?: boolean
  relatedVideos?: Array<{
    title?: string
    url?: string
    thumbnail?: string
    duration?: string
    source?: string
  }>
}

export default function Home() {
  const router = useRouter()
  const [backendStatus, setBackendStatus] = useState<'online' | 'offline' | 'checking'>('checking')
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedCategory, setSelectedCategory] = useState('all')
  const [newsItems, setNewsItems] = useState<NewsItem[]>([])
  const [sortBy, setSortBy] = useState<'latest' | 'trending'>('latest')
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [activeVideo, setActiveVideo] = useState<{
    article: NewsItem
    video: NonNullable<NewsItem['relatedVideos']>[number]
  } | null>(null)

  useEffect(() => {
    checkBackend()
    loadNewsFeed()
    const interval = setInterval(checkBackend, 30000)

    // Listen for storage changes to refresh feed when new articles are added
    const handleStorageChange = () => {
      loadNewsFeed()
    }
    window.addEventListener('storage', handleStorageChange)

    // Listen for custom event when articles are saved in same tab
    const handleNewsSaved = (event?: CustomEvent) => {
      console.log('📰 News article saved event received:', event?.detail)
      loadNewsFeed()
    }
    window.addEventListener('newsArticleSaved', handleNewsSaved as EventListener)

    // Also listen for localStorage changes
    const handleStorageUpdate = () => {
      if (localStorage.getItem('newsFeedUpdated')) {
        console.log('📰 Storage update detected, refreshing feed')
        loadNewsFeed()
        localStorage.removeItem('newsFeedUpdated')
      }
    }
    window.addEventListener('storage', handleStorageUpdate)

    // Also check periodically for changes (in case same tab adds articles)
    // Reduced frequency to prevent infinite loops and excessive API calls
    const refreshInterval = setInterval(() => {
      loadNewsFeed()
    }, 30000) // Changed from 3000ms to 30000ms (30 seconds)

    return () => {
      clearInterval(interval)
      clearInterval(refreshInterval)
      window.removeEventListener('storage', handleStorageChange)
      window.removeEventListener('storage', handleStorageUpdate)
      window.removeEventListener('newsArticleSaved', handleNewsSaved as EventListener)
    }
  }, [])

  const checkBackend = async () => {
    try {
      const isHealthy = await checkBackendHealth()
      setBackendStatus(isHealthy ? 'online' : 'offline')
    } catch (error) {
      setBackendStatus('offline')
    }
  }

  const loadNewsFeed = async (forceRefresh = false, nextSort: 'latest' | 'trending' = sortBy) => {
    if (forceRefresh) {
      setIsRefreshing(true)
    }
    let feedItems: NewsItem[] = []
    try {
      const feed = await getSamacharNewsFeed({ refresh: forceRefresh, limit: 80, sortBy: nextSort })
      feedItems = feed.items.map((item: NewsFeedItem) => {
        const descriptionText =
          typeof item.description === 'string' && item.description
            ? item.description
            : (item.summary || item.summary_medium || item.summary_short || '')
        const rawUrl = String(item.url || item.id || '')
        return {
          id: item.id || `item-${Date.now()}-${Math.random()}`,
          title: typeof item.title === 'string' && item.title ? item.title : 'Untitled',
          description: String(descriptionText),
          url: rawUrl,
          source: typeof item.source === 'string' && item.source ? item.source : extractSourceFromUrl(rawUrl),
          category: (item.category || 'general').toLowerCase(),
          imageUrl: item.imageUrl,
          publishedAt: (item.publishedAt || item.timestamp)
            ? formatTimeAgo(String(item.publishedAt || item.timestamp))
            : 'Recently',
          readTime: item.readTime,
          origin: item.origin || 'rss_feed',
          isScraped: item.origin === 'scraped_db',
          tickers: Array.isArray(item.tickers) ? item.tickers : undefined,
          market_sentiment: item.market_sentiment,
          trend_score: item.trend_score,
          trend_sources: item.trend_sources,
          is_trending: Boolean(item.is_trending),
        }
      })
    } catch {
      feedItems = []
    } finally {
      if (forceRefresh) {
        setIsRefreshing(false)
      }
    }

    const saved = mapSavedItemsToNews(await getSavedNews())
    const userScrapedOnly = saved.filter(item => item.isScraped)
    const finalNews =
      nextSort === 'trending'
        ? feedItems
        : mergeByUrl([...feedItems.filter(i => i.isScraped), ...userScrapedOnly, ...feedItems])

    const deleted = JSON.parse(localStorage.getItem('deleted_articles') || '[]')
    const filtered = finalNews.filter(item => !deleted.includes(item.id))

    setNewsItems(filtered)
  }

  const categories = [
    { id: 'all', name: 'All', icon: Globe },
    { id: 'markets', name: 'Markets', icon: TrendingUp },
    { id: 'sports', name: 'Sports', icon: Trophy },
    { id: 'politics', name: 'Politics', icon: Landmark },
    { id: 'technology', name: 'Technology', icon: TrendingUp },
    { id: 'entertainment', name: 'Entertainment', icon: Newspaper },
    { id: 'business', name: 'Business', icon: TrendingUp },
    { id: 'science', name: 'Science', icon: Clock },
    { id: 'health', name: 'Health', icon: Filter },
    { id: 'environment', name: 'Environment', icon: Globe },
    { id: 'education', name: 'Education', icon: Clock },
    { id: 'crime', name: 'Crime', icon: Siren },
    { id: 'travel', name: 'Travel', icon: Plane },
    { id: 'food', name: 'Food', icon: UtensilsCrossed }
  ]

  const filteredNews = newsItems.filter(item => {
    // Safety check: ensure item has required properties
    if (!item || typeof item !== 'object') return false

    const matchesCategory =
      selectedCategory === 'all' ||
      item.category === selectedCategory ||
      (selectedCategory === 'business' && item.category === 'markets')
    const title = String(item.title || '')
    const description = String(item.description || '')
    const matchesSearch = title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      description.toLowerCase().includes(searchQuery.toLowerCase())
    return matchesCategory && matchesSearch
  })

  const handleAnalyzeArticle = (url: string) => {
    // Navigate to analyze page with the URL pre-filled
    router.push(`/analyze?url=${encodeURIComponent(url)}`)
  }

  const handleNewsCardClick = (news: NewsItem) => {
    if (news.isScraped && news.relatedVideos && news.relatedVideos.length > 0) {
      setActiveVideo({ article: news, video: news.relatedVideos[0] })
      return
    }
    handleAnalyzeArticle(news.url)
  }

  const handleRemoveArticle = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation()
    if (confirm('Remove this article from your feed?')) {
      setNewsItems(newsItems.filter(item => item.id !== id))
      const article = newsItems.find(item => item.id === id)
      if (article?.isScraped) {
        await removeSavedNews(id)
      }
      // Store deleted IDs to filter them out on reload
      const deleted = JSON.parse(localStorage.getItem('deleted_articles') || '[]')
      deleted.push(id)
      localStorage.setItem('deleted_articles', JSON.stringify(deleted))
    }
  }

  return (
    <div className="min-h-screen">
      <Header backendStatus={backendStatus} />

      <main className="container mx-auto px-6 py-8">
        <BackendStatus status={backendStatus} onRetry={checkBackend} />

        {/* Page Header */}
        <div className="mb-8">
          <div className="flex items-center space-x-3 mb-4">
            <Newspaper className="w-10 h-10 text-purple-400" />
            <h1 className="text-4xl font-bold text-white">News Feed</h1>
            {newsItems.filter(item => item.isScraped).length > 0 && (
              <span className="px-3 py-1 bg-green-500/20 text-green-400 rounded-full text-sm font-semibold">
                {newsItems.filter(item => item.isScraped).length} Scraped
              </span>
            )}
          </div>
          <p className="text-gray-400 text-lg">
            Browse the latest news from trusted sources worldwide. Scraped articles appear first. Click any article to analyze it with AI.
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button
              onClick={() => void loadNewsFeed(true)}
              disabled={isRefreshing}
              className="inline-flex items-center space-x-2 px-3 py-1.5 bg-purple-600/30 hover:bg-purple-600/50 border border-purple-400/40 rounded-lg text-xs font-medium text-purple-200 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
              <span>{isRefreshing ? 'Refreshing RSS...' : 'Refresh Feed'}</span>
            </button>
            <div className="inline-flex rounded-lg border border-white/15 bg-black/40 p-0.5">
              <button
                onClick={() => {
                  setSortBy('latest')
                  void loadNewsFeed(false, 'latest')
                }}
                className={`px-3 py-1 rounded-md text-xs font-medium transition-colors ${
                  sortBy === 'latest'
                    ? 'bg-purple-500 text-white'
                    : 'text-gray-300 hover:text-white'
                }`}
              >
                Latest
              </button>
              <button
                onClick={() => {
                  setSortBy('trending')
                  void loadNewsFeed(false, 'trending')
                }}
                className={`inline-flex items-center space-x-1 px-3 py-1 rounded-md text-xs font-medium transition-colors ${
                  sortBy === 'trending'
                    ? 'bg-gradient-to-r from-orange-500 to-pink-500 text-white'
                    : 'text-gray-300 hover:text-white'
                }`}
              >
                <TrendingUp className="w-3.5 h-3.5" />
                <span>Trending</span>
              </button>
            </div>
            <button
              onClick={async () => {
                if (confirm('Clear all saved news?')) {
                  const articles = await getSavedNews()
                  for (const article of articles) {
                    await removeSavedNews(article.id)
                  }
                  localStorage.removeItem('deleted_articles')
                  window.location.reload()
                }
              }}
              className="text-xs text-red-400 hover:text-red-300 underline"
            >
              Clear All Saved Data
            </button>
          </div>
        </div>

        {/* Search Bar */}
        <div className="mb-6">
          <div className="relative">
            <Search className="absolute left-4 top-1/2 transform -translate-y-1/2 text-gray-400 w-5 h-5" />
            <input
              type="text"
              placeholder="Search news articles..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-12 pr-4 py-4 bg-black/40 border border-white/20 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-purple-500 focus:border-transparent transition-all"
            />
          </div>
        </div>

        {/* Category Filter */}
        <div className="mb-8 overflow-x-auto">
          <div className="flex space-x-3 pb-2">
            {categories.map((category) => (
              <button
                key={category.id}
                onClick={() => setSelectedCategory(category.id)}
                className={`flex items-center space-x-2 px-4 py-2 rounded-lg font-medium transition-all whitespace-nowrap ${selectedCategory === category.id
                  ? 'bg-gradient-to-r from-purple-500 to-pink-500 text-white'
                  : 'bg-black/40 text-gray-300 hover:bg-black/60 border border-white/10'
                  }`}
              >
                <category.icon className="w-4 h-4" />
                <span>{category.name}</span>
              </button>
            ))}
          </div>
        </div>

        {/* News Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {filteredNews.map((news) => (
            <div
              key={news.id}
              className="glass-effect rounded-xl overflow-hidden border border-white/20 hover:border-purple-400/50 transition-all duration-300 hover:scale-105 cursor-pointer group"
              onClick={() => handleNewsCardClick(news)}
            >
              {/* Image */}
              <div className="relative h-48 overflow-hidden bg-gradient-to-br from-purple-900/20 to-pink-900/20">
                {news.imageUrl ? (
                  <>
                    <img
                      src={news.imageUrl}
                      alt={news.title}
                      className="w-full h-full object-cover group-hover:scale-110 transition-transform duration-300"
                      onError={(e) => {
                        // Fallback to gradient background if image fails to load
                        const target = e.target as HTMLImageElement
                        target.style.display = 'none'
                      }}
                    />
                    <div className="absolute top-3 left-3">
                      <span className="px-3 py-1 bg-purple-500/90 text-white text-xs font-semibold rounded-full backdrop-blur-sm capitalize">
                        {news.category || 'general'}
                      </span>
                    </div>
                  </>
                ) : (
                  <div className="w-full h-full flex items-center justify-center">
                    <div className="text-center p-4">
                      <Newspaper className="w-12 h-12 text-purple-400/50 mx-auto mb-2" />
                      <div className="absolute top-3 left-3">
                        <span className="px-3 py-1 bg-purple-500/90 text-white text-xs font-semibold rounded-full backdrop-blur-sm capitalize">
                          {news.category || 'general'}
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Content */}
              <div className="p-5">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center space-x-2">
                    <span className="text-sm text-purple-400 font-medium">{news.source}</span>
                    <span className="px-2 py-0.5 bg-blue-500/20 text-blue-400 text-xs font-semibold rounded-full capitalize">
                      {news.category || 'general'}
                    </span>
                  </div>
                  <div className="flex items-center space-x-2">
                    <span className="text-xs text-gray-500">{news.publishedAt}</span>
                    <button
                      onClick={(e) => {
                        console.log('🗑️ Delete button clicked for:', news.id, news.title)
                        handleRemoveArticle(news.id, e)
                      }}
                      className="p-1 hover:bg-red-500/20 rounded transition-colors"
                      title="Remove from feed"
                    >
                      <Trash2 className="w-3 h-3 text-red-400" />
                    </button>
                  </div>
                </div>

                <h3 className="text-lg font-bold text-white mb-2 line-clamp-2 group-hover:text-purple-300 transition-colors">
                  {news.title}
                </h3>

                <p className="text-gray-400 text-sm mb-4 line-clamp-3">
                  {news.description}
                </p>

                {((news.is_trending && (news.trend_sources ?? 0) >= 2) || (news.tickers && news.tickers.length > 0) || news.market_sentiment) && (
                  <div className="flex flex-wrap items-center gap-1.5 mb-4">
                    {news.is_trending && (news.trend_sources ?? 0) >= 2 && (
                      <span className="px-2 py-0.5 text-xs font-semibold rounded-full bg-orange-500/20 text-orange-300 border border-orange-500/30">
                        Trending · {news.trend_sources} sources
                      </span>
                    )}
                    {news.market_sentiment && (
                      <span
                        className={`px-2 py-0.5 text-xs font-semibold rounded-full capitalize ${
                          news.market_sentiment === 'bullish'
                            ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                            : news.market_sentiment === 'bearish'
                              ? 'bg-red-500/20 text-red-300 border border-red-500/30'
                              : 'bg-gray-500/20 text-gray-300 border border-gray-500/30'
                        }`}
                      >
                        {news.market_sentiment}
                      </span>
                    )}
                    {news.tickers?.slice(0, 3).map((ticker) => (
                      <span
                        key={ticker}
                        className="px-2 py-0.5 text-xs font-mono bg-purple-500/15 text-purple-300 border border-purple-400/30 rounded"
                      >
                        ${ticker}
                      </span>
                    ))}
                  </div>
                )}

                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-3">
                    {news.readTime && (
                      <span className="text-xs text-gray-500">{news.readTime}</span>
                    )}
                  </div>
                  <div className="flex items-center space-x-3">
                    {news.isScraped && news.relatedVideos?.length ? (
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          handleNewsCardClick(news)
                        }}
                        className="text-sm text-pink-400 hover:text-pink-300 font-semibold flex items-center group/btn"
                      >
                        <PlayCircle className="w-4 h-4 mr-1" />
                        Watch Video
                        <span className="ml-1 group-hover/btn:translate-x-1 transition-transform">▶</span>
                      </button>
                    ) : (
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          handleAnalyzeArticle(news.url)
                        }}
                        className="text-sm text-purple-400 hover:text-purple-300 font-semibold flex items-center group/btn"
                      >
                        Analyze with AI
                        <span className="ml-1 group-hover/btn:translate-x-1 transition-transform">→</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Empty State */}
        {filteredNews.length === 0 && (
          <div className="text-center py-16">
            <Search className="w-16 h-16 text-gray-600 mx-auto mb-4" />
            <h3 className="text-xl font-semibold text-gray-400 mb-2">No articles found</h3>
            <p className="text-gray-500">Try adjusting your search or filter criteria</p>
          </div>
        )}

        {/* Stats Footer */}
        <div className="mt-12 glass-effect rounded-xl p-6 border border-white/20">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-6 text-center">
            <div>
              <div className="text-3xl font-bold text-purple-400 mb-2">{newsItems.length}</div>
              <div className="text-gray-400">Total Articles</div>
            </div>
            <div>
              <div className="text-3xl font-bold text-green-400 mb-2">
                {newsItems.filter(item => item.isScraped).length}
              </div>
              <div className="text-gray-400">Scraped Articles</div>
            </div>
            <div>
              <div className="text-3xl font-bold text-pink-400 mb-2">{categories.length - 1}</div>
              <div className="text-gray-400">Categories</div>
            </div>
            <div>
              <div className="text-3xl font-bold text-blue-400 mb-2">24/7</div>
              <div className="text-gray-400">Live Updates</div>
            </div>
          </div>
        </div>
      </main>

      {/* Video Modal */}
      {activeVideo && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <div className="bg-gray-900 rounded-2xl shadow-2xl w-full max-w-4xl border border-white/10">
            <div className="flex items-center justify-between border-b border-white/10 px-6 py-4">
              <div>
                <p className="text-sm text-purple-300 uppercase tracking-wide">Related Video</p>
                <h3 className="text-xl font-bold text-white">{activeVideo.article.title}</h3>
                <p className="text-gray-400 text-sm">
                  Source: {activeVideo.video.source || 'YouTube'}
                </p>
              </div>
              <button
                className="p-2 rounded-full bg-white/10 hover:bg-white/20 transition-colors"
                onClick={() => setActiveVideo(null)}
              >
                <X className="w-5 h-5 text-white" />
              </button>
            </div>

            <div className="p-6">
              <div className="relative w-full pb-[56.25%] rounded-xl overflow-hidden border border-white/10">
                {getVideoEmbedUrl(activeVideo.video.url) ? (
                  <iframe
                    src={getVideoEmbedUrl(activeVideo.video.url)!}
                    className="absolute inset-0 w-full h-full"
                    allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                    allowFullScreen
                    title={activeVideo.video.title || 'Related video'}
                  />
                ) : (
                  <div className="absolute inset-0 flex flex-col items-center justify-center bg-black/50 text-white space-y-4">
                    <p className="text-center px-6">
                      Unable to embed this video. Open it directly to view.
                    </p>
                    <a
                      href={activeVideo.video.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="px-4 py-2 bg-purple-500 rounded-full font-semibold hover:bg-purple-600 transition-colors"
                    >
                      Open Video
                    </a>
                  </div>
                )}
              </div>

              {/* Article Description */}
              {activeVideo.article.description && (
                <div className="mt-6 p-4 bg-white/5 rounded-xl border border-white/10">
                  <h4 className="text-sm font-semibold text-purple-300 uppercase tracking-wide mb-2">
                    Article Summary
                  </h4>
                  <p className="text-gray-300 text-sm leading-relaxed">
                    {activeVideo.article.description}
                  </p>
                </div>
              )}

              <div className="mt-6 flex flex-wrap gap-3 justify-between">
                <div className="text-sm text-gray-400 flex flex-col">
                  {activeVideo.video.title && (
                    <span className="text-white font-semibold">{activeVideo.video.title}</span>
                  )}
                  {activeVideo.video.duration && <span>Duration: {activeVideo.video.duration}</span>}
                </div>
                <div className="flex items-center gap-3">
                  <button
                    onClick={() => handleAnalyzeArticle(activeVideo.article.url)}
                    className="px-4 py-2 bg-purple-500/20 text-purple-300 rounded-full border border-purple-400/50 hover:bg-purple-500/30 transition-colors"
                  >
                    Analyze Article
                  </button>
                  <a
                    href={activeVideo.video.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="px-4 py-2 bg-white/10 text-white rounded-full border border-white/20 hover:bg-white/20 transition-colors"
                  >
                    Open on {activeVideo.video.source || 'YouTube'}
                  </a>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function getVideoEmbedUrl(url?: string) {
  if (!url) return null
  const youtubeMatch = url.match(/(?:youtube\.com\/watch\?v=|youtu\.be\/)([A-Za-z0-9_-]+)/)
  if (youtubeMatch) {
    return `https://www.youtube.com/embed/${youtubeMatch[1]}?autoplay=1`
  }
  return null
}

function extractSourceFromUrl(url: string): string {
  try {
    const urlObj = new URL(url)
    const hostname = urlObj.hostname
    const source = hostname
      .replace(/^www\./, '')
      .split('.')
      .slice(0, -1)
      .join(' ')
      .split(' ')
      .map(word => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ')
    return source || 'Unknown Source'
  } catch {
    return 'Unknown Source'
  }
}

function formatTimeAgo(timestamp: string): string {
  try {
    const date = new Date(timestamp)
    const now = new Date()
    const seconds = Math.floor((now.getTime() - date.getTime()) / 1000)

    if (seconds < 60) return 'Just now'
    if (seconds < 3600) return `${Math.floor(seconds / 60)} minutes ago`
    if (seconds < 86400) return `${Math.floor(seconds / 3600)} hours ago`
    if (seconds < 604800) return `${Math.floor(seconds / 86400)} days ago`

    return date.toLocaleDateString()
  } catch {
    return 'Recently'
  }
}

function mapSavedItemsToNews(items: any[]): NewsItem[] {
  return items.map(item => {
    const rawOrigin = item.origin
    const isUserScraped =
      typeof item.id === 'string' &&
      !item.id.startsWith('rss_') &&
      rawOrigin !== 'rss_feed' &&
      rawOrigin !== 'market_api'
    const rawTs = typeof item.publishedAt === 'string' ? item.publishedAt : ''
    const formattedTs =
      rawTs && !Number.isNaN(Date.parse(rawTs))
        ? formatTimeAgo(rawTs)
        : rawTs || 'Recently'
    return {
      id: item.id || `item-${Date.now()}-${Math.random()}`,
      title: typeof item.title === 'string' ? item.title : 'Untitled',
      description: typeof item.description === 'string' ? item.description :
        (typeof item.description === 'object' && (item.description as any)?.text) ? (item.description as any).text :
          'No description available',
      url: String(item.url || item.id || ''),
      source: typeof item.source === 'string' ? item.source : extractSourceFromUrl(String(item.id || '')),
      category: typeof item.category === 'string' ? item.category : 'general',
      imageUrl: item.imageUrl,
      publishedAt: formattedTs,
      readTime: typeof item.readTime === 'string' ? item.readTime : undefined,
      isScraped: isUserScraped,
      origin: rawOrigin || (isUserScraped ? 'scraped_db' : 'rss_feed'),
      tickers: Array.isArray(item.tickers) ? item.tickers : undefined,
      market_sentiment: typeof item.market_sentiment === 'string' ? item.market_sentiment : undefined,
      relatedVideos: item.relatedVideos
    }
  })
}

function mergeByUrl(items: NewsItem[]): NewsItem[] {
  const seen = new Set<string>()
  const merged: NewsItem[] = []
  for (const item of items) {
    const key = item.url || item.id
    if (!seen.has(key)) {
      seen.add(key)
      merged.push(item)
    }
  }
  return merged
}
