"""Room Booking Service based on Lab Assignment 3, with Lab 4 observability."""

import asyncio
import os
import random
import socket
from datetime import date
from threading import Lock
from typing import Annotated

from fastapi import FastAPI, HTTPException, Path, Request, Response, status
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from observability import setup

app = FastAPI(title="Room Booking Service - Lab Assignment 4")
DELAY = float(os.getenv("ROOM_DELAY", "0"))
FAIL_RATE = float(os.getenv("ROOM_FAIL_RATE", "0"))
if not 0 <= FAIL_RATE <= 1:
    raise ValueError("ROOM_FAIL_RATE must be between 0 and 1")
if DELAY < 0:
    raise ValueError("ROOM_DELAY cannot be negative")
seed = os.getenv("ROOM_RANDOM_SEED")
if seed is not None:
    random.seed(int(seed))


@app.middleware("http")
async def slow_down_or_fail(request: Request, call_next):
    if DELAY:
        await asyncio.sleep(DELAY)
    # Simulate an unreliable dependency, like COURSES_FAIL_RATE in Lab 4.
    if random.random() < FAIL_RATE:
        raise RuntimeError("simulated room service failure")
    return await call_next(request)


# Added after delay middleware so it wraps and logs failures too.
log = setup(app, "rooms")

ExamId = Annotated[str, Path(pattern=r"^exam-EXAM-[0-9]{4}$")]


class Room(BaseModel):
    id: str = Field(min_length=1, max_length=15)
    building: str = Field(min_length=1)
    capacity: int = Field(ge=1, le=500)


class BookingData(BaseModel):
    room_id: str = Field(min_length=1)
    exam_id: str = Field(pattern=r"^EXAM-[0-9]{4}$")
    course_code: str = Field(pattern=r"^[A-Z]{4}[0-9]{4}$")
    day: date
    start_hour: int = Field(ge=8, lt=20)
    end_hour: int = Field(gt=8, le=20)
    purpose: str = Field(min_length=1)

    @field_validator("day")
    @classmethod
    def future_or_today(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("exam day must not be in the past")
        return value

    @field_validator("end_hour")
    @classmethod
    def check_hours(cls, value: int, info: ValidationInfo) -> int:
        start = info.data.get("start_hour")
        if start is not None and value <= start:
            raise ValueError("end_hour must be after start_hour")
        return value


class Booking(BookingData):
    id: str


rooms: dict[str, Room] = {}
bookings: dict[str, Booking] = {}
data_lock = Lock()


# Lab 7: rooms loaded at start-up, so an empty machine (or a restart) can book at once.
if os.getenv("SEED_ROOMS", "0") == "1":
    for room_id, building, capacity in (("B101", "B", 35), ("B102", "B", 80),
                                        ("B103", "B", 120), ("C201", "C", 200)):
        rooms[room_id] = Room(id=room_id, building=building, capacity=capacity)


@app.get("/health/live")
def live():
    """Is the process running?"""
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """Data is in memory, so the service is ready once it runs."""
    return {"status": "ready", "container": socket.gethostname(), "bookings": len(bookings)}


@app.get("/rooms")
def list_rooms() -> list[Room]:
    with data_lock:
        return list(rooms.values())


@app.post("/rooms", status_code=201)
def create_room(room: Room) -> Room:
    with data_lock:
        if room.id in rooms:
            raise HTTPException(409, "Room already exists")
        rooms[room.id] = room
    log.info("room created", extra={"fields": {"room_id": room.id, "capacity": room.capacity}})
    return room


@app.get("/rooms/{room_id}")
def get_room(room_id: str) -> Room:
    with data_lock:
        if room_id not in rooms:
            raise HTTPException(404, "Room not found")
        return rooms[room_id]


@app.get("/bookings")
def list_bookings() -> list[Booking]:
    with data_lock:
        return list(bookings.values())


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: ExamId) -> Booking:
    with data_lock:
        if booking_id not in bookings:
            raise HTTPException(404, "Booking not found")
        return bookings[booking_id]


@app.put("/bookings/{booking_id}", status_code=201)
def save_booking(booking_id: ExamId, data: BookingData, response: Response) -> Booking:
    if booking_id != f"exam-{data.exam_id}":
        raise HTTPException(422, "Booking ID and exam ID must match")
    with data_lock:
        if booking_id in bookings:
            old = bookings[booking_id]
            if old.model_dump(exclude={"id"}) == data.model_dump():
                response.status_code = status.HTTP_200_OK
                log.info("booking replay", extra={"fields": {"booking_id": booking_id}})
                return old
            raise HTTPException(409, "Booking ID already used with different details")
        if data.room_id not in rooms:
            raise HTTPException(404, "Room not found")
        for old in bookings.values():
            overlap = data.start_hour < old.end_hour and old.start_hour < data.end_hour
            if old.room_id == data.room_id and old.day == data.day and overlap:
                raise HTTPException(409, "Booking overlaps an existing booking")
        booked = Booking(id=booking_id, **data.model_dump())
        bookings[booking_id] = booked
    log.info("booking created", extra={"fields": {"booking_id": booking_id, "room_id": data.room_id}})
    return booked


@app.delete("/bookings/{booking_id}", status_code=204)
def delete_booking(booking_id: ExamId) -> Response:
    with data_lock:
        if booking_id not in bookings:
            raise HTTPException(404, "Booking not found")
        del bookings[booking_id]
    log.info("booking deleted", extra={"fields": {"booking_id": booking_id}})
    return Response(status_code=204)
