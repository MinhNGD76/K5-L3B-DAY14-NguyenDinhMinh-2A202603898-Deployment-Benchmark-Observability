# ============================================================
# Production Dockerfile — multi-stage, slim, non-root
#   builder: cài dependencies vào virtualenv
#   runtime: chỉ copy virtualenv + code, không có pip cache hay build tools
# ============================================================

# ── Stage 1: builder ───────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# Copy requirements TRƯỚC code để tận dụng cache layer
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


# ── Stage 2: runtime ───────────────────────────────────────
FROM python:3.11-slim AS runtime

# User không phải root
RUN groupadd -r agent && useradd -r -g agent -d /app agent

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY app/ ./app/
COPY utils/ ./utils/
RUN chown -R agent:agent /app

USER agent

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000

EXPOSE 8000

# Healthcheck đọc PORT từ env (Railway/Render có thể đổi cổng)
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.getenv('PORT', '8000'), timeout=3)"]

# `exec` để uvicorn là PID 1 và nhận SIGTERM từ `docker stop`;
# lắng nghe theo $PORT. 8 giây chờ request đang chạy < 10 giây mặc định của docker stop.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2 --timeout-graceful-shutdown 8"]
