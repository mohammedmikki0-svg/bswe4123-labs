"""Shared request IDs, JSON logs, and consistent FastAPI errors (Lab 4)."""

import json
import logging
import os
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_current_request_id: ContextVar[str] = ContextVar("request_id", default="-")


def request_id() -> str:
    return _current_request_id.get()


class JSONFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        event = {
            "time": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service,
            "request_id": request_id(),
            "message": record.getMessage(),
        }
        event.update(getattr(record, "fields", {}))
        if record.exc_info:
            event["exception"] = record.exc_info[0].__name__
        return json.dumps(event, ensure_ascii=False)


def error_body(status: int, message: str, details=None) -> dict:
    error = {"status": status, "message": message, "request_id": request_id()}
    if details is not None:
        error["details"] = details
    return {"error": error}


def setup(app: FastAPI, service: str) -> logging.Logger:
    log = logging.getLogger(f"lab4.{service}")
    log.handlers.clear()
    handlers = [logging.StreamHandler(sys.stdout)]
    if os.getenv("LOG_FILE"):
        handlers.append(logging.FileHandler(os.getenv("LOG_FILE"), encoding="utf-8"))
    for handler in handlers:
        handler.setFormatter(JSONFormatter(service))
        log.addHandler(handler)
    log.setLevel(os.getenv("LOG_LEVEL", "INFO"))
    log.propagate = False

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        # One ID follows this request through the downstream calls and retries.
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        token = _current_request_id.set(rid)
        start = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                log.exception("unhandled error")
                response = JSONResponse(error_body(500, "Internal server error"), status_code=500)
            response.headers["X-Request-ID"] = rid
            duration = round((time.perf_counter() - start) * 1000, 1)
            log.info("request", extra={"fields": {
                "method": request.method, "path": request.url.path,
                "status": response.status_code, "duration_ms": duration,
            }})
            return response
        finally:
            _current_request_id.reset(token)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse(error_body(exc.status_code, str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        details = [{
            "field": ".".join(str(x) for x in e["loc"][1:]) or str(e["loc"][0]),
            "problem": e["msg"],
        } for e in exc.errors()]
        log.warning("invalid request", extra={"fields": {"problems": len(details)}})
        return JSONResponse(error_body(422, "The request is not valid", details), status_code=422)

    return log
