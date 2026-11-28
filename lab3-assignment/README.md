# Lab Assignment 3 - The Exam Scheduler Service

Student: Ahmed Hammam Mekki  
Student ID: 120230218

## What I built

I used the Room Booking Service from Assignment 2 and added a second FastAPI service for exams. The exam service is the client of the room service, like the two services in Lab 3.

For `POST /exams`, the scheduler reads the rooms and bookings, then chooses the **smallest available room that can fit all students**. Two bookings overlap only if they are for the same room and day and their times overlap. A booking ending at 12:00 does not conflict with one starting at 12:00.

The main answers are:

- **201**: exam booked, with the selected room in the response.
- **409**: no suitable free room, or this exam ID is already used with different details.
- **503**: the Room Booking Service could not be reached after retries.
- **422**: invalid exam data, such as an end time before the start time.

## How to run both services

The two Python files are in this `lab3-assignment` folder. Install the packages from the main `bswe4123-labs` folder first:

```powershell
python -m pip install -r requirements.txt
cd lab3-assignment
```

In **PowerShell terminal 1**, start the Room Booking Service on port 8001:

```powershell
$env:ROOM_DELAY = "0"
uvicorn room_service:app --port 8001
```

In **PowerShell terminal 2**, start the Exam Scheduler on a different port, 8002:

```powershell
$env:ROOM_SERVICE_URL = "http://127.0.0.1:8001"
$env:ROOM_TIMEOUT = "1.0"
$env:ROOM_MAX_RETRIES = "3"
uvicorn exam_scheduler:app --port 8002
```

Open `http://127.0.0.1:8002/config` to see the values being used. The defaults are the same as above, so it also runs without manually setting these variables. The timeout is **for each HTTP call**, and 3 retries means up to 4 attempts total.

Before booking exams, create some rooms from `http://127.0.0.1:8001/docs` with **POST /rooms**, for example:

```json
{"id": "B101", "building": "B", "capacity": 20}
{"id": "B102", "building": "B", "capacity": 35}
{"id": "C201", "building": "C", "capacity": 50}
```

Then open `http://127.0.0.1:8002/docs` and send **POST /exams**:

```json
{
  "id": "EX1",
  "course_code": "BSWE4321",
  "day": "2026-12-17",
  "start_hour": 10,
  "end_hour": 12,
  "students": 25
}
```

This should book **B102**, since B101 is too small and B102 is smaller than C201. To make the room service slow, stop it and change `$env:ROOM_DELAY = "0.8"` before starting it again. **Restarting the room service clears its in-memory rooms and bookings**, so add the rooms again after a restart.

## Step 1: Basic results

These are results from an actual local test (the test used ports 18081 and 18082 to avoid port conflicts):

```text
GET /config                           -> 200
POST EX1, 25 students                -> 201  room=B102
POST EX1 again, same details         -> 201  room=B102
Booking count after both requests    -> 1
POST EX1, different student count    -> 409
POST EX2, 30 students, same time     -> 201  room=C201
POST EX3, same time, no room free    -> 409
POST EX4, 90 students               -> 409
POST with end before start           -> 422
POST while room service stays down   -> 503
```

## Step 2: Configuration

The scheduler reads `ROOM_SERVICE_URL`, `ROOM_TIMEOUT`, and `ROOM_MAX_RETRIES` from environment variables when it starts. Here is the result of **GET /config** during the local test:

```json
{
  "room_service_url": "http://127.0.0.1:18081",
  "timeout_seconds": 0.6,
  "max_retries": 3
}
```

## Step 3: Retry and backoff

I retry when there is a timeout, a connection error, or a 5xx response. The wait before each retry is **0.5 s, 1 s, then 2 s**. I do **not** retry 404 or 409 because those are answers about the actual request, not a temporary connection problem.

I started with the room service running, stopped it, sent an exam request to the scheduler, and started the room service again while the request was retrying. After restarting it, I added the rooms again because the data is kept in memory.

This is the relevant log from that run:

```text
GET /bookings/exam-EX-RESTART: ConnectError, retry in 0.5s (attempt 2/4)
GET /bookings/exam-EX-RESTART: ConnectError, retry in 1s (attempt 3/4)
GET /bookings/exam-EX-RESTART: answered 404 on attempt 3/4
POST /exams with EX-RESTART: 201, room=B102, took 1.52 s
Number of bookings after the test: 1
```

The `404` in the log is normal: it means this exam booking did not exist yet, so the scheduler moved on to choosing a room. When I left the room service stopped, the four attempts failed and **POST /exams returned 503 after 3.52 s**. The retry mechanism also worked with simulated 5xx responses. A 404 or 409 was returned immediately without retrying.

**Why booking is safe to retry:** I use `PUT /bookings/exam-{exam_id}` with a fixed booking ID and the same request body. The first PUT creates the booking. If its reply is lost and the same PUT is sent again, the Room Booking Service returns the existing booking instead of creating another one. Sending the same exam request to the scheduler twice also left only **one** booking in the test. The scheduler checks for an existing exam before making a new booking.

There is one limitation in this small Lab 2 service: bookings are stored in memory, so restarting the room service loses them. A real system would need persistent storage to keep the booking and retry protection even after a crash.

## Step 4: Delay and timeout tests

I used `ROOM_DELAY` in the room service. Like Lab 3, it uses `await asyncio.sleep(...)` in HTTP middleware. I restarted the services for each test and sent a fresh exam request. These are the **measured** results from the local run:

| ROOM_DELAY (s) | ROOM_TIMEOUT (s) | POST /exams code | Response time |
|---:|---:|---:|---:|
| 0.00 | 1.00 | 201 | 0.02 s |
| 0.80 | 1.30 | 201 | 3.26 s |
| 0.80 | 0.25 | 503 | 4.55 s |

The first request was fast because there was no extra delay. In the second test, the timeout was longer than the 0.8-second delay, so the call worked, but the whole scheduling request took longer because it needed several HTTP calls. In the third test, **each call timed out too early**, so the retries did not help and the scheduler returned 503. The full request took about 4.55 seconds because the waiting between retries also adds time. A longer timeout can help with a slow server, but also makes the user wait longer if the service really is down.
