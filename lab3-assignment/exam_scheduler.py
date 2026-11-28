"""Schedule exams through the Room Booking Service from Lab Assignment 2."""

import os
import time
from datetime import date

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, model_validator

# Read settings when this service starts, just like in Lab 3.
ROOM_SERVICE_URL = os.getenv("ROOM_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
ROOM_TIMEOUT = float(os.getenv("ROOM_TIMEOUT", "1.0"))
ROOM_MAX_RETRIES = int(os.getenv("ROOM_MAX_RETRIES", "3"))

app = FastAPI(title="Exam Scheduler Service")
room_api = httpx.Client(base_url=ROOM_SERVICE_URL, timeout=ROOM_TIMEOUT)


class ExamRequest(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    course_code: str = Field(min_length=1)
    day: date
    start_hour: int = Field(ge=8, lt=20)
    end_hour: int = Field(gt=8, le=20)
    students: int = Field(ge=1)

    @model_validator(mode="after")
    def check_hours(self):
        if self.end_hour <= self.start_hour:
            raise ValueError("end_hour must be after start_hour")
        return self


def call_room(method: str, path: str, **kwargs) -> httpx.Response:
    """Retry only connection/timeout errors and 5xx, not 404/409."""
    total_attempts = ROOM_MAX_RETRIES + 1
    for attempt in range(total_attempts):
        try:
            reply = room_api.request(method, path, **kwargs)
            if reply.status_code < 500:
                # 404 and 409 are real answers, so we never retry those.
                if attempt > 0:
                    print(f"{method} {path}: answered {reply.status_code} on attempt {attempt + 1}/{total_attempts}", flush=True)
                return reply
            problem = f"HTTP {reply.status_code}"
        except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
            problem = type(exc).__name__

        if attempt == total_attempts - 1:
            print(f"{method} {path}: {problem}, no attempts left", flush=True)
            raise HTTPException(status_code=503, detail="Room Booking Service unavailable")

        wait = 0.5 * (2 ** attempt)
        print(f"{method} {path}: {problem}, retry in {wait:g}s (attempt {attempt + 2}/{total_attempts})", flush=True)
        time.sleep(wait)

    raise HTTPException(status_code=503, detail="Room Booking Service unavailable")


def booking_path(exam: ExamRequest) -> str:
    # The same exam always uses the same booking ID.
    return f"/bookings/exam-{exam.id}"


def booking_purpose(exam: ExamRequest) -> str:
    return f"Exam {exam.id}: {exam.course_code}, {exam.students} students"


def matches_exam(old: dict, exam: ExamRequest) -> bool:
    return (old.get("id") == f"exam-{exam.id}"
            and old.get("day") == exam.day.isoformat()
            and old.get("start_hour") == exam.start_hour
            and old.get("end_hour") == exam.end_hour
            and old.get("purpose") == booking_purpose(exam))


def result(exam: ExamRequest, room: dict) -> dict:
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


@app.get("/config")
def config():
    return {
        "room_service_url": ROOM_SERVICE_URL,
        "timeout_seconds": ROOM_TIMEOUT,
        "max_retries": ROOM_MAX_RETRIES,
    }


@app.post("/exams", status_code=201)
def schedule_exam(exam: ExamRequest):
    path = booking_path(exam)

    # First check if we already booked this exam (for repeated POSTs).
    existing = call_room("GET", path)
    if existing.status_code == 200:
        previous = existing.json()
        if not matches_exam(previous, exam):
            raise HTTPException(409, "Exam ID already used for other details")
        selected = call_room("GET", f"/rooms/{previous['room_id']}")
        if selected.status_code != 200:
            raise HTTPException(503, "Previously booked room not found")
        return result(exam, selected.json())
    if existing.status_code != 404:
        raise HTTPException(503, "Could not check the existing booking")

    rooms_reply = call_room("GET", "/rooms")
    bookings_reply = call_room("GET", "/bookings")
    if rooms_reply.status_code != 200 or bookings_reply.status_code != 200:
        raise HTTPException(503, "Room data is unavailable")

    rooms = sorted(
        (room for room in rooms_reply.json() if room["capacity"] >= exam.students),
        key=lambda room: (room["capacity"], room["id"]),
    )
    existing_bookings = bookings_reply.json()

    for room in rooms:
        occupied = any(
            b["room_id"] == room["id"]
            and b["day"] == exam.day.isoformat()
            and exam.start_hour < b["end_hour"]
            and b["start_hour"] < exam.end_hour
            for b in existing_bookings
        )
        if occupied:
            continue

        data = {
            "room_id": room["id"],
            "day": exam.day.isoformat(),
            "start_hour": exam.start_hour,
            "end_hour": exam.end_hour,
            "purpose": booking_purpose(exam),
        }
        # PUT is safe to resend: same ID and same body do not create a second booking.
        saved = call_room("PUT", path, json=data)
        if saved.status_code in (200, 201):
            return result(exam, room)
        if saved.status_code in (404, 409):
            # A room may have been booked by somebody else since our GET.
            # Do not retry 404 or 409, as instructed.
            raise HTTPException(409, "Room no longer available for this exam")
        raise HTTPException(503, "Could not save the booking")

    raise HTTPException(409, "No free room is large enough")
