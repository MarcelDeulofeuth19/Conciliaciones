FROM docker.io/library/python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Build deps de psycopg2/pandas + tini (PID1 limpio) + curl (healthcheck).
RUN apt-get update && apt-get install -y --no-install-recommends \
      gcc \
      libpq-dev \
      tini \
      curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Usuario no-root (uid 1001 = mismo que el frontend para consistencia)
RUN groupadd --system --gid 1001 appgrp \
    && useradd --system --uid 1001 --gid appgrp --no-create-home appuser \
    && mkdir -p /app/data/uploads/payments \
    && chown -R appuser:appgrp /app

# Copy con --chown para que el container no tenga archivos root-owned
COPY --chown=appuser:appgrp . .

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://localhost:8000/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
