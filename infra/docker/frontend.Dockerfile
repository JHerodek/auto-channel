# Frontend de desenvolvimento: Vite com HMR. Contexto de build: raiz do repositório.
FROM node:22-bookworm-slim

RUN npm install -g pnpm@12.11.2

WORKDIR /app/frontend

COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend/ ./

EXPOSE 5173
CMD ["pnpm", "dev", "--host", "0.0.0.0", "--port", "5173"]
