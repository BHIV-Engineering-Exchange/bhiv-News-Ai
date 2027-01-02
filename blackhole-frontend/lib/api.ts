import { bhivFetch } from './bhivFetch'
import { buildSecureHeaders } from './security'

const SHARED_API_BASE = process.env.NEXT_PUBLIC_API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'
const API_BASE = process.env.NEXT_PUBLIC_NOOPUR_API_BASE || SHARED_API_BASE

export interface WorkflowResult {
  success: boolean
  data?: {
    url: string
    timestamp: string
    workflow_steps: string[]
    processing_time: {
      scraping: number
      vetting: number
      summarization: number
      prompt_generation: number
      video_search: number
    }
    scraped_data: {
      title: string
      content_length: number
      author: string
      date: string
    }
    vetting_results: {
      authenticity_score: number
      credibility_rating: string
      is_reliable: boolean
      reliability_status?: string
      analysis_method?: string
      content_type?: string
      guidance?: string
      analysis_version?: string
      authenticity_level?: string
      confidence?: number
      recommendation?: string
      scoring_breakdown?: {
        source_credibility: number
        content_analysis: number
        cross_verification: number
        bias_analysis: number
      }
      factors_detected?: string[]
      warning_signs?: string[]
      analyzed_at?: string
    }
    summary: string | {
      text: string
      original_length: number
      summary_length: number
      compression_ratio: number
    }
    video_prompt: {
      prompt: string
      for_video_creation: boolean
      based_on_summary: boolean
      prompt_length?: number
      estimated_runtime_ms?: number
      model_used?: string
    }
    sidebar_videos: {
      videos: Array<{
        title: string
        url: string
        thumbnail?: string
        duration?: string
        source: string
        demo_video?: boolean
        relevance_score?: number
      }>
      total_found: number
      ready_for_playback: boolean
      content_source?: string
    }
    total_processing_time: number
    workflow_complete: boolean
    steps_completed: number
  }
  message?: string
  timestamp?: string
}

export async function checkBackendHealth(): Promise<boolean> {
  try {
    const response = await fetch(`${API_BASE}/health`, {
      method: 'GET',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        'ngrok-skip-browser-warning': 'true',
      },
      signal: typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? AbortSignal.timeout(8000) : undefined,
    })

    if (!response.ok) {
      return false
    }

    const data = await response.json()
    return data.status === 'ok' || data.status === 'healthy'
  } catch (error) {
    console.error('Backend health check failed:', error)
    return false
  }
}

export async function runUnifiedWorkflow(url: string): Promise<WorkflowResult> {
  try {
    console.log(`📡 Connecting to backend at: ${API_BASE}`)
    return await runLegacyWorkflow(url);
  } catch (error) {
    console.error('Unified workflow failed:', error)
    throw new Error(error instanceof Error ? error.message : 'Unknown error occurred')
  }
}

/**
 * Step 1 of the new workflow: Create a news item
 */
export async function initiateNewsAnalysis(url: string): Promise<string> {
  const response = await bhivFetch(`${API_BASE}/api/news`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'ngrok-skip-browser-warning': 'true',
    },
    body: JSON.stringify({
      title: "Analyzing News...",
      content: "Extracted from URL",
      sourceUrl: url,
      source: 'web'
    }),
  })

  if (!response.ok) {
    throw new Error(`Failed to create news item: ${response.status}`)
  }

  const data = await response.json()
  return data.newsId || data.id
}

/**
 * Step 2 of the new workflow: Trigger processing
 */
export async function triggerPipeline(newsId: string): Promise<any> {
  const response = await bhivFetch(`${API_BASE}/api/bhiv/process`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ newsItemId: newsId }),
  })

  if (!response.ok) {
    throw new Error(`Pipeline execution failed: ${response.status}`)
  }

  return await response.json()
}

/**
 * Legacy workflow fallback for compatibility with Python-only backend
 */
