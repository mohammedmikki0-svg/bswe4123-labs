"""Test several copies of the Room Booking Service through the name "rooms".
Usage: docker compose exec scheduler python scale_rooms.py
"""
import socket
from datetime import date, timedelta

import httpx

URL = "http://rooms:8001"
print("addresses of 'rooms':", sorted({i[4][0] for i in socket.getaddrinfo("rooms", 8001, socket.AF_INET)}))
day = (date.today() + timedelta(days=200)).isoformat()


def booking(n):
    return {"room_id": "B101", "exam_id": f"EXAM-{n}", "course_code": "BSWE4123",
            "day": day, "start_hour": 8, "end_hour": 10, "purpose": "scale test"}


print("\nSame room and time, 6 different exams (one copy would accept only 1):")
for n in range(9001, 9007):
    r = httpx.put(f"{URL}/bookings/exam-EXAM-{n}", json=booking(n))
    print(f"  PUT EXAM-{n}: {r.status_code}")

print("\nRead the first booking 9 times:")
print(" ", [httpx.get(f"{URL}/bookings/exam-EXAM-9001").status_code for _ in range(9)])

print("\nWho answers:")
for _ in range(9):
    print(" ", httpx.get(f"{URL}/health/ready").json())
