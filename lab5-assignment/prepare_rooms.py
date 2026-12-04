"""Seed four campus rooms. Run once after starting a fresh Room Booking Service."""
import os
import httpx

url = os.getenv("EXAMS_ROOM_URL", "http://127.0.0.1:8001").rstrip("/")
rooms = [
    {"id": "B101", "building": "B", "capacity": 35},
    {"id": "B102", "building": "B", "capacity": 80},
    {"id": "B103", "building": "B", "capacity": 120},
    {"id": "C201", "building": "C", "capacity": 200},
]
with httpx.Client(timeout=5.0) as client:
    for room in rooms:
        result = client.post(url + "/rooms", json=room)
        print(f"{room['id']} -> {result.status_code}")
        if result.status_code not in (201, 409):
            raise RuntimeError(result.text)
