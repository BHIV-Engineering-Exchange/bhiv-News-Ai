FROM node:20-alpine AS builder

WORKDIR /app

COPY package*.json ./
COPY prisma ./prisma

RUN npm ci --include=dev

COPY . .

# Optional build-time overrides (in CI/CD, Next.js reads .env.production created from secrets)
ARG BACKEND_INTERNAL_URL
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_API_BASE_URL
ARG NEXT_PUBLIC_NOOPUR_API_BASE
ARG NEXT_PUBLIC_AUDIO_BASE_URL
ARG NEXT_PUBLIC_AUTH_API_URL
ARG NEXT_PUBLIC_AUTH_LAUNCHER_URL
ARG NEXT_PUBLIC_BHIV_APP_KEY
ARG NEXT_PUBLIC_BHIV_AUTH_STRICT
ARG NEXT_PUBLIC_TTV_API_URL
ARG VITE_STT_API_URL
ARG NEXT_PUBLIC_ENV
ARG NEXT_PUBLIC_APP_URL

ENV NEXT_TELEMETRY_DISABLED=1

RUN npx prisma@6.19.2 generate --schema=prisma/schema.prisma && \
    npm run build && \
    rm -rf .next/cache .env.production

FROM node:20-alpine AS runner

WORKDIR /app

ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    NEXT_TELEMETRY_DISABLED=1

RUN addgroup -g 1001 -S nodejs && \
    adduser -S nextjs -u 1001

COPY --from=builder --chown=nextjs:nodejs /app/package.json ./package.json
COPY --from=builder --chown=nextjs:nodejs /app/next.config.js ./next.config.js
COPY --from=builder --chown=nextjs:nodejs /app/node_modules ./node_modules
COPY --from=builder --chown=nextjs:nodejs /app/.next ./.next
COPY --from=builder --chown=nextjs:nodejs /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/prisma ./prisma

USER nextjs

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD node -e "require('http').get('http://127.0.0.1:3000/', (r) => {process.exit(r.statusCode < 500 ? 0 : 1)}).on('error', () => process.exit(1))"

CMD ["npm", "start"]