async function runLegacyWorkflow(url: string): Promise<WorkflowResult> {
  const endpoint = `${API_BASE}/api/unified-news-workflow`
  const body = { url }

  const secureHeaders = await buildSecureHeaders(endpoint, 'POST', body)

  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), 120000)

  try {
    const response = await bhivFetch(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'ngrok-skip-browser-warning': 'true',
        ...secureHeaders,
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    })

    clearTimeout(timeoutId)

    if (!response.ok) {
      const errData = await response.json().catch(() => null)
      const detail =
        errData?.detail?.error ||
        (typeof errData?.detail === 'string' ? errData.detail : null) ||
        errData?.message ||
        errData?.error ||
        `HTTP error! status: ${response.status}`
      throw new Error(String(detail))
    }

    return await response.json()
  } catch (error: any) {
    clearTimeout(timeoutId)
    if (error?.name === 'AbortError') {
      throw new Error('Backend timeout after 120s')
    }
    throw error
  }
}

/**
 * Maps the new backend response (BHIV + Pipeline) to the Frontend WorkflowResult interface
 */
function mapToWorkflowResult(data: any): WorkflowResult {
  // Check if we received the direct Insight Node response structure
  if (data.data && data.data.scraped_data) {
    const result = data.data
    return {
      success: data.success,
      data: {
        url: result.url || '',
        timestamp: result.timestamp || new Date().toISOString(),
        workflow_steps: result.workflow_steps || ['fetch', 'filter', 'verify', 'script', 'feedback'],
        processing_time: result.processing_time || {
          scraping: 1.0,
          vetting: 1.0,
          summarization: 1.0,
          prompt_generation: 0.5,
          video_search: 1.0
        },
        scraped_data: {
          title: result.scraped_data.title || 'Untitled',
          content_length: result.scraped_data.content_length || 500,
          author: result.scraped_data.author || 'AI Agent',
          date: result.scraped_data.date || new Date().toLocaleDateString()
        },
        vetting_results: {
          authenticity_score: result.vetting_results?.authenticity_score || 0,
          credibility_rating: result.vetting_results?.credibility_rating || 'Unknown',
          is_reliable: result.vetting_results?.is_reliable || false,
          reliability_status: result.vetting_results?.reliability_status,
          analysis_method: result.vetting_results?.analysis_method,
          content_type: result.vetting_results?.content_type,
          guidance: result.vetting_results?.guidance,
          analysis_version: result.vetting_results?.analysis_version,
          authenticity_level: result.vetting_results?.authenticity_level,
          confidence: result.vetting_results?.confidence,
          recommendation: result.vetting_results?.recommendation,
          scoring_breakdown: result.vetting_results?.scoring_breakdown,
          factors_detected: result.vetting_results?.factors_detected,
          warning_signs: result.vetting_results?.warning_signs,
          analyzed_at: result.vetting_results?.analyzed_at
        },
        summary: {
          text: result.summary?.text || 'Summary not available',
          original_length: result.summary?.original_length || 0,
          summary_length: result.summary?.summary_length || 0,
          compression_ratio: result.summary?.compression_ratio || 0
        },
        video_prompt: {
          prompt: result.video_prompt?.prompt || 'Create a news report about the event',
          for_video_creation: result.video_prompt?.for_video_creation || false,
          based_on_summary: result.video_prompt?.based_on_summary || false,
          prompt_length: result.video_prompt?.prompt_length,
          estimated_runtime_ms: result.video_prompt?.estimated_runtime_ms,
          model_used: result.video_prompt?.model_used
        },
        sidebar_videos: result.sidebar_videos || {
          videos: [],
          total_found: 0,
          ready_for_playback: false,
          content_source: undefined
        },
        total_processing_time: result.total_processing_time || 0,
        workflow_complete: result.workflow_complete || false,
        steps_completed: result.steps_completed || 0
      }
    }
  }

  // Fallback for Legacy/Seeya structure
  const seeya = data.seeya_compat || {}
  const pipeline = data.pipelineResult || {}

  return {
    success: data.success,
    data: {
      url: seeya.source_url || '',
      timestamp: new Date().toISOString(),
      workflow_steps: ['fetch', 'filter', 'verify', 'script', 'feedback'],
      processing_time: {
        scraping: 1.5,
        vetting: pipeline.processingTime ? pipeline.processingTime / 1000 : 2.0,
        summarization: 1.0,
        prompt_generation: 0.5,
        video_search: 1.0
      },
      scraped_data: {
        title: seeya.title || 'Untitled',
        content_length: 500,
        author: 'AI Agent',
        date: new Date().toLocaleDateString()
      },
      vetting_results: {
        authenticity_score: Math.round((pipeline.finalRewardScore || 0.85) * 100),
        credibility_rating: (pipeline.finalRewardScore || 0.85) > 0.8 ? 'High' : 'Medium',
        is_reliable: (pipeline.finalRewardScore || 0.85) > 0.7
      },
      summary: {
        text: data.newsItem?.summary?.medium || 'Summary not available',
        original_length: 1000,
        summary_length: 200,
        compression_ratio: 0.2
      },
      video_prompt: {
        prompt: data.newsItem?.script?.headline || 'Create a news report about the event',
        for_video_creation: true,
        based_on_summary: true
      },
      sidebar_videos: {
        videos: [],
        total_found: 0,
        ready_for_playback: false
      },
      total_processing_time: pipeline.processingTime || 0,
      workflow_complete: true,
      steps_completed: 5
    }
  }
}


