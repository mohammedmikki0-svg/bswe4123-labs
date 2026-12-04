# Lab Assignment 5: A Safe Client for the Exams Office

**Course:** Distributed Software Systems Lab (BSWE 4123)  
**Student:** Ahmed Hammam Mekki  
**Student ID:** 120230218

## What I built

I continued the Room Booking Service and Exam Scheduler from Assignments 3 and 4. I added an `exams.py` command-line client and `Idempotency-Key` handling to `POST /exams`. The client can list rooms, schedule one exam, look up a booking, or schedule a CSV file. I tested it with **30 exams**.

I kept the same `X-Request-ID` and `Idempotency-Key` across each retry. The client prints `UNKNOWN` if *no response* comes back, because the server may have already saved the booking. A 4xx reply is a definite answer, so the client does not retry that request. A POST is retried only if it has an idempotency key.

### Files in this folder

- `exams.py`: the client (`rooms`, `schedule`, `show`, `schedule-batch`).
- `exam_scheduler.py`: accepts `POST /exams`, supports `Idempotency-Key` and `GET /exams/{id}`, and can simulate losing the first reply.
- `room_service.py`: the Room Booking Service carried forward from Assignment 4, with fixed booking IDs and JSON logs.
- `observability.py`: the same JSON error format, request IDs and structured logging from Assignment 4.
- `prepare_rooms.py`: creates four rooms for the tests.
- `exams.csv`: 30 sample exams (EXAM-0101 through EXAM-0130) on future dates, with different time slots.
- `analyze_logs.py`: reports response-time percentiles and lets me trace one request across the three logs.
- `.gitignore`: prevents `.log`, local Python caches, and environment files being committed.

## How to run it (Windows PowerShell)

From the **repository root**, install dependencies once:

```powershell
python -m pip install -r requirements.txt
cd lab5-assignment
```

Use three terminals. Make sure every terminal is in the `lab5-assignment` folder.

**Terminal 1 – Room Booking Service (port 8001):**

```powershell
$env:ROOM_DELAY="0"
$env:ROOM_FAIL_RATE="0"
$env:LOG_FILE="room.log"
python -m uvicorn room_service:app --port 8001 --no-access-log
```

**Terminal 2 – Exam Scheduler (port 8002):**

```powershell
$env:ROOM_SERVICE_URL="http://127.0.0.1:8001"
$env:ROOM_TIMEOUT="1"
$env:ROOM_MAX_RETRIES="3"
$env:LOG_FILE="scheduler.log"
$env:LOSE_FIRST_REPLY="0"
python -m uvicorn exam_scheduler:app --port 8002 --no-access-log
```

**Terminal 3 – client commands:**

```powershell
$env:EXAMS_ROOM_URL="http://127.0.0.1:8001"
$env:EXAMS_SCHEDULER_URL="http://127.0.0.1:8002"
$env:EXAMS_TIMEOUT="2"
$env:EXAMS_RETRIES="3"
$env:EXAMS_LOG_FILE="client.log"
python prepare_rooms.py
python exams.py rooms
python exams.py schedule EXAM-0101 BSWE1001 2027-02-01 8 10 25
python exams.py show EXAM-0101
python exams.py schedule-batch exams.csv
```

`prepare_rooms.py` can be rerun: rooms that already exist give `409` rather than being created twice. The sample batch includes `EXAM-0101`, so if I run its single-exam example first, the batch will report one replay instead of a new booking. For exact numbers below, I used a **fresh server** and ran the batch without the single-exam command first. The services currently keep bookings and reply keys in Python memory, so do not restart them between the two runs in the stop/resume test.

## Task 1: client commands and honest errors

All four required commands are implemented:

| Command | What it does |
|---|---|
| `python exams.py rooms` | GET the room list |
| `python exams.py schedule EXAM-0101 BSWE1001 2027-02-01 8 10 25` | POST one exam |
| `python exams.py show EXAM-0101` | GET an existing exam booking |
| `python exams.py schedule-batch exams.csv` | POST every exam in the CSV |

