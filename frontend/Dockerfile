# syntax=docker/dockerfile:1.6
# ------------------------------------------------------------
# Stage 1: instalar dependencias
# ------------------------------------------------------------
FROM node:20-alpine AS deps
WORKDIR /app

# libc6-compat es requerido por algunas libs nativas en Alpine
RUN apk add --no-cache libc6-compat

COPY package.json package-lock.json* ./
# Si hay lockfile usar npm ci (determinista), si no fallback a install.
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi

# ------------------------------------------------------------
# Stage 2: build de Next.js
# ------------------------------------------------------------
FROM node:20-alpine AS builder
WORKDIR /app

ARG NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
ENV NEXT_TELEMETRY_DISABLED=1

COPY --from=deps /app/node_modules ./node_modules
COPY . .

RUN npm run build

# ------------------------------------------------------------
# Stage 3: imagen runtime minimal (Next.js standalone)
# ------------------------------------------------------------
FROM node:20-alpine AS runner
WORKDIR /app

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=3000
# Standalone server por defecto escucha en localhost. Forzar 0.0.0.0 para
# que sea alcanzable desde fuera del container.
ENV HOSTNAME=0.0.0.0

RUN addgroup --system --gid 1001 nodejs \
 && adduser --system --uid 1001 nextjs

# Copiar artefactos standalone + estáticos + public
COPY --from=builder /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs
EXPOSE 3000

# El server standalone arranca con node server.js
CMD ["node", "server.js"]
