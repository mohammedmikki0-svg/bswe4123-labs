"""Call the booking API and show the response code for each case.

Start the service first, then run: python test_bookings.py
"""

import sys

import httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"

room = {"id": "B205", "building": "B", "capacity": 20}
room2 = {"id": "B206", "building": "B", "capacity": 12}
booking = {
    "room_id": "B205",
    "day": "2026-12-10",
    "start_hour": 10,
    "end_hour": 12,
    "purpose": "Study group",
}


def show(label, result, expected):
    print(f"{label:<39} -> {result.status_code}")
    assert result.status_code == expected, f"{label}: expected {expected}"
    return result


def main():
    with httpx.Client(base_url=base, timeout=5.0) as client:
        show("GET rooms (empty)", client.get("/rooms"), 200)
        show("POST room B205", client.post("/rooms", json=room), 201)
        show("POST room B206", client.post("/rooms", json=room2), 201)
        show("POST same room (already exists)", client.post("/rooms", json=room), 409)
        show("POST room with invalid capacity", client.post("/rooms", json={**room, "id": "BAD", "capacity": 0}), 422)
        show("GET rooms", client.get("/rooms"), 200)
        show("GET room B205", client.get("/rooms/B205"), 200)
        show("GET unknown room", client.get("/rooms/UNKNOWN"), 404)

        show("PUT booking BK1 (first time)", client.put("/bookings/BK1", json=booking), 201)
        count1 = len(client.get("/bookings").json())
        show("PUT booking BK1 (same request again)", client.put("/bookings/BK1", json=booking), 200)
        count2 = len(client.get("/bookings").json())
        print(f"Booking count before and after retry    -> {count1}, {count2}")
        assert count1 == count2 == 1

        show("GET booking BK1", client.get("/bookings/BK1"), 200)
        show("GET unknown booking", client.get("/bookings/MISSING"), 404)
        show("PUT overlap 11-13", client.put("/bookings/BK2", json={**booking, "start_hour": 11, "end_hour": 13}), 409)
        show("PUT adjacent booking 12-13", client.put("/bookings/BK2", json={**booking, "start_hour": 12, "end_hour": 13}), 201)
        show("PUT same time, different room", client.put("/bookings/BK3", json={**booking, "room_id": "B206"}), 201)
        show("PUT same ID but different data", client.put("/bookings/BK1", json={**booking, "purpose": "Meeting"}), 409)
        show("PUT booking with unknown room", client.put("/bookings/BK4", json={**booking, "room_id": "NONE"}), 404)
        show("PUT end before start", client.put("/bookings/BK4", json={**booking, "end_hour": 9}), 422)
        show("PUT time outside 08:00-20:00", client.put("/bookings/BK4", json={**booking, "start_hour": 7}), 422)
        show("PUT invalid date", client.put("/bookings/BK4", json={**booking, "day": "bad-date"}), 422)
        show("GET all bookings", client.get("/bookings"), 200)
        show("DELETE booking BK2", client.delete("/bookings/BK2"), 204)
        show("DELETE BK2 again", client.delete("/bookings/BK2"), 404)
        show("GET deleted booking", client.get("/bookings/BK2"), 404)

    print("All status code checks passed.")


if __name__ == "__main__":
    main()
