# Lab Assignment 7 - The Exam System in One Command

**Student:** Ahmed Hammam Mekki (120230218)
Built on my Lab 5 and Lab 6 assignments. Prepared with AI assistance, as permitted by the instructor.

## Start

```
docker compose up --build -d
```

Stop with `docker compose down` (add `-v` to delete the consumers' data).

| Service | Role | Host port |
|---|---|---|
| rabbitmq | broker | 15672 (web page only) |
| rooms | Room Booking Service | none |
| scheduler | Exam Scheduler | 8002 |
| notifier | writes the emails to an outbox | none |
| timetable | builds the timetable | none |

Schedule the 30 exams (no Python needed on the host):

```
docker compose exec scheduler python exams.py schedule-batch exams.csv
```

`powershell -ExecutionPolicy Bypass -File .\collect.ps1` runs all experiments and appends the outputs below.

## Step 1 - Image

- `requirements.txt` is copied and installed before the code, so a change in a `.py` file reuses the library layer.
- `.dockerignore` ignores everything except the files the image needs.
- The containers run as `appuser`. Consumer files are in `/data`, which that user owns.

## Step 2 - Compose

Services reach each other by service name (`rooms`, `rabbitmq`, `scheduler`). Settings are in `.env`, which holds only the default lab credentials. `localhost` appears only where a container checks its own health.

## Step 3 - Health and recovery

- `/health/live` only says the process runs. `/health/ready` of the scheduler also asks Room Booking once, with a 1 s timeout.
- The scheduler does not check RabbitMQ for readiness, because a booking succeeds without the broker (that event is then lost; an outbox would fix this).
- When Room Booking stops, the scheduler stays live but stops being ready, and Docker marks it unhealthy after 3 failed checks. Scheduling fails after the retries with 503 or 504. Docker does not restart a container only because it is unhealthy.
- When Room Booking starts again, the next check succeeds and the scheduler is healthy without a restart. The rooms are loaded again (`SEED_ROOMS`), but **bookings made before are lost**, because they are kept in memory.
- Consumers retry the connection after 1, 2, 4, 8 ... seconds (at most 30).

## Step 4 - Scaling

**Notifier, 3 copies.** All copies consume the same queue with `prefetch_count=1`, so each takes a new message when it finishes the previous one. They share one volume, so duplicate detection works across copies.

**Room Booking, 3 copies.** It cannot run correctly as 3 copies today. Each copy has its own bookings in memory and its own lock. A booking saved in one copy is not found in another, and the same room can be booked twice. To fix it, bookings must move to a shared database, and the overlap check and the insert must be one atomic operation there (a transaction or constraint).
