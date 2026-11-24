# Lab Assignment 2: A Campus Room Booking Service

**Course:** Distributed Software Systems Lab (BSWE 4123)  
**Student:** Ahmed Hammam Mekki  
**Student ID:** 120230218

## 1. API design

I made two resources: **rooms** and **bookings**. A room has `id`, `building`, and `capacity`. A booking has `room_id`, `day`, `start_hour`, `end_hour`, and `purpose`. The booking ID is included in the URL so the client can choose it.

The API operations are:

| Method | URI | Request body | Success code | Error codes |
|---|---|---|---|---|
| GET | `/rooms` | None | 200 | None |
| POST | `/rooms` | Room details | 201 | 409 (ID exists), 422 (invalid room) |
| GET | `/rooms/{room_id}` | None | 200 | 404 (not found) |
| PUT | `/bookings/{booking_id}` | Booking details | 201 (new), 200 (same retry) | 404 (room not found), 409 (overlap or reused ID with different details), 422 (invalid booking) |
| GET | `/bookings` | None | 200 | None |
| GET | `/bookings/{booking_id}` | None | 200 | 404 (not found) |
| DELETE | `/bookings/{booking_id}` | None | 204 | 404 (not found) |

A room request looks like this:

```json
{"id": "B205", "building": "B", "capacity": 20}
```

A booking request to `PUT /bookings/BK1` looks like this:

```json
{"room_id": "B205", "day": "2026-12-10", "start_hour": 10, "end_hour": 12, "purpose": "Study group"}
```

The hours must be between 8 and 20, with `end_hour` greater than `start_hour`. The date uses `YYYY-MM-DD`. Pydantic checks these fields and FastAPI returns 422 for invalid input.

For the same room on the same day, the code checks whether `new_start < existing_end` **and** `existing_start < new_end`. If both are true, the times overlap and the API returns 409. A booking from 10 to 12 and another from 12 to 13 are allowed.

## 2. How to run

From the main `bswe4123-labs` folder, install the requirements (same packages used in Lab 2):

```bash
python -m pip install -r requirements.txt
cd lab2-assignment
```

Run the service in one terminal:

```bash
uvicorn service:app --reload --port 8000
```

The API page is at `http://localhost:8000/docs`.

In another terminal, from the `lab2-assignment` folder, run:

```bash
python test_bookings.py
```

The script expects a fresh server with empty in-memory data. Restart the server before running the whole script again.

## 3. Client test output

This is the output I got from a local run of the service and the `httpx` client:

```text
GET rooms (empty)                       -> 200
POST room B205                          -> 201
POST room B206                          -> 201
POST same room (already exists)         -> 409
POST room with invalid capacity         -> 422
GET rooms                               -> 200
GET room B205                           -> 200
GET unknown room                        -> 404
PUT booking BK1 (first time)            -> 201
PUT booking BK1 (same request again)    -> 200
Booking count before and after retry    -> 1, 1
GET booking BK1                         -> 200
GET unknown booking                     -> 404
PUT overlap 11-13                       -> 409
PUT adjacent booking 12-13              -> 201
PUT same time, different room           -> 201
PUT same ID but different data          -> 409
PUT booking with unknown room           -> 404
PUT end before start                    -> 422
PUT time outside 08:00-20:00            -> 422
PUT invalid date                        -> 422
GET all bookings                        -> 200
DELETE booking BK2                      -> 204
DELETE BK2 again                        -> 404
GET deleted booking                     -> 404
All status code checks passed.
```

The overlap case (11 to 13) returned 409, while a booking starting at 12 succeeded. An unknown room or booking returned 404. Invalid hours, capacity, or date returned 422.

## 4. Safe retry of booking creation

I used **PUT `/bookings/{booking_id}`** instead of a POST that makes a new ID each time. The client gives the booking an ID such as `BK1`.

- The first request for `BK1` creates it and gives **201**.
- If the *same* request is repeated with the same ID and details, the API returns **200** and keeps the existing booking.
- If the same ID is sent with *different* details, the API returns **409**, so an existing booking is not silently changed.

In the test, the first `BK1` request gave 201 and the second gave 200. The number of bookings was **1 before and 1 after** the retry. This is useful when a response is lost in the network: the client can safely repeat the request without reserving the room twice.

The service stores rooms and bookings in Python dictionaries, as in Lab 2. This means the data is cleared when the service restarts. A real university system would need persistent shared storage for retries across server restarts. I used a lock to make the overlap check and saving one operation when multiple requests arrive.
