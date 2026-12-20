# Stage 1: Build React + Vite frontend
FROM node:20-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Ubuntu 24.04 runtime with gcc, valgrind, gdb, strace, Python + FastAPI
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    python3-venv \
    gcc \
    libc6-dev \
    binutils \
    valgrind \
    gdb \
    strace \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN python3 -m venv /app/backend/.venv \
    && /app/backend/.venv/bin/pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/ ./backend/
COPY demos/ ./demos/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN useradd -m -u 10001 corelens && chown -R corelens:corelens /app
USER corelens

WORKDIR /app/backend
EXPOSE 8000

CMD ["sh", "-c", "/app/backend/.venv/bin/uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
