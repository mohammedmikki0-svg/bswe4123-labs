# Lab Assignment 4 – Making the Exam Scheduler Observable

**Course:** Distributed Software Systems Lab (BSWE 4123)  
**Student:** Ahmed Hammam Mekki  
**Student ID:** 120230218

## What I changed

I started with my Lab Assignment 3 Exam Scheduler and Room Booking Service. I added a shared `observability.py` module, based on the approach in Lab 4, so both services return the same error shape and log what happens. They still communicate over HTTP on different ports.

- Both services validate exam ids (`EXAM-0001`), course codes (`BSWE4321`), hours (`08:00–20:00`, with end after start), student count (`1–500`), and non-past dates. The room service checks those fields when it receives a booking. Pydantic can report several invalid fields together in one 422 response.
- The common error shape is `{"error": {"status": 422, "message": "...", "request_id": "...", "details": [...]}}`. It also handles 404/409/500/502/503/504 in the same format.
- Each HTTP request gets one `X-Request-ID`, which the scheduler passes to the room service on **every downstream call and every retry**. Each request leaves a JSON log line, plus useful event lines (retry, booking created, etc.).
- The room service can be slowed with `ROOM_DELAY` or fail randomly with `ROOM_FAIL_RATE`. The scheduler retries timeouts, connection errors and upstream 5xx with exponential backoff, but never retries 404 or 409.
- Booking creation uses `PUT /bookings/exam-EXAM-0001`. Repeating the same ID and body gives 200 and does not add a second booking. The scheduler also checks an existing exam before trying to create another booking.

The room and booking records are kept in Python dictionaries, as in our previous lab. **They are lost after a room service restart.** For real use, a shared persistent database would be needed to keep them after a restart or across multiple processes.

## Files

- `exam_scheduler.py` – main API with `POST /exams` and `GET /config`.
- `room_service.py` – room/booking API, validation, delay and simulated 30% failure.
- `observability.py` – common error responses, JSON logs and correlation ids.
- `load_test.py` – creates rooms and sends 50 different exam requests.
- `analyze_logs.py` – reads the local logs and counts retries and percentiles.
- `.gitignore` – prevents `.log` and local output files from being committed.

## Run both services (Windows PowerShell)

In the repository root, install dependencies (the `requirements.txt` is already at root):

```powershell
python -m pip install -r requirements.txt
cd lab4-assignment
```

**Terminal 1 – Room Booking Service:**

```powershell
$env:ROOM_DELAY = "0"
$env:ROOM_FAIL_RATE = "0.3"
$env:ROOM_RANDOM_SEED = "204"   # optional, to repeat a similar test
$env:LOG_FILE = "room.log"
uvicorn room_service:app --port 8001 --no-access-log
```

**Terminal 2 – Exam Scheduler:**

```powershell
$env:ROOM_SERVICE_URL = "http://127.0.0.1:8001"
$env:ROOM_TIMEOUT = "0.5"
$env:ROOM_MAX_RETRIES = "3"
$env:BACKOFF_BASE = "0.05"       # shorter backoff for the 50-request lab test
$env:LOG_FILE = "scheduler.log"
uvicorn exam_scheduler:app --port 8002 --no-access-log
```

**Terminal 3 – Client and log analysis:**

```powershell
python load_test.py 50
python analyze_logs.py room.log scheduler.log
python analyze_logs.py room.log scheduler.log --id lab4-batch-0001
```

The default backoff base in the scheduler is **0.5 s** (then 1 and 2 s). I set it to **0.05 s** during the 50-request experiment to make the test quicker. To test the other error statuses, restart the services with `ROOM_FAIL_RATE=1` for upstream 502, stop the room service for 503, or set `ROOM_DELAY=0.7` with `ROOM_TIMEOUT=0.25` for 504. Environment variables are read when each service starts, so restart it after changing them. Keep `.log` files locally, **do not upload them to GitHub**.

For a quick check of the endpoints, open `http://localhost:8001/docs` and `http://localhost:8002/docs`. `GET /config` on the scheduler shows the room URL, timeout, maximum retries, and backoff setting currently in use.

## Step 1 – Validation and one error format

