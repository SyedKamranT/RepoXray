FROM node:22-bookworm-slim AS build
WORKDIR /srv/ui
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY . .
ARG BACKEND_URL=http://backend:8000
ENV BACKEND_URL=$BACKEND_URL
RUN npm run build

FROM node:22-bookworm-slim
WORKDIR /srv/ui
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /srv/ui/.next/standalone ./
COPY --from=build --chown=node:node /srv/ui/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node","server.js"]
