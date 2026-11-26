"""
Production AI Agent — Part 6 Final Project

Chạy:   AGENT_API_KEY=dev-key uvicorn app.main:app --workers 2
Chấm:   python check_production_ready.py
"""
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import redis
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth import key_id, verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


# ──────────────────────────────────────────────────────────
# Structured logging (tiêu chí 10): mỗi dòng log là 1 JSON object
# ──────────────────────────────────────────────────────────
class JsonFormatter(logging.Formatter):
    _RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "lvl": record.levelname,
            "event": record.getMessage(),
            "logger": record.name,
        }
        # Các field truyền qua logger.info("...", extra={...})
        entry.update({k: v for k, v in record.__dict__.items() if k not in self._RESERVED})
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


_handler = logging.StreamHandler()
_handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[_handler], force=True)
logger = logging.getLogger("agent")

START_TIME = time.time()
_shutting_down = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Graceful shutdown (tiêu chí 11): uvicorn nhận SIGTERM, ngừng nhận kết nối mới, đợi request
    đang chạy xong rồi mới chạy phần sau `yield`. Không tự đăng ký signal handler để không
    chặn handler của uvicorn."""
    global _shutting_down
    logger.info("startup", extra={"environment": settings.environment, "version": settings.app_version})
    yield
    _shutting_down = True  # /ready trả 503 để load balancer ngừng gửi request mới
    logger.info("shutdown")


app = FastAPI(title="Production AI Agent", version=settings.app_version, lifespan=lifespan)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = None


@app.middleware("http")
async def access_log(request: Request, call_next):
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        logger.info("request", extra={
            "method": request.method,
            "path": request.url.path,
            "status": status,
            "ms": round((time.perf_counter() - started) * 1000, 1),
        })


@app.exception_handler(redis.RedisError)
async def redis_unavailable(request: Request, exc: redis.RedisError):
    """Rate limit / cost guard cần Redis; mất Redis thì từ chối thay vì bỏ qua giới hạn."""
    logger.error("redis_error", extra={"error": type(exc).__name__})
    return JSONResponse(status_code=503, content={"detail": "Backing store unavailable"})


# ──────────────────────────────────────────────────────────
# Health checks
# ──────────────────────────────────────────────────────────
@app.get("/health")
def health():
    """Liveness (tiêu chí 4): process còn chạy là 200, không phụ thuộc Redis."""
    return {
        "status": "ok",
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "version": settings.app_version,
        "environment": settings.environment,
    }


@app.get("/ready")
def ready():
    """Readiness (tiêu chí 5): 200 khi nhận được traffic, 503 khi Redis mất kết nối hoặc đang tắt."""
    if _shutting_down or not redis_healthy():
        return JSONResponse(status_code=503, content={"ready": False})
    return {"ready": True}


# ──────────────────────────────────────────────────────────
# Agent
# ──────────────────────────────────────────────────────────
@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    # Thứ tự: auth (dependency) → rate limit → budget → LLM → ghi chi phí
    kid = key_id(api_key)
    check_rate_limit(kid)
    check_budget()

    answer = llm_ask(body.question)

    # Mock LLM không trả số token thật → ước lượng ~2 token/từ
    input_tokens = len(body.question.split()) * 2
    output_tokens = len(answer.split()) * 2
    cost = record_cost(input_tokens, output_tokens)
    logger.info("llm_call", extra={
        "key": kid, "input_tokens": input_tokens, "output_tokens": output_tokens, "cost_usd": round(cost, 8),
    })
    return {"question": body.question, "answer": answer}
