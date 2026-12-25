/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  swcMinify: true,
  env: {
    VITE_STT_API_URL: process.env.VITE_STT_API_URL,
    NEXT_PUBLIC_TTV_API_URL: process.env.NEXT_PUBLIC_TTV_API_URL,
  },

  // Image optimization
  images: {
    formats: ['image/avif', 'image/webp'],
    deviceSizes: [640, 750, 828, 1080, 1200, 1920, 2048, 3840],
    imageSizes: [16, 32, 48, 64, 96, 128, 256, 384],
  },

  // Performance optimizations
  compress: true,

  async rewrites() {
    const backendBase = (
      process.env.BACKEND_INTERNAL_URL ||
      process.env.NEXT_PUBLIC_API_URL ||
      'https://news-ai-1l4d.onrender.com'
    ).replace(/\/$/, '')
    const rawTtv = (process.env.NEXT_PUBLIC_TTV_API_URL || '').trim()
    const ttvBase = (
      process.env.TTV_INTERNAL_URL ||
      (rawTtv.startsWith('http://') || rawTtv.startsWith('https://')
        ? rawTtv
        : 'http://163.128.209.18:8019')
    ).replace(/\/$/, '')
    return [
      {
        source: '/api/:path*',
        destination: `${backendBase}/api/:path*`,
      },
      {
        source: '/ttv-proxy/:path*',
        destination: `${ttvBase}/:path*`,
      },
    ]
  },
  async headers() {
    return [
      {
        source: '/:all*(svg|jpg|jpeg|png|webp|gif|ico)',
        headers: [
          {
            key: 'Cache-Control',
            value: 'public, max-age=31536000, immutable',
          },
        ],
      },
      {
        source: '/:all*(js|css)',
        headers: [
          {
            key: 'Cache-Control',
            value: 'public, max-age=31536000, immutable',
          },
        ],
      },
    ]
  },
}

module.exports = nextConfig