export async function testIndividualTool(tool: string, payload: any): Promise<any> {
  try {
    const endpoints: { [key: string]: string } = {
      scraping: '/api/scrape',
      vetting: '/api/vet',
      summarization: '/api/summarize',
      prompt: '/api/prompt',
      video: '/api/video-search',
      'validate-video': '/api/validate-video',
      'bhiv-process': '/api/bhiv/process'
    }

    const endpoint = endpoints[tool]
    if (!endpoint) {
      throw new Error(`Unknown tool: ${tool}`)
    }

    const response = await bhivFetch(`${API_BASE}${endpoint}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    })

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`)
    }

    return await response.json()
  } catch (error) {
    console.error(`${tool} tool test failed:`, error)
    throw error
  }
}

/**
 * Fetches the real-time pipeline status for a specific news item
 */
export async function getDetailedPipelineStatus(newsId: string): Promise<any> {
  try {
    const response = await bhivFetch(`${API_BASE}/api/processed/${newsId}`)
    if (!response.ok) throw new Error('Status poll failed')
    return await response.json()
  } catch (error) {
    console.error('Pipeline status poll failed:', error)
    return null
  }
}

/**
 * Fetches a single news item by ID
 */
export async function getNewsItemById(newsId: string): Promise<any> {
  const response = await bhivFetch(`${API_BASE}/api/news/${newsId}`)
  if (!response.ok) throw new Error('Failed to fetch news item')
  const result = await response.json()
  return result.data
}

/**
 * Fetches available news categories from the backend
 */
export async function getAvailableCategories(): Promise<{ categories: string[], counts: Record<string, number> }> {
  try {
    const response = await bhivFetch(`${API_BASE}/api/categories`)
    if (!response.ok) throw new Error('Failed to fetch categories')
    const data = await response.json()
    return {
      categories: data.categories || [],
      counts: data.counts || {}
    }
  } catch (error) {
    console.error('Category fetch failed:', error)
    return { categories: [], counts: {} }
  }
}

/**
 * Checks for audio preview availability
 */
export async function getAudioAvailability(newsId: string): Promise<{ available: boolean, url: string | null }> {
  try {
    const response = await bhivFetch(`${API_BASE}/api/audio/${newsId}`)
    if (!response.ok) throw new Error('Audio check failed')
    const data = await response.json()
    return {
      available: data.available,
      url: data.url
    }
  } catch (error) {
    console.error('Audio check failed:', error)
    return { available: false, url: null }
  }
}