For an invalid exam I submitted `id="wrong"`, `course_code="bad"`, `students=0`, an old date, and `end_hour=8`. The service gave **one HTTP 422** with **five** errors: `id`, `course_code`, `students`, `day`, and `end_hour`. It did not try to contact the room service. I also tested the room service directly with multiple invalid booking fields and received one 422. For a valid-range example of incorrect hour order, `start_hour=11` with `end_hour=10` is rejected as well.

Example shape of the response (field messages shortened for readability):

```json
{"error": {"status": 422, "message": "The request is not valid", "request_id": "lab4-scenario-422", "details": [{"field": "id", "problem": "bad pattern"}, {"field": "course_code", "problem": "bad pattern"}, {"field": "day", "problem": "date is in the past"}, {"field": "end_hour", "problem": "out of range"}, {"field": "students", "problem": "must be >= 1"}]}}
```

## Step 2 – How the request id helps

The middleware takes `X-Request-ID` from the client or creates one. `observability.py` stores it in a `ContextVar` while handling that request. This avoids mixing the ids of different students handled at the same time. The scheduler always forwards the id to the room service, including after timeouts or retries. This makes it possible to search one id and follow that request through **both** logs instead of guessing which lines belong together. The logger also records method, path, status and duration, and retry events include the attempt number and reason.

## Step 3 – Six tested situations

The durations below were **measured** from a local run, so they can differ on another machine.

| Case | Situation | Code | Time (ms) | What the exams office should do |
|---|---|---:|---:|---|
| 201 | A free suitable room was booked | 201 | 22.2 | Keep the confirmation; no retry needed |
| 409 | No room is large enough | 409 | 11.9 | Choose another time or add a larger room |
| 422 | Bad fields in the exam request | 422 | 12.7 | Fix all input errors, then send again |
| 503 | Room service cannot be reached | 503 | 160.4 | Check connection / restart room service, try later |
| 502 | Room service kept returning HTTP 5xx | 502 | 166.5 | Report upstream failure; retry later when healthy |
| 504 | Room service responded too slowly | 504 | 915.4 | Check its delay/load and adjust timeout if needed |

The 502 test used `ROOM_FAIL_RATE=1` to make every room-service attempt return 500, and the scheduler returned 502 after its retries. The 503 test stopped the room service. The 504 test used a delay of 0.7 s with a 0.25 s timeout. A known 404 from checking if a booking exists is **not retried**; it simply means the exam has not been booked yet. A definite 409 is also not retried.

## Step 4 – Fifty requests with 30% failure rate

I set `ROOM_FAIL_RATE=0.3` and sent **50** different `POST /exams` requests. I used four rooms and a different day per exam to avoid intentional room conflicts, so the test focuses on transient failures and retries.

The JSON log summary from the actual run was:

```text
POST /exams requests: 50
Status counts: {201: 49, 502: 1}
Succeeded after at least one retry: 32
p50 (ms): 59.4
p95 (ms): 266.0
```

**What the numbers mean:** 49 exams were booked, one ended with 502 after exhausting its retries, and 32 of the successful exams needed at least one retry on a downstream call. p50 is the median request duration (half finished at or below this value); p95 is the time below which about 95% finished. The p95 is higher because some requests needed backoff and extra attempts. These are measurements from the **scheduler request logs**; the separate client stopwatch included slightly more network overhead (p50 60.5 ms, p95 267.1 ms).

### Full trail of a request that succeeded on a later attempt

**Request ID:** `lab4-batch-0001`. All the JSON lines below come from the two services' local log files, sorted by timestamp; they show retries for failed room-service calls and then a final successful booking. The same request id appears in both services.

