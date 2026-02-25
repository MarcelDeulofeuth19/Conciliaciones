FROM node:20-alpine

WORKDIR /app

# Install dependencies based on the preferred package manager
COPY package.json package-lock.json* ./
RUN npm install

COPY . .

# Pass the API URL at build time so Next.js bakes it into the static files
ARG NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL

RUN npm run build

# Next.js telemetry is disabled
ENV NEXT_TELEMETRY_DISABLED 1

# Expose port
EXPOSE 3000

CMD ["npm", "start"]