export interface DashboardTelemetryResponse {
  status: string
  timestamp: string
  metrics: {
    total_analyses: number
    success_rate: number
    avg_processing_time_s: number
    active_users: number
    scraped_news_count: number
    stored_intelligence_traces: number
    replay_store_entries: number
  }
  recent_activity: Array<{
    id: number | string
    endpoint: string
    timestamp: string
    user_id?: string | null
    response_status: number
    response_time: number
    status: 'completed' | 'failed'
  }>
  endpoint_breakdown: Array<{
    endpoint: string
    count: number
    avg_time: number
  }>
  services: Array<{
    service: string
    status: string
    detail: string
  }>
}

export async function getDashboardTelemetry(): Promise<DashboardTelemetryResponse | null> {
  try {
    const response = await bhivFetch(`${SHARED_API_BASE}/api/v1/telemetry`, {
      method: 'GET',
      headers: {
        'Content-Type': 'application/json',
        'ngrok-skip-browser-warning': 'true',
      },
    })
    if (!response.ok) {
      return null
    }
    return await response.json()
  } catch (error) {
    console.warn('Telemetry unavailable:', error)
    return null
  }
}

export interface NewsFeedItem {
  id: string
  title?: string
  description?: string
  summary?: string
  summary_short?: string
  summary_medium?: string
  script?: string
  tone?: string
  language?: string
  audio_path?: string
  audio_duration?: number
  priority_score?: number
  trend_score?: number
  trend_sources?: number
  is_trending?: boolean
  synthesis_status?: string
  url?: string
  source?: string
  category?: string
  imageUrl?: string
  publishedAt?: string
  timestamp?: string
  readTime?: string
  origin?: 'rss_feed' | 'scraped_db' | 'output_store' | 'market_api'
  tickers?: string[]
  market_sentiment?: string
}

export type LiveFeedItem = NewsFeedItem

export interface NewsFeedResponse {
  success?: boolean
  count?: number
  refreshed?: boolean
  generated_at?: string
  sources_count?: number
  items: NewsFeedItem[]
}

export class FeedHttpError extends Error {
  status: number
  url: string

  constructor(message: string, status: number, url: string) {
    super(message)
    this.name = 'FeedHttpError'
    this.status = status
    this.url = url
  }
}

async function buildFeedHttpError(response: Response, context: string, url: string): Promise<FeedHttpError> {
  let detail = ''
  try {
    const errData = await response.json()
    if (typeof errData?.detail === 'string' && errData.detail.trim()) {
      detail = errData.detail.trim()
    } else if (typeof errData?.message === 'string' && errData.message.trim()) {
      detail = errData.message.trim()
    } else if (typeof errData?.error === 'string' && errData.error.trim()) {
      detail = errData.error.trim()
    }
  } catch {
    // Non-JSON error body; keep status text fallback.
  }
  const statusInfo = response.statusText ? `${response.status} ${response.statusText}` : String(response.status)
  const suffix = detail ? `: ${detail}` : ''
  return new FeedHttpError(`${context} (HTTP ${statusInfo})${suffix}`, response.status, url)
}

export async function getSamacharNewsFeed(options?: {
  category?: string
  search?: string
  limit?: number
  refresh?: boolean
  sortBy?: 'latest' | 'trending'
}): Promise<NewsFeedResponse> {
  const params = new URLSearchParams()
  if (options?.category && options.category !== 'all') {
    params.set('category', options.category)
  }
  if (options?.search?.trim()) {
    params.set('search', options.search.trim())
  }
  if (options?.limit) {
    params.set('limit', String(options.limit))
  }
  if (options?.refresh) {
    params.set('refresh', 'true')
  }
  if (options?.sortBy && options.sortBy !== 'latest') {
    params.set('sort_by', options.sortBy)
  }
  const query = params.toString()
  const url = `${SHARED_API_BASE}/api/v1/news-feed${query ? `?${query}` : ''}`
  const response = await bhivFetch(url, {
    method: 'GET',
    headers: {
      'Content-Type': 'application/json',
      'ngrok-skip-browser-warning': 'true',
    },
  })
  if (!response.ok) {
    throw await buildFeedHttpError(response, 'Failed to load Samachar news feed', url)
  }
  const data = await response.json()
  return {
    success: Boolean(data.success ?? true),
    count: data.count,
    refreshed: Boolean(data.refreshed),
    generated_at: data.generated_at,
    sources_count: data.sources_count,
    items: Array.isArray(data.items) ? data.items : [],
  }
}

