# ==============================================================================
# Multi-Stage Production / Staging Container for Terra Trace on Google Cloud Run
# Compliance: Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11
# ==============================================================================

FROM python:3.14-slim AS builder

WORKDIR /build

# Install build dependencies for compiled extensions if required
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
RUN pip install --no-cache-dir --prefix=/install \
    pydantic>=2.0.0 \
    "psycopg[pool]>=3.2.0" \
    starlette>=0.37.0 \
    uvicorn>=0.30.0 \
    httpx>=0.27.0 \
    anyio>=4.0.0

# ------------------------------------------------------------------------------
# Final Runtime Image (Minimal, Non-Root)
# ------------------------------------------------------------------------------
FROM python:3.14-slim AS runtime

# Install libpq runtime dependency for PostgreSQL communication
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create dedicated non-root application user
RUN groupadd -g 10001 appgroup && \
    useradd -u 10001 -g appgroup -s /bin/false -m appuser

WORKDIR /app

# Copy installed Python packages from builder stage
COPY --from=builder /install /usr/local

# Copy application source code
COPY --chown=appuser:appgroup pyproject.toml README.md ./
COPY --chown=appuser:appgroup packages/ ./packages/
COPY --chown=appuser:appgroup services/ ./services/
COPY --chown=appuser:appgroup apps/ ./apps/

# Security Hardening: Switch to non-root user
USER appuser:appgroup

# Cloud Run contract: listen on PORT environment variable (default 8080)
ENV PORT=8080 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH="/app:/app/packages"

EXPOSE 8080

# Health check probe for local Docker run
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://127.0.0.1:8080/health/live || exit 1

# Launch ASGI server with graceful shutdown signal handling (SIGTERM)
CMD ["sh", "-c", "exec uvicorn apps.staging_app:app --host 0.0.0.0 --port ${PORT} --workers 2 --timeout-graceful-shutdown 30"]
