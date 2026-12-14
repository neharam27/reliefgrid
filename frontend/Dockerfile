# The development server. A production build is served from S3 and CloudFront (Phase 8).
FROM node:20-alpine
RUN npm install -g pnpm@9.15.9
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN chown -R node:node /app
USER node
EXPOSE 5173
CMD ["pnpm", "dev", "--host", "0.0.0.0"]