```jsonl
{"time": "2026-12-04T07:36:27.475+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "request", "method": "GET", "path": "/bookings/exam-EXAM-0001", "status": 404, "duration_ms": 0.7}
{"time": "2026-12-04T07:36:27.475+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "room service response", "method": "GET", "path": "/bookings/exam-EXAM-0001", "attempt": 1, "upstream_status": 404, "duration_ms": 2.8}
{"time": "2026-12-04T07:36:27.476+00:00", "level": "ERROR", "service": "rooms", "request_id": "lab4-batch-0001", "message": "unhandled error", "exception": "RuntimeError"}
{"time": "2026-12-04T07:36:27.476+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "request", "method": "GET", "path": "/rooms", "status": 500, "duration_ms": 0.2}
{"time": "2026-12-04T07:36:27.477+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "room service response", "method": "GET", "path": "/rooms", "attempt": 1, "upstream_status": 500, "duration_ms": 1.1}
{"time": "2026-12-04T07:36:27.477+00:00", "level": "WARNING", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "retry", "path": "/rooms", "attempt": 2, "reason": "HTTP 500", "backoff_seconds": 0.05}
{"time": "2026-12-04T07:36:27.528+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "request", "method": "GET", "path": "/rooms", "status": 200, "duration_ms": 0.8}
{"time": "2026-12-04T07:36:27.529+00:00", "level": "ERROR", "service": "rooms", "request_id": "lab4-batch-0001", "message": "unhandled error", "exception": "RuntimeError"}
{"time": "2026-12-04T07:36:27.529+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "room service response", "method": "GET", "path": "/rooms", "attempt": 2, "upstream_status": 200, "duration_ms": 2.0}
{"time": "2026-12-04T07:36:27.530+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "request", "method": "GET", "path": "/bookings", "status": 500, "duration_ms": 0.2}
{"time": "2026-12-04T07:36:27.530+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "room service response", "method": "GET", "path": "/bookings", "attempt": 1, "upstream_status": 500, "duration_ms": 0.9}
{"time": "2026-12-04T07:36:27.530+00:00", "level": "WARNING", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "retry", "path": "/bookings", "attempt": 2, "reason": "HTTP 500", "backoff_seconds": 0.05}
{"time": "2026-12-04T07:36:27.581+00:00", "level": "ERROR", "service": "rooms", "request_id": "lab4-batch-0001", "message": "unhandled error", "exception": "RuntimeError"}
{"time": "2026-12-04T07:36:27.582+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "request", "method": "GET", "path": "/bookings", "status": 500, "duration_ms": 0.5}
{"time": "2026-12-04T07:36:27.582+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "room service response", "method": "GET", "path": "/bookings", "attempt": 2, "upstream_status": 500, "duration_ms": 1.8}
{"time": "2026-12-04T07:36:27.582+00:00", "level": "WARNING", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "retry", "path": "/bookings", "attempt": 3, "reason": "HTTP 500", "backoff_seconds": 0.1}
{"time": "2026-12-04T07:36:27.684+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "request", "method": "GET", "path": "/bookings", "status": 200, "duration_ms": 0.8}
{"time": "2026-12-04T07:36:27.684+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "room service response", "method": "GET", "path": "/bookings", "attempt": 3, "upstream_status": 200, "duration_ms": 2.1}
{"time": "2026-12-04T07:36:27.686+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "booking created", "booking_id": "exam-EXAM-0001", "room_id": "B101"}
{"time": "2026-12-04T07:36:27.687+00:00", "level": "INFO", "service": "rooms", "request_id": "lab4-batch-0001", "message": "request", "method": "PUT", "path": "/bookings/exam-EXAM-0001", "status": 201, "duration_ms": 1.8}
{"time": "2026-12-04T07:36:27.687+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "room service response", "method": "PUT", "path": "/bookings/exam-EXAM-0001", "attempt": 1, "upstream_status": 201, "duration_ms": 2.6}
{"time": "2026-12-04T07:36:27.687+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "exam booked", "exam_id": "EXAM-0001", "room_id": "B101"}
{"time": "2026-12-04T07:36:27.688+00:00", "level": "INFO", "service": "scheduler", "request_id": "lab4-batch-0001", "message": "request", "method": "POST", "path": "/exams", "status": 201, "duration_ms": 217.2}
```

The initial lookup gave 404 (meaning the booking did not exist), then some downstream requests got simulated 500 errors. The scheduler retried those 5xx responses and finally saved the exam. The whole request ended with 201. Keeping one request id on every call and retry made it easy to reconstruct this path, even though many requests were being processed.

### Short conclusion

This lab showed me that one clear error format and a consistent request id make failures much easier to diagnose. Retries help with temporary failures, but they make some responses slower and do not guarantee success if the other service stays down. Since I use a fixed booking id, a repeated PUT does not create a duplicate booking during the lifetime of the room service.
