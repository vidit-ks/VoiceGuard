# Stage 1: Build the React frontend bundle reproducibly
FROM node:22.14.0-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Build the Python backend + serve compiled frontend SPA
FROM python:3.11.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATABASE_URL=sqlite:///./voiceguard.db \
    QUEUE_BACKEND=inline \
    AUTO_SEED_DEMO=true \
    PRESIDIO_ENABLED=true

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml requirements.lock alembic.ini ./
COPY src ./src
COPY alembic ./alembic
COPY data ./data
COPY benchmarks ./benchmarks
COPY --from=frontend-builder /frontend/dist ./static

RUN pip install --upgrade pip==25.0.1 setuptools==75.8.0 wheel==0.45.1 && \
    pip install --no-deps -r requirements.lock && \
    pip install --no-deps --no-build-isolation .

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn voiceguard.main:app --host 0.0.0.0 --port 8000"]