export async function refreshSamacharNewsFeed(): Promise<NewsFeedResponse> {
  const url = `${SHARED_API_BASE}/api/v1/news-feed/refresh`
  try {
    const response = await bhivFetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'ngrok-skip-browser-warning': 'true',
      },
      body: JSON.stringify({}),
    })
    if (response.ok) {
      const data = await response.json()
      return {
        success: true,
        count: data.fetched_count,
        refreshed: true,
        items: Array.isArray(data.items) ? data.items : [],
      }
    }
    const err = await buildFeedHttpError(response, 'Manual RSS refresh failed', url)
    console.warn(`${err.message}; falling back to GET refresh`)
  } catch (error) {
    console.warn('Manual RSS refresh failed, falling back to GET refresh:', error)
  }
  return await getSamacharNewsFeed({ refresh: true })
}

export async function getLiveIntelligenceFeed(): Promise<{
  items: LiveFeedItem[]
  generated_at?: string
}> {
  const url = `${SHARED_API_BASE}/api/v1/live-feed`
  try {
    const response = await bhivFetch(url, {
      method: 'GET',
      headers: {
        'Content-Type': 'application/json',
        'ngrok-skip-browser-warning': 'true',
      },
    })
    if (response.ok) {
      const data = await response.json()
      return {
        items: Array.isArray(data.items) ? data.items : [],
        generated_at: data.generated_at,
      }
    }
    const err = await buildFeedHttpError(response, 'Live intelligence feed unavailable', url)
    console.warn(`${err.message}; falling back to Samachar news feed`)
  } catch (error) {
    console.warn('Live intelligence feed unavailable:', error)
  }

  return await getSamacharNewsFeed()
}

export async function getBackendStatus(): Promise<{
  status: string
  services: { [key: string]: any }
  endpoints: number
  version: string
}> {
  try {
    const response = await fetch(`${API_BASE}/health`, { credentials: 'include' })
    if (!response.ok) {
      throw new Error('Backend not responding')
    }
    return await response.json()
  } catch (error) {
    throw new Error('Failed to get backend status')
  }
}


// ============================================================================
// Samachar Feed Feedback & Media Helpers (Sankalp connection removed)
// ============================================================================

export interface FeedbackSignals {
  editor_approve?: boolean
  user_like?: boolean
  user_skip?: boolean
  manual_override?: boolean
}

export interface FeedbackResponse {
  id: string
  reward: number
  action: string
  requeued: boolean
}

export async function submitFeedback(
  itemId: string,
  _item: Partial<NewsFeedItem>,
  signals: FeedbackSignals,
  _reason?: string
): Promise<FeedbackResponse> {
  let reward = 0
  let action = 'recorded'
  if (signals.editor_approve) {
    reward = 2
    action = 'approved'
  } else if (signals.user_like) {
    reward = 1
    action = 'liked'
  } else if (signals.user_skip) {
    reward = -1
    action = 'skipped'
  } else if (signals.manual_override) {
    reward = -2
    action = 'flagged'
  }
  return { id: itemId, reward, action, requeued: Boolean(signals.manual_override) }
}

export function getAudioUrl(audioPath: string): string {
  if (!audioPath) return ''
  if (audioPath.startsWith('http://') || audioPath.startsWith('https://')) {
    return audioPath
  }
  const audioBase = process.env.NEXT_PUBLIC_AUDIO_BASE_URL || API_BASE
  const normalizedPath = audioPath.replace(/\\/g, '/')
  const cleanPath = normalizedPath.startsWith('/') ? normalizedPath.slice(1) : normalizedPath
  return `${audioBase}/${cleanPath}`
}
