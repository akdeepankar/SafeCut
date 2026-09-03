# Stage 1: Install dependencies
FROM node:20-alpine AS deps
WORKDIR /app
COPY package*.json ./
RUN npm ci

# Stage 2: Rebuild the source code only when needed
FROM node:20-alpine AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# Set build-time environment variables so Next.js compiles them into the client bundle
ENV NEXT_PUBLIC_API_URL=https://safecut-backend-562529372315.us-central1.run.app
ENV PORT=8080
ENV HOSTNAME="0.0.0.0"

# Firebase client config (public — safe to bake into client bundle)
ARG NEXT_PUBLIC_FIREBASE_API_KEY=AIzaSyDwUnRIMmVZOX2E8fg6s8GlttS1qiFEdVA
ARG NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=insight-live-app.firebaseapp.com
ARG NEXT_PUBLIC_FIREBASE_PROJECT_ID=insight-live-app
ARG NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET=insight-live-app.appspot.com
ARG NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID=562529372315
ARG NEXT_PUBLIC_FIREBASE_APP_ID=1:562529372315:web:158498f4bbd0505b22ca08
ENV NEXT_PUBLIC_FIREBASE_API_KEY=$NEXT_PUBLIC_FIREBASE_API_KEY
ENV NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=$NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN
ENV NEXT_PUBLIC_FIREBASE_PROJECT_ID=$NEXT_PUBLIC_FIREBASE_PROJECT_ID
ENV NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET=$NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET
ENV NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID=$NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID
ENV NEXT_PUBLIC_FIREBASE_APP_ID=$NEXT_PUBLIC_FIREBASE_APP_ID

RUN npm run build

# Stage 3: Runner
FROM node:20-alpine AS runner
WORKDIR /app

ENV NODE_ENV=production
ENV PORT=8080
ENV HOSTNAME="0.0.0.0"
ENV NEXT_PUBLIC_API_URL=https://safecut-backend-562529372315.us-central1.run.app

# Create a non-root system user for safety
RUN addgroup --system --gid 1001 nodejs
RUN adduser --system --uid 1001 nextjs

# Copy built public assets and static files
COPY --from=builder /app/public ./public

# Automatically leverage output traces to reduce image size
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs

EXPOSE 8080

CMD ["node", "server.js"]
