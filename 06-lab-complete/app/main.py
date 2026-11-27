"""
Production AI Agent — Part 6 Final Project.

Chạy:
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2

Kiểm tra:
    python check_production_ready.py
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from utils.mock_llm import ask as llm_ask

from .auth import verify_api_key
from .config import settings
from .cost_guard import check_budget, record_cost
from .rate_limiter import check_rate_limit
from .redis_client import redis_healthy

START_TIME = time.time()


# ─────────────────────────────────────────────────────────
# Structured logging — mỗi dòng log của app là 1 JSON object
# ─────────────────────────────────────────────────────────
class JsonFormatter(logging.Formatter):
    EXTRA_FIELDS = (
        "event",
        "request_id",
        "method",
        "path",
        "status",
        "ms",
        "detail",
        "error",
        "environment",
        "port",
        "question_len",
        "input_tokens",
        "output_tokens",
        "cost_usd",
    )

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "lvl": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
        }
        for key in self.EXTRA_FIELDS:
            if key != "event" and hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


logger = logging.getLogger("agent")
logger.setLevel(logging.INFO)
_handler = logging.StreamHandler()
_handler.setFormatter(JsonFormatter())
logger.handlers = [_handler]
logger.propagate = False


def log_event(event: str, **fields) -> None:
    logger.info(event, extra={"event": event, **fields})


@asynccontextmanager
async def lifespan(app: FastAPI):
    log_event("startup", environment=settings.environment, port=settings.port)
    yield
    # Uvicorn xử lý SIGTERM: ngừng nhận request mới, chờ request in-flight xong.
    log_event("shutdown", environment=settings.environment)


app = FastAPI(title="Production AI Agent", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    response.headers["X-Request-ID"] = request_id
    log_event(
        "request",
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        ms=elapsed_ms,
    )
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Không bao giờ trả stack trace ra ngoài."""
    log_event(
        "unhandled_error",
        request_id=getattr(request.state, "request_id", None),
        method=request.method,
        path=request.url.path,
        error=str(exc),
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = None


def _estimate_tokens(text: str) -> int:
    """Ước lượng token ~4 ký tự/token, tối thiểu 1."""
    return max(1, len(text) // 4)


@app.get("/health")
def health():
    """Liveness: luôn 200 khi process còn chạy, kể cả Redis chưa sẵn sàng."""
    return {
        "status": "ok",
        "environment": settings.environment,
        "uptime_seconds": round(time.time() - START_TIME, 1),
    }


@app.get("/ready")
def ready():
    """Readiness: 200 khi Redis sẵn sàng, 503 khi Redis không kết nối được."""
    if not redis_healthy():
        return JSONResponse(
            status_code=503,
            content={"status": "not ready", "redis": "unavailable"},
        )
    return {"status": "ready", "redis": "ok"}


@app.post("/ask")
def ask(body: AskRequest, request: Request, api_key: str = Depends(verify_api_key)):
    # 1) Rate limit theo API key — state trong Redis.
    check_rate_limit(api_key)

    # 2) Cost guard — chặn trước khi gọi LLM nếu đã hết budget.
    check_budget()

    # 3) Gọi LLM. Mock LLM không cần API key thật.
    try:
        answer = llm_ask(body.question)
    except Exception as exc:
        log_event(
            "llm_error",
            request_id=getattr(request.state, "request_id", None),
            error=str(exc),
        )
        raise HTTPException(status_code=503, detail="LLM temporarily unavailable") from exc

    # 4) Ghi nhận chi phí sau khi gọi LLM.
    input_tokens = _estimate_tokens(body.question)
    output_tokens = _estimate_tokens(answer)
    cost_usd = record_cost(input_tokens, output_tokens)

    log_event(
        "ask",
        request_id=getattr(request.state, "request_id", None),
        question_len=len(body.question),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=round(cost_usd, 8),
    )

    return {
        "question": body.question,
        "answer": answer,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": round(cost_usd, 8),
        },
        "request_id": getattr(request.state, "request_id", None),
    }
