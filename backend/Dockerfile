# ==============================================================================
# SpendWise-AI Backend Dockerfile (Multi-Stage, Python 3.12-slim + ML Artifact)
# ==============================================================================

FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Build the versioned ML artifact reproducibly from the committed synthetic seed.
COPY app ./app
COPY data ./data
COPY models/creator_performance_v1.meta.json ./models/creator_performance_v1.meta.json
RUN python -m app.ml.creator_model \
    && test -s models/creator_performance_v1.joblib

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    BACKEND_HOST=0.0.0.0 \
    BACKEND_PORT=8000 \
    BACKEND_WORKERS=1 \
    API_V1_PREFIX=/api/v1

RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --no-create-home --shell /usr/sbin/nologin appuser

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder --chown=appuser:appgroup /build/models ./models
COPY --chown=appuser:appgroup app ./app
COPY --chown=appuser:appgroup data ./data
COPY --chown=appuser:appgroup alembic.ini ./
COPY --chown=appuser:appgroup alembic ./alembic

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('BACKEND_PORT', '8000'); prefix = os.getenv('API_V1_PREFIX', '/api/v1').rstrip('/'); urllib.request.urlopen(f'http://127.0.0.1:{port}{prefix}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host ${BACKEND_HOST:-0.0.0.0} --port ${BACKEND_PORT:-8000} --workers ${BACKEND_WORKERS:-1}"]
