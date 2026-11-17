# Backend de desenvolvimento: API + worker + agendador num processo (ARQUITETURA §1).
# Contexto de build: raiz do repositório.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv

WORKDIR /app

# FFmpeg fixado em ffmpeg.lock, o mesmo binário usado na CI e no desktop (ADR-015).
COPY ffmpeg.lock ./
COPY scripts/fetch-ffmpeg ./scripts/fetch-ffmpeg
RUN python scripts/fetch-ffmpeg --dest /opt/ffmpeg \
    && rm -rf /opt/.ffmpeg-cache
ENV PATH=/opt/ffmpeg/bin:$PATH

WORKDIR /app/backend

# Dependências primeiro, para aproveitar o cache de camadas.
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/ ./
RUN uv sync --frozen --no-dev

ENV PATH=/app/backend/.venv/bin:$PATH \
    DEPLOY_PROFILE=dev

EXPOSE 8000
# Aplica as migrações antes de subir a API: um banco novo nasce com o schema.
CMD ["sh", "-c", "python -m autochannel.db.migrate && exec uvicorn autochannel.api.main:app --host 0.0.0.0 --port 8000"]
