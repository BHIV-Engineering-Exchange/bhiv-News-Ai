const SHARED_API_BASE = process.env.NEXT_PUBLIC_API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'
const API_BASE = process.env.NEXT_PUBLIC_NOOPUR_API_BASE || SHARED_API_BASE
const SANKALP_API_BASE = process.env.NEXT_PUBLIC_SANKALP_API_BASE || 'http://localhost:8001'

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
  const timeoutId = setTimeout(() => controller.abort(), 15000)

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
      throw new Error(`HTTP error! status: ${response.status}`)
    }

    return await response.json()
  } catch (error: any) {
    clearTimeout(timeoutId)
    if (error?.name === 'AbortError') {
      throw new Error('Backend timeout after 15s')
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

export interface LiveFeedItem extends Partial<SankalpItem> {
  id: string
  title?: string
  description?: string
  summary?: string
  url?: string
  source?: string
  category?: string
  timestamp?: string
  origin?: 'scraped_db' | 'output_store' | 'sankalp_export'
}

export async function getLiveIntelligenceFeed(): Promise<{
  items: LiveFeedItem[]
  generated_at?: string
  sankalp_snapshot_generated_at?: string | null
}> {
  try {
    const response = await bhivFetch(`${SHARED_API_BASE}/api/v1/live-feed`, {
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
        sankalp_snapshot_generated_at: data.sankalp_snapshot_generated_at ?? null,
      }
    }
  } catch (error) {
    console.warn('Live intelligence feed unavailable:', error)
  }

  return await getSankalpFeed()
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
// Sankalp (Insight Node) API Integration
// ============================================================================

import { bhivFetch } from './bhivFetch'
import { buildSecureHeaders } from './security'

export interface SankalpItem {
  id: string
  script: string
  tone: string
  language: string
  audio_path: string
  priority_score: number
  trend_score: number
  title?: string
  url?: string
  source?: string
  summary_short?: string
  summary_medium?: string
  category?: string
  polarity?: string
  timestamp?: string
  audio_duration?: number
  voice_used?: string
  synthesis_status?: string
  avatar?: string
}

export interface SankalpFeedResponse {
  generated_at?: string
  items: SankalpItem[]
}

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

/**
 * Fetch news feed from Sankalp's weekly report
 * Note: This assumes Sankalp exposes the weekly_report.json via HTTP
 * If not, we'll need to integrate via Noopur or file system
 */
export async function getSankalpFeed(): Promise<SankalpFeedResponse> {
  try {
    // Check if backend is available first
    const isBackendAvailable = await checkBackendHealth()
    if (!isBackendAvailable) {
      // Backend not available, return empty feed silently
      return { items: [] }
    }

    // The running FastAPI backend serves the shared weekly export on port 8000.
    // Keep SANKALP_API_BASE for the separate feedback service on port 8001.
    const url = `${SHARED_API_BASE}/exports/weekly_report.json`
    const secureHeaders = await buildSecureHeaders(url, 'GET')

    // Create abort controller for timeout
    const controller = new AbortController()
    const timeoutId = setTimeout(() => controller.abort(), 5000) // 5 second timeout

    // Try to fetch from weekly_report.json endpoint
    // If Sankalp doesn't expose this, we'll need to adjust
    let response: Response
    try {
      response = await bhivFetch(url, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
          ...secureHeaders,
        },
        signal: controller.signal,
      })
      clearTimeout(timeoutId)
    } catch (fetchError) {
      clearTimeout(timeoutId)
      if (fetchError instanceof Error && fetchError.name === 'AbortError') {
        // Timeout - return empty feed
        return { items: [] }
      }
      throw fetchError
    }

    if (!response.ok) {
      // Fallback: try sample_integration.json
      const fallbackUrl = `${SHARED_API_BASE}/exports/sample_integration.json`
      const fallbackHeaders = await buildSecureHeaders(fallbackUrl, 'GET')
      const fallbackController = new AbortController()
      const fallbackTimeoutId = setTimeout(() => fallbackController.abort(), 5000)

      let fallbackResponse: Response
      try {
        fallbackResponse = await bhivFetch(fallbackUrl, {
          method: 'GET',
          headers: {
            'Content-Type': 'application/json',
            ...fallbackHeaders,
          },
          signal: fallbackController.signal,
        })
        clearTimeout(fallbackTimeoutId)
      } catch (fetchError) {
        clearTimeout(fallbackTimeoutId)
        if (fetchError instanceof Error && fetchError.name === 'AbortError') {
          // Timeout - return empty feed
          return { items: [] }
        }
        throw fetchError
      }

      if (!fallbackResponse.ok) {
        // Silently return empty feed instead of throwing
        return { items: [] }
      }

      const data = await fallbackResponse.json()
      return { items: data.items || [] }
    }

    const data = await response.json()
    return { items: data.items || [], generated_at: data.generated_at }
  } catch (error) {
    // Only log error once to prevent console spam
    if (!(error as any).__logged) {
      console.warn('⚠️ Sankalp feed unavailable (backend may be offline):', error instanceof Error ? error.message : 'Unknown error')
        ; (error as any).__logged = true
    }
    // Return empty feed on error
    return { items: [] }
  }
}

/**
 * Submit feedback to the local orchestrator's feedback system
 */
export async function submitFeedback(
  itemId: string,
  item: Partial<SankalpItem>,
  signals: FeedbackSignals,
  reason?: string
): Promise<FeedbackResponse> {
  return await submitSankalpFeedback(itemId, item, signals, reason)
}

/**
 * Legacy/Microservice feedback fallback
 */
async function submitSankalpFeedback(
  itemId: string,
  item: Partial<SankalpItem>,
  signals: FeedbackSignals,
  reason?: string
): Promise<FeedbackResponse> {
  const url = `${SANKALP_API_BASE}/feedback`
  const body = {
    id: itemId,
    item: item,
    signals,
    ...(reason ? { reason } : {}),
  }
  const secureHeaders = await buildSecureHeaders(url, 'POST', body)

  const response = await bhivFetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...secureHeaders,
    },
    body: JSON.stringify(body),
  })

  if (!response.ok) {
    throw new Error(`HTTP error! status: ${response.status}`)
  }

  return await response.json()
}


