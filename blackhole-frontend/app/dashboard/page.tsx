'use client'

import { useState, useEffect, useCallback } from 'react'
import Header from '../../components/Header'
import BackendStatus from '../../components/BackendStatus'
import {
  checkBackendHealth,
  getDashboardTelemetry,
  type DashboardTelemetryResponse,
} from '../../lib/api'
import { Activity, Clock, Users, TrendingUp, FileText, Shield, RefreshCw } from 'lucide-react'

function formatRelativeTime(isoTimestamp: string): string {
  const parsed = Date.parse(isoTimestamp)
  if (Number.isNaN(parsed)) return isoTimestamp
  const diffSec = Math.max(0, Math.floor((Date.now() - parsed) / 1000))
  if (diffSec < 60) return `${diffSec}s ago`
  const diffMin = Math.floor(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) return `${diffHr}h ago`
  return `${Math.floor(diffHr / 24)}d ago`
}

export default function Dashboard() {
  const [backendStatus, setBackendStatus] = useState<'online' | 'offline' | 'checking'>('checking')
  const [telemetry, setTelemetry] = useState<DashboardTelemetryResponse | null>(null)
  const [isLoadingTelemetry, setIsLoadingTelemetry] = useState(true)

  const loadTelemetry = useCallback(async () => {
    try {
      const isHealthy = await checkBackendHealth()
      setBackendStatus(isHealthy ? 'online' : 'offline')
      if (isHealthy) {
        const data = await getDashboardTelemetry()
        setTelemetry(data)
      } else {
        setTelemetry(null)
      }
    } catch {
      setBackendStatus('offline')
      setTelemetry(null)
    } finally {
      setIsLoadingTelemetry(false)
    }
  }, [])

  useEffect(() => {
    void loadTelemetry()
    const interval = setInterval(() => void loadTelemetry(), 30000)
    return () => clearInterval(interval)
  }, [loadTelemetry])

  const metrics = telemetry?.metrics
  const stats = [
    {
      label: 'Recorded API Calls (7d)',
      value: metrics ? String(metrics.total_analyses) : '—',
      icon: FileText,
      color: 'text-blue-400',
    },
    {
      label: 'Success Rate',
      value: metrics ? `${metrics.success_rate}%` : '—',
      icon: TrendingUp,
      color: 'text-green-400',
    },
    {
      label: 'Avg Response Time',
      value: metrics ? `${metrics.avg_processing_time_s}s` : '—',
      icon: Clock,
      color: 'text-yellow-400',
    },
    {
      label: 'Stored Intelligence Traces',
      value: metrics ? String(metrics.stored_intelligence_traces) : '—',
      icon: Users,
      color: 'text-purple-400',
    },
  ]

  const recentActivity = telemetry?.recent_activity || []
  const systemHealth = telemetry?.services || []

  return (
    <div className="min-h-screen">
      <Header backendStatus={backendStatus} />

      <main className="container mx-auto px-6 py-8">
        <BackendStatus status={backendStatus} onRetry={() => void loadTelemetry()} />

        <div className="mb-8 flex items-center justify-between">
          <div>
            <h1 className="text-4xl font-bold text-white mb-2">📊 Analytics & System Telemetry</h1>
            <p className="text-gray-400">
              Live metrics from backend API usage, SQLite/MongoDB persistence, OutputStore, and ReplayStore
            </p>
          </div>
          <button
            onClick={() => void loadTelemetry()}
            className="px-4 py-2 rounded-lg bg-white/10 hover:bg-white/20 text-white text-sm font-medium flex items-center space-x-2 transition-colors"
          >
            <RefreshCw className={`w-4 h-4 ${isLoadingTelemetry ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
          {stats.map((stat, index) => (
            <div key={index} className="glass-effect rounded-xl p-6 border border-white/20">
              <div className="flex items-center justify-between mb-4">
                <stat.icon className={`w-8 h-8 ${stat.color}`} />
                <div className="text-right">
                  <div className="text-2xl font-bold text-white">{stat.value}</div>
                  <div className="text-sm text-gray-400">{stat.label}</div>
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          <div className="glass-effect rounded-xl p-6 border border-white/20">
            <h2 className="text-2xl font-semibold text-white mb-6 flex items-center">
              <Activity className="w-6 h-6 mr-3 text-blue-400" />
              Recent Activity
            </h2>

            {recentActivity.length === 0 ? (
              <div className="p-6 bg-black/30 rounded-lg text-center text-gray-400 text-sm">
                {backendStatus === 'offline'
                  ? 'Backend is offline — telemetry unavailable.'
                  : 'No API requests recorded yet. Run an analysis or ingestion request to populate live telemetry.'}
              </div>
            ) : (
              <div className="space-y-4">
                {recentActivity.map((activity) => (
                  <div key={activity.id} className="flex items-center justify-between p-4 bg-black/30 rounded-lg">
                    <div className="flex items-center space-x-3">
                      <div
                        className={`w-3 h-3 rounded-full ${
                          activity.status === 'completed' ? 'bg-green-400' : 'bg-red-400'
                        }`}
                      ></div>
                      <div>
                        <div className="text-white font-medium">{activity.endpoint}</div>
                        <div className="text-sm text-gray-400">
                          HTTP {activity.response_status} · {activity.response_time}s
                        </div>
                      </div>
                    </div>
                    <div className="text-sm text-gray-500">{formatRelativeTime(activity.timestamp)}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="glass-effect rounded-xl p-6 border border-white/20">
            <h2 className="text-2xl font-semibold text-white mb-6 flex items-center">
              <Shield className="w-6 h-6 mr-3 text-green-400" />
              Runtime Subsystems
            </h2>

            {systemHealth.length === 0 ? (
              <div className="p-6 bg-black/30 rounded-lg text-center text-gray-400 text-sm">
                {backendStatus === 'offline'
                  ? 'Backend is offline — subsystem checks unavailable.'
                  : 'Loading subsystem status...'}
              </div>
            ) : (
              <div className="space-y-4">
                {systemHealth.map((service, index) => {
                  const isHealthy = service.status === 'online' || service.status === 'enabled' || service.status === 'configured'
                  return (
                    <div key={index} className="flex items-center justify-between p-4 bg-black/30 rounded-lg">
                      <div className="flex items-center space-x-3">
                        <div
                          className={`w-3 h-3 rounded-full ${
                            isHealthy ? 'bg-green-400' : 'bg-yellow-400'
                          }`}
                        ></div>
                        <div>
                          <div className="text-white font-medium">{service.service}</div>
                          <div className="text-sm text-gray-400">{service.detail}</div>
                        </div>
                      </div>
                      <div
                        className={`text-sm font-medium capitalize ${
                          isHealthy ? 'text-green-400' : 'text-yellow-400'
                        }`}
                      >
                        {service.status}
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
