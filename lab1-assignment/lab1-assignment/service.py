"""Lab 1 service with a health check."""

import os
import socket
import time
from datetime import datetime, timezone

from fastapi import FastAPI

app = FastAPI(title="Lab 1 Info Service")
started_at = time.monotonic()


@app.get("/info")
def info(delay: float = 0.0):
    if delay > 0:
        time.sleep(delay)

    return {
        "host": socket.gethostname(),
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health")
def health():
    # HEALTH_DELAY lets us test a slow service without changing the monitor.
    delay = float(os.getenv("HEALTH_DELAY", "0"))
    if delay > 0:
        time.sleep(delay)

    return {
        "status": "ok",
        "uptime_seconds": round(time.monotonic() - started_at, 2),
    }
