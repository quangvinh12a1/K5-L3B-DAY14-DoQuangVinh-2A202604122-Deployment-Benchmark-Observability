"""
Production AI Agent — Part 6 Final Project.

12 tiêu chí: /health, /ready, X-API-Key (401), rate limit trong Redis (429), cost guard (402),
config từ env, log JSON mỗi dòng, graceful shutdown, Docker multi-stage, compose + Redis, deploy config.
"""
import asyncio
import json
import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


# ── Structured logging (tiêu chí 10): mỗi dòng là 1 JSON object ──────────────
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                   "lvl": record.levelname, "logger": record.name, "event": record.getMessage()}
        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False)


_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(JsonFormatter())
logger = logging.getLogger("agent")
logger.handlers[:] = [_handler]
logger.setLevel(settings.log_level.upper())
logger.propagate = False


def log(event: str, level: int = logging.INFO, **fields):
    logger.log(level, event, extra={"fields": fields})


# ── Graceful shutdown (tiêu chí 11) ──────────────────────────────────────────
# uvicorn đã bắt SIGTERM: ngừng nhận kết nối mới, chờ request đang chạy xong rồi gọi lifespan shutdown.
# App không thay handler SIGTERM của uvicorn; trong lifespan chỉ đánh dấu draining và chờ in-flight về 0.
state = {"draining": False, "in_flight": 0}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log("startup", environment=settings.environment, port=settings.port,
        redis="configured" if settings.redis_url else "disabled (dev in-memory)")
    yield
    state["draining"] = True
    log("shutdown_begin", in_flight=state["in_flight"])
    for _ in range(100):                       # tối đa ~10 s
        if state["in_flight"] == 0:
            break
        await asyncio.sleep(0.1)
    log("shutdown_complete", in_flight=state["in_flight"])


app = FastAPI(title="Production AI Agent", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def request_log(request: Request, call_next):
    if state["draining"] and request.url.path == "/ask":
        return JSONResponse({"detail": "Server is shutting down"}, status_code=503,
                            headers={"Connection": "close"})
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    start = time.perf_counter()
    state["in_flight"] += 1
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        state["in_flight"] -= 1
        log("request", request_id=rid, method=request.method, path=request.url.path, status=status,
            ms=round((time.perf_counter() - start) * 1000, 1))


# ── Lỗi: mã rõ ràng, không lộ stack trace ─────────────────────────────────────
@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    fields = [".".join(str(p) for p in e.get("loc", [])) for e in exc.errors()]
    return JSONResponse({"detail": "Invalid request body", "fields": fields}, status_code=422)


@app.exception_handler(Exception)
async def unhandled_error(_request: Request, exc: Exception):
    log("unhandled_error", logging.ERROR, error_type=type(exc).__name__)
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = Field(default=None, max_length=128)


@app.get("/health")
def health():
    """Liveness: luôn 200 khi process còn chạy, kể cả khi Redis chết."""
    return {"status": "ok", "environment": settings.environment}


@app.get("/ready")
def ready():
    """Readiness: 503 khi đang tắt hoặc Redis (đã cấu hình) không kết nối được."""
    if state["draining"]:
        raise HTTPException(status_code=503, detail="shutting down")
    if not redis_healthy():
        raise HTTPException(status_code=503, detail="redis unavailable")
    return {"status": "ready"}


@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    check_rate_limit(api_key)
    check_budget()
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question must not be blank")
    answer = llm_ask(question)
    input_tokens = max(1, len(question.split()) * 2)
    output_tokens = max(1, len(answer.split()) * 2)
    cost = record_cost(input_tokens, output_tokens)
    log("ask", user_id=body.user_id, input_tokens=input_tokens, output_tokens=output_tokens,
        cost_usd=round(cost, 8))
    return {"question": question, "answer": answer}
