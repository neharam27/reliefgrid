# The development server. A production build is served from S3 and CloudFront (Phase 8).
FROM node:20-alpine
RUN npm install -g pnpm@9.15.9
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
# Vite writes only beside its config and in its caches. Changing the owner of every file in
# node_modules instead takes many minutes on Docker Desktop.
RUN mkdir -p node_modules/.vite node_modules/.vite-temp \
    && chown node:node /app node_modules node_modules/.vite node_modules/.vite-temp
USER node
EXPOSE 5173
CMD ["pnpm", "dev", "--host", "0.0.0.0"]