/**
 * Requeue an item for reprocessing
 */
export async function requeueItem(itemId: string): Promise<{ id: string; requeued: boolean }> {
  try {
    const url = `${SANKALP_API_BASE}/requeue`
    const body = { id: itemId }
    const secureHeaders = await buildSecureHeaders(url, 'POST', body)

    const response = await bhivFetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...secureHeaders,
      },
      body: JSON.stringify(body),
    })

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`)
    }

    const data = await response.json()
    return data
  } catch (error) {
    console.error('Failed to requeue item:', error)
    throw new Error(error instanceof Error ? error.message : 'Unknown error occurred')
  }
}

/**
 * Get audio URL from audio_path
 */
export function getAudioUrl(audioPath: string): string {
  if (!audioPath) return ''

  // If it's already a full URL, return as is
  if (audioPath.startsWith('http://') || audioPath.startsWith('https://')) {
    return audioPath
  }

  // Construct URL based on the path structure
  // Sankalp paths usually start with 'data/audio/'
  if (audioPath.includes('data/audio')) {
    const audioBase = process.env.NEXT_PUBLIC_SANKALP_API_BASE || process.env.NEXT_PUBLIC_API_URL || 'https://news-ai-1l4d.onrender.com'
    const normalizedPath = audioPath.replace(/\\/g, '/')
    const cleanPath = normalizedPath.startsWith('/') ? normalizedPath.slice(1) : normalizedPath
    return `${audioBase}/${cleanPath}`
  }

  // Noopur paths or default fallback
  const audioBase = process.env.NEXT_PUBLIC_AUDIO_BASE_URL || API_BASE
  // Normalize path (replace backslashes with forward slashes)
  const normalizedPath = audioPath.replace(/\\/g, '/')
  // Remove leading slash if present to avoid double slashes
  const cleanPath = normalizedPath.startsWith('/') ? normalizedPath.slice(1) : normalizedPath

  return `${audioBase}/${cleanPath}`
}
