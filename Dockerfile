# PaperHub OS image: Vue frontend build + FastAPI backend in one image.
# The same image runs the api service (default CMD) and the worker
# service (compose overrides the command). Data lives on a volume at
# /app/data; nothing secret is baked into the image.

# ---- Stage 1: build the Vue frontend -----------------------------------
FROM node:24-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: Python runtime -------------------------------------------
FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=10001:10001 backend/app ./app
# main.py auto-detects <repo>/frontend/dist relative to the backend
# package, which is /app/frontend/dist in this layout. Compose also
# pins FRONTEND_DIST to this path.
COPY --chown=10001:10001 --from=frontend /build/dist /app/frontend/dist
# Non-root runtime user. /app/data is the volume mount point holding
# the SQLite database (db/) and downloaded PDFs (pdf/); the code
# creates those subdirectories itself.
RUN useradd --uid 10001 --create-home paperhub \
    && mkdir -p /app/data \
    && chown paperhub:paperhub /app/data
USER paperhub
EXPOSE 8000
# python slim ships no curl/wget, so the health check uses urllib.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
