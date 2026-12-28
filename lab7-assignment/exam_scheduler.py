"""Exam Scheduler Service: safe idempotent scheduling and lost-reply simulation."""

import os
import time
import asyncio
import hashlib
import json
import re
from threading import Lock
from datetime import date

import httpx
from fastapi import FastAPI, HTTPException, Header, Request, Response
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from observability import request_id, setup
from event_bus import publish_exam_scheduled

ROOM_SERVICE_URL = os.getenv("ROOM_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
ROOM_TIMEOUT = float(os.getenv("ROOM_TIMEOUT", "1.0"))
ROOM_MAX_RETRIES = int(os.getenv("ROOM_MAX_RETRIES", "3"))
BACKOFF_BASE = float(os.getenv("BACKOFF_BASE", "0.5"))
if ROOM_TIMEOUT <= 0 or ROOM_MAX_RETRIES < 0 or BACKOFF_BASE < 0:
    raise ValueError("Invalid timeout, retry count or backoff settings")

app = FastAPI(title="Exam Scheduler - Lab Assignment 5")
# This deliberately drops a reply AFTER an exam was saved (Lab 5 experiment).
LOSE_FIRST_REPLY = os.getenv("LOSE_FIRST_REPLY", "0") == "1"
LOST_REPLY_SECONDS = float(os.getenv("LOST_REPLY_SECONDS", "3"))
if LOST_REPLY_SECONDS < 0:
    raise ValueError("LOST_REPLY_SECONDS must be non-negative")
seen_request_ids: set[str] = set()
seen_lock = Lock()

@app.middleware("http")
async def lose_first_reply(request: Request, call_next):
    reply = await call_next(request)
    rid = request.headers.get("X-Request-ID")
    if LOSE_FIRST_REPLY and request.method == "POST" and request.url.path == "/exams" and reply.status_code == 201 and rid:
        with seen_lock:
            first = rid not in seen_request_ids
            if first:
                seen_request_ids.add(rid)
        if first:
            # The work is done: the CLIENT loses the reply, not the request.
            await asyncio.sleep(LOST_REPLY_SECONDS)
    return reply

# setup is added last so its request logging wraps the simulated lost reply.
log = setup(app, "scheduler")
# Keys and results are in memory, just like the previous labs' bookings.
reply_cache: dict[str, dict] = {}
keys_in_progress: dict[str, str] = {}
key_lock = Lock()
room_api = httpx.Client(base_url=ROOM_SERVICE_URL, timeout=ROOM_TIMEOUT)


class ExamRequest(BaseModel):
    id: str = Field(pattern=r"^EXAM-[0-9]{4}$")
    course_code: str = Field(pattern=r"^[A-Z]{4}[0-9]{4}$")
    day: date
    start_hour: int = Field(ge=8, lt=20)
    end_hour: int = Field(gt=8, le=20)
    students: int = Field(ge=1, le=500)

    @field_validator("day")
    @classmethod
    def future_or_today(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("exam day must not be in the past")
        return value

    @field_validator("end_hour")
    @classmethod
    def end_after_start(cls, value: int, info: ValidationInfo) -> int:
        start = info.data.get("start_hour")
        if start is not None and value <= start:
            raise ValueError("end_hour must be after start_hour")
        return value


def call_room(method: str, path: str, **kwargs) -> httpx.Response:
    # Every retry keeps the SAME X-Request-ID from the incoming exam request.
    headers = dict(kwargs.pop("headers", {}))
    headers["X-Request-ID"] = request_id()
    attempts = ROOM_MAX_RETRIES + 1
    for attempt in range(1, attempts + 1):
        started = time.perf_counter()
        try:
            reply = room_api.request(method, path, headers=headers, **kwargs)
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            log.info("room service response", extra={"fields": {
                "method": method, "path": path, "attempt": attempt,
                "upstream_status": reply.status_code, "duration_ms": elapsed,
            }})
            if reply.status_code < 500:
                # In particular, never retry definitive 404 or 409 responses.
                return reply
            problem, kind = f"HTTP {reply.status_code}", "upstream_5xx"
        except httpx.TimeoutException:
            problem, kind = "timeout", "timeout"
        except httpx.RequestError:
            problem, kind = "connection error", "unreachable"
        if attempt == attempts:
            code = {"timeout": 504, "unreachable": 503, "upstream_5xx": 502}[kind]
            log.error("upstream attempts exhausted", extra={"fields": {
                "path": path, "attempt": attempt, "reason": problem, "status": code,
            }})
            raise HTTPException(code, {
                502: "Room Booking Service returned an error",
                503: "Room Booking Service cannot be reached",
                504: "Room Booking Service timed out",
            }[code])
        wait = BACKOFF_BASE * (2 ** (attempt - 1))
        log.warning("retry", extra={"fields": {
            "path": path, "attempt": attempt + 1, "reason": problem,
            "backoff_seconds": wait,
        }})
        time.sleep(wait)
    raise AssertionError("Unreachable")


def details_match(booking: dict, exam: ExamRequest) -> bool:
    return all([
        booking.get("id") == f"exam-{exam.id}",
        booking.get("exam_id") == exam.id,
        booking.get("course_code") == exam.course_code,
        booking.get("day") == exam.day.isoformat(),
        booking.get("start_hour") == exam.start_hour,
        booking.get("end_hour") == exam.end_hour,
        booking.get("purpose") == f"Exam {exam.id}: {exam.course_code}, {exam.students} students",
    ])


def output(exam: ExamRequest, room: dict) -> dict:
    return {
        "exam_id": exam.id,
        "course_code": exam.course_code,
        "day": exam.day.isoformat(),
        "start_hour": exam.start_hour,
        "end_hour": exam.end_hour,
        "students": exam.students,
        "room": room,
        "booking_id": f"exam-{exam.id}",
    }


def upstream_json(reply: httpx.Response):
    try:
        return reply.json()
    except ValueError:
        raise HTTPException(502, "Room Booking Service returned invalid JSON")


@app.get("/health/live")
def live():
    """Is the process running? Does not depend on any other service."""
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """Ready only if the Room Booking Service answers. One short try, no retries.
    RabbitMQ is not checked: a booking still succeeds without the broker."""
    try:
        room_api.get("/health/ready", timeout=1.0).raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "Room Booking Service is not ready")
    return {"status": "ready"}


@app.get("/config")
def config():
    return {
        "room_service_url": ROOM_SERVICE_URL,
        "timeout_seconds": ROOM_TIMEOUT,
        "max_retries": ROOM_MAX_RETRIES,
        "backoff_base_seconds": BACKOFF_BASE,
        "lose_first_reply": LOSE_FIRST_REPLY,
        "lost_reply_seconds": LOST_REPLY_SECONDS,
    }


def _schedule_exam(exam: ExamRequest):
    booking_path = f"/bookings/exam-{exam.id}"
    previous = call_room("GET", booking_path)
    if previous.status_code == 200:
        data = upstream_json(previous)
        if not details_match(data, exam):
            raise HTTPException(409, "Exam ID already exists with different details")
        room_reply = call_room("GET", f"/rooms/{data['room_id']}")
        if room_reply.status_code != 200:
            raise HTTPException(502, "Existing booking references a missing room")
        return output(exam, upstream_json(room_reply))
    if previous.status_code != 404:
        raise HTTPException(502, "Unexpected booking lookup reply")

    rooms_reply = call_room("GET", "/rooms")
    bookings_reply = call_room("GET", "/bookings")
    if rooms_reply.status_code != 200 or bookings_reply.status_code != 200:
        raise HTTPException(502, "Could not read rooms or bookings")

    room_list = upstream_json(rooms_reply)
    booked = upstream_json(bookings_reply)
    candidates = sorted(
        (room for room in room_list if room["capacity"] >= exam.students),
        key=lambda room: (room["capacity"], room["id"]),
    )
    for room in candidates:
        busy = any(
            b["room_id"] == room["id"]
            and b["day"] == exam.day.isoformat()
            and exam.start_hour < b["end_hour"]
            and b["start_hour"] < exam.end_hour
            for b in booked
        )
        if busy:
            continue
        payload = {
            "room_id": room["id"],
            "exam_id": exam.id,
            "course_code": exam.course_code,
            "day": exam.day.isoformat(),
            "start_hour": exam.start_hour,
            "end_hour": exam.end_hour,
            "purpose": f"Exam {exam.id}: {exam.course_code}, {exam.students} students",
        }
        # Same ID and same body make PUT safe after lost replies.
        reply = call_room("PUT", booking_path, json=payload)
        if reply.status_code in (200, 201):
            log.info("exam booked", extra={"fields": {"exam_id": exam.id, "room_id": room["id"]}})
            return output(exam, room)
        if reply.status_code == 409:
            # State might have changed since GET. Return a definitive conflict.
            raise HTTPException(409, "The room was booked by another request")
        if reply.status_code == 404:
            raise HTTPException(409, "Selected room is no longer available")
        raise HTTPException(502, "Room Booking Service rejected the booking")

    raise HTTPException(409, "No free room is large enough")


@app.post("/exams", status_code=201)
def create_exam(exam: ExamRequest, response: Response,
                idempotency_key: str | None = Header(default=None, min_length=8, max_length=64)):
    """Same key + data -> same saved result; changed data -> 422.

    In-progress protection keeps concurrent callers from booking twice.
    Unsuccessful results are NOT saved, so a subsequent retry may succeed.
    """
    fingerprint = hashlib.sha256(
        json.dumps(exam.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    if idempotency_key:
        with key_lock:
            saved = reply_cache.get(idempotency_key)
            if saved is not None:
                if saved["fingerprint"] != fingerprint:
                    raise HTTPException(422, "This Idempotency-Key was used for another exam body")
                response.headers["Idempotent-Replayed"] = "true"
                log.info("idempotent replay", extra={"fields": {
                    "key": idempotency_key, "exam_id": exam.id,
                }})
                return saved["body"]
            pending = keys_in_progress.get(idempotency_key)
            if pending is not None:
                if pending != fingerprint:
                    raise HTTPException(422, "This Idempotency-Key is used for another exam body")
                raise HTTPException(409, "An operation with this Idempotency-Key is still in progress")
            keys_in_progress[idempotency_key] = fingerprint
    try:
        result = _schedule_exam(exam)
        try:
            message_id = publish_exam_scheduled(result)
            log.info("exam.scheduled published", extra={"fields": {
                "exam_id": result["exam_id"], "message_id": message_id,
            }})
        except Exception as exc:
            # Booking success is independent from broker availability.
            log.error("event publish failed; booking retained", extra={"fields": {
                "exam_id": result["exam_id"], "reason": str(exc),
            }})
        if idempotency_key:
            with key_lock:
                reply_cache[idempotency_key] = {"fingerprint": fingerprint, "body": result}
        return result
    finally:
        if idempotency_key:
            with key_lock:
                keys_in_progress.pop(idempotency_key, None)


@app.get("/exams/{exam_id}")
def show_exam(exam_id: str):
    """The command-line client uses this to check the booking after a retry."""
    if not re.fullmatch(r"EXAM-[0-9]{4}", exam_id):
        raise HTTPException(422, "Exam id must look like EXAM-0001")
    reply = call_room("GET", f"/bookings/exam-{exam_id}")
    if reply.status_code == 404:
        raise HTTPException(404, "Exam booking not found")
    if reply.status_code != 200:
        raise HTTPException(502, "Room Booking Service gave an unexpected reply")
    booking = upstream_json(reply)
    room_reply = call_room("GET", f"/rooms/{booking['room_id']}")
    if room_reply.status_code != 200:
        raise HTTPException(502, "Room for this booking cannot be loaded")
    return {"exam_id": exam_id, "booking": booking, "room": upstream_json(room_reply)}