Every printed result has the request id. On a 422 answer the client prints every field and its validation problem, not just a generic message. If no reply is received, it says `UNKNOWN` instead of claiming failure.

I tested a malformed exam with an invalid id and course code, a past date, reversed hours, and zero students. It got **422 with five validation problems**. Changing the body while keeping a previously used `Idempotency-Key` also got **422**.

## Task 2: why it is safe to retry

The scheduler saves a successful answer under a supplied `Idempotency-Key`, together with a SHA-256 fingerprint of the exam body.

- **Same key, same body:** return the saved `201` answer with `Idempotent-Replayed: true`, without making a second booking.
- **Same key, different body:** return `422`.
- **Same key while the first attempt is still working:** return `409` instead of starting a second copy.
- **A failed operation:** release the in-progress key without saving a successful answer, so a later attempt can try again.

The batch client makes the key deterministically from each exam id (a SHA-256 digest of `exam-scheduler:` plus that id), so rerunning the file produces the **same keys**. `X-Request-ID` is kept constant during an operation's retries to connect the client, scheduler and room logs. The fixed `PUT /bookings/exam-EXAM-0101` ID in the Room Booking Service is another safety check.

## Task 3: the 30-exam batch experiments

I used four seeded rooms, 30 different exam IDs, and 10 future dates with non-overlapping time slots. This is the output from real runs of the two local services:

| Test | New | Replayed | Rejected | Unknown |
|---|---:|---:|---:|---:|
| Fresh complete batch | 30 | 0 | 0 | 0 |
| Interrupted after 15 completed lines | 15 | 0 | 0 | 0 |
| Same CSV restarted from the beginning | 15 | 15 | 0 | 0 |
| Same CSV run once more | 0 | 30 | 0 | 0 |
| Fresh services, first replies intentionally lost | 0 | 30 | 0 | 0 |

I used `python exams.py schedule-batch exams.csv --stop-after 15` to reproduce a `Ctrl+C` interruption in a repeatable way. The next full run created the remaining 15 and recognized the first 15 as replays. I queried `GET /bookings` after the runs: **exactly 30 bookings, with 30 distinct exam IDs**. None was booked twice.

For the lost-reply test I restarted the two services fresh and ran the scheduler with:

```powershell
$env:LOSE_FIRST_REPLY="1"
$env:LOST_REPLY_SECONDS="0.75"
```

In the client terminal I used:

```powershell
$env:EXAMS_TIMEOUT="0.22"
$env:EXAMS_BACKOFF="0.04"
python exams.py schedule-batch exams.csv
```

The scheduler *saved the exam first*, then held the first reply for 0.75 seconds. The client timed out after 0.22 seconds and sent the **same key** again. The second answer was replayed. All 30 rows finished as replayed, without duplicate bookings.

I also tested `schedule ... --no-key` while first replies were being lost: the client printed `UNKNOWN`, but querying the room bookings confirmed that the server had made the booking. That is why an unanswered request should not be printed as a definite failure.

## Task 4: measured p50 and p95 times

For a clean *performance* run I started fresh services, set `ROOM_DELAY=0.04` seconds, and ran one 30-exam batch with no lost replies. The local JSON logs gave:

| Seen by | Request | Count | p50 (ms) | p95 (ms) |
|---|---|---:|---:|---:|
| Client | `POST /exams` | 30 | **178.8** | **181.8** |
| Exam Scheduler | `POST /exams` | 30 | **170.3** | **172.0** |
| Room Booking Service | `PUT /bookings/{id}` | 30 | **41.5** | **42.2** |

*p50* is the middle response time; *p95* is the time that about 95% of requests finished within. The room-service measurement is just the final `PUT` call, so it is smaller than the whole scheduler operation. The scheduler also checks the old booking, lists rooms and bookings, chooses a room, and waits for the separate HTTP calls. The client time includes all scheduler work and the client/server communication. If the first reply is lost, the client time also includes a timeout, backoff and replay. This is why user-side metrics matter.

### Full log trail for one exam with a lost first reply

Exam: `EXAM-0101`. Request ID: **`2a98060b0db7`**. These are the **actual JSON log lines** from the client, scheduler and room service, sorted by their UTC timestamps (15 lines). The log files themselves were kept locally and are not in GitHub.

