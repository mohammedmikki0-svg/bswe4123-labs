"""Room Booking Service from Lab Assignment 2, with a test delay for Lab 3."""

import asyncio
import os
from datetime import date
from threading import Lock

from fastapi import FastAPI, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, model_validator

app = FastAPI(title="Campus Room Booking Service")
DELAY = float(os.getenv("ROOM_DELAY", "0"))


@app.middleware("http")
async def slow_down(request: Request, call_next):
    # Like Lab 3: make every request slower without blocking the event loop.
    if DELAY > 0:
        await asyncio.sleep(DELAY)
    return await call_next(request)


class Room(BaseModel):
    id: str = Field(min_length=1, max_length=15)
    building: str = Field(min_length=1)
    capacity: int = Field(ge=1)


class BookingData(BaseModel):
    room_id: str = Field(min_length=1)
    day: date
    start_hour: int = Field(ge=8, lt=20)
    end_hour: int = Field(gt=8, le=20)
    purpose: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_hours(self):
        if self.end_hour <= self.start_hour:
            raise ValueError("end_hour must be after start_hour")
        return self


class Booking(BookingData):
    id: str


# Lab 2 data is still in memory, so a restart clears rooms and bookings.
rooms: dict[str, Room] = {}
bookings: dict[str, Booking] = {}
data_lock = Lock()


@app.post("/rooms", status_code=201)
def create_room(room: Room) -> Room:
    with data_lock:
        if room.id in rooms:
            raise HTTPException(409, "Room already exists")
        rooms[room.id] = room
    return room


@app.get("/rooms")
def list_rooms() -> list[Room]:
    with data_lock:
        return list(rooms.values())


@app.get("/rooms/{room_id}")
def get_room(room_id: str) -> Room:
    with data_lock:
        if room_id not in rooms:
            raise HTTPException(404, "Room not found")
        return rooms[room_id]


@app.put("/bookings/{booking_id}", status_code=201)
def save_booking(booking_id: str, data: BookingData, response: Response) -> Booking:
    with data_lock:
        if booking_id in bookings:
            old = bookings[booking_id]
            # If a reply got lost, repeating the same PUT must not add a booking.
            if old.model_dump(exclude={"id"}) == data.model_dump():
                response.status_code = status.HTTP_200_OK
                return old
            raise HTTPException(409, "This booking ID is already used")

        if data.room_id not in rooms:
            raise HTTPException(404, "Room not found")

        for old in bookings.values():
            same_room_and_day = old.room_id == data.room_id and old.day == data.day
            overlap = data.start_hour < old.end_hour and old.start_hour < data.end_hour
            if same_room_and_day and overlap:
                raise HTTPException(409, "Booking time overlaps an existing booking")

        booking = Booking(id=booking_id, **data.model_dump())
        bookings[booking_id] = booking
        return booking


@app.get("/bookings")
def list_bookings() -> list[Booking]:
    with data_lock:
        return list(bookings.values())


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: str) -> Booking:
    with data_lock:
        if booking_id not in bookings:
            raise HTTPException(404, "Booking not found")
        return bookings[booking_id]


@app.delete("/bookings/{booking_id}", status_code=204)
def delete_booking(booking_id: str):
    with data_lock:
        if booking_id not in bookings:
            raise HTTPException(404, "Booking not found")
        del bookings[booking_id]
    return Response(status_code=204)