```jsonl
{"time": "2026-12-04T07:51:26.649+00:00", "level": "INFO", "service": "rooms", "request_id": "2a98060b0db7", "message": "request", "method": "GET", "path": "/bookings/exam-EXAM-0101", "status": 404, "duration_ms": 0.8}
{"time": "2026-12-04T07:51:26.650+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "room service response", "method": "GET", "path": "/bookings/exam-EXAM-0101", "attempt": 1, "upstream_status": 404, "duration_ms": 3.2}
{"time": "2026-12-04T07:51:26.651+00:00", "level": "INFO", "service": "rooms", "request_id": "2a98060b0db7", "message": "request", "method": "GET", "path": "/rooms", "status": 200, "duration_ms": 0.5}
{"time": "2026-12-04T07:51:26.652+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "room service response", "method": "GET", "path": "/rooms", "attempt": 1, "upstream_status": 200, "duration_ms": 1.4}
{"time": "2026-12-04T07:51:26.653+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "room service response", "method": "GET", "path": "/bookings", "attempt": 1, "upstream_status": 200, "duration_ms": 1.2}
{"time": "2026-12-04T07:51:26.653+00:00", "level": "INFO", "service": "rooms", "request_id": "2a98060b0db7", "message": "request", "method": "GET", "path": "/bookings", "status": 200, "duration_ms": 0.5}
{"time": "2026-12-04T07:51:26.654+00:00", "level": "INFO", "service": "rooms", "request_id": "2a98060b0db7", "message": "booking created", "booking_id": "exam-EXAM-0101", "room_id": "B101"}
{"time": "2026-12-04T07:51:26.655+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "room service response", "method": "PUT", "path": "/bookings/exam-EXAM-0101", "attempt": 1, "upstream_status": 201, "duration_ms": 2.1}
{"time": "2026-12-04T07:51:26.655+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "exam booked", "exam_id": "EXAM-0101", "room_id": "B101"}
{"time": "2026-12-04T07:51:26.655+00:00", "level": "INFO", "service": "rooms", "request_id": "2a98060b0db7", "message": "request", "method": "PUT", "path": "/bookings/exam-EXAM-0101", "status": 201, "duration_ms": 1.3}
{"time": "2026-12-04T07:51:26.865+00:00", "level": "WARNING", "service": "client", "request_id": "2a98060b0db7", "message": "attempt failed", "method": "POST", "path": "/exams", "attempt": 1, "reason": "timeout"}
{"time": "2026-12-04T07:51:26.907+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "idempotent replay", "key": "3b8b28ca0c934770955ee18bb2f8bb48", "exam_id": "EXAM-0101"}
{"time": "2026-12-04T07:51:26.908+00:00", "level": "INFO", "service": "client", "request_id": "2a98060b0db7", "message": "request", "method": "POST", "path": "/exams", "status": 201, "attempts": 2, "replayed": true, "duration_ms": 309.2}
{"time": "2026-12-04T07:51:26.908+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "request", "method": "POST", "path": "/exams", "status": 201, "duration_ms": 1.2}
{"time": "2026-12-04T07:51:27.406+00:00", "level": "INFO", "service": "scheduler", "request_id": "2a98060b0db7", "message": "request", "method": "POST", "path": "/exams", "status": 201, "duration_ms": 761.2}
```

The Room Booking Service first returned 404 for the booking lookup (not booked yet), then the scheduler read the rooms and bookings, and `PUT` created one booking (201). The client got **no first reply**, recorded a timeout, and sent the same operation again. The scheduler then logged `idempotent replay` and returned the saved answer with 201. The first delayed scheduler response finished **later**, which is visible in the final log line even though the client had already succeeded on attempt 2.

## Short note on limitations

This is a lab prototype. Both services keep data in memory. Restarting a service loses its records and, for the scheduler, its saved keys. For a real exams office I would store bookings and idempotency records in a shared persistent database with atomic transactions, so retries remain safe after restarts and across multiple server processes. I did not commit any `.log` files.
