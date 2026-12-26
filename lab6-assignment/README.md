# Lab Assignment 6 — Event-Driven Exam Notifications

**Course:** BSWE 4123 — Distributed Software Systems Lab  
**Student:** Ahmed Hammam Mekki  
**Student ID:** 120230218

## Relationship to Lab 5

This folder extends the existing Lab 5 Exam Scheduler and Room Booking Service. Keep the original `lab5-assignment/` unchanged. The Lab 5 client still schedules exams through `POST /exams`; after the scheduler has successfully booked the room, it publishes an `exam.scheduled` event.

## Files

- `event_bus.py`: durable topic exchange, durable consumer queues, worker-specific retry queues and DLQs, persistent event publisher.
- `consumers/worker.py`: shared manual-ack consumer implementation for Notifier and Timetable.
- `requirements.txt`: RabbitMQ client dependency.
- `data/` and runtime SQLite/JSON files are generated locally and ignored by Git.

## 1. Start RabbitMQ

From the repository root:

```powershell
docker compose -f lab6-assignment/docker-compose.yml up -d
```

## 2. Install dependencies

```powershell
python -m pip install -r requirements.txt
python -m pip install -r lab6-assignment/requirements.txt
```

## 3. Connect the Lab 5 scheduler to the event publisher

In `lab5-assignment/exam_scheduler.py`, add this import:

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab6-assignment"))
from event_bus import publish_exam_scheduled
```

Then, inside `create_exam`, immediately after `result = _schedule_exam(exam)` and before saving the idempotency reply, add:

```python
try:
    message_id = publish_exam_scheduled(result)
    log.info("exam.scheduled published", extra={"fields": {
        "exam_id": result["exam_id"], "message_id": message_id
    }})
except Exception as exc:
    # The booking remains successful if RabbitMQ is unavailable.
    log.error("event publish failed; booking retained", extra={"fields": {
        "exam_id": result["exam_id"], "reason": str(exc)
    }})
```

This preserves the Lab 5 booking response even when the broker is down. For production-grade atomicity, replace this best-effort publish with a transactional outbox in the scheduler's database.

## 4. Start consumers (three terminals)

Run from repository root:

```powershell
$env:PYTHONPATH = (Resolve-Path .\lab6-assignment).Path
$env:WORKER_ID="notifier-1"
python .\lab6-assignment\consumers\worker.py notifier
```

```powershell
$env:PYTHONPATH = (Resolve-Path .\lab6-assignment).Path
$env:WORKER_ID="notifier-2"
python .\lab6-assignment\consumers\worker.py notifier
```

```powershell
$env:PYTHONPATH = (Resolve-Path .\lab6-assignment).Path
python .\lab6-assignment\consumers\worker.py timetable
```

Both Notifier instances compete on the same durable queue, so RabbitMQ distributes messages between them.

To inject approximately 30% Notifier processing failures, set this in both Notifier terminals before starting them:

```powershell
$env:NOTIFIER_FAIL_RATE="0.30"
```

The retry queues apply exponential delays of two seconds and then four seconds before returning a message to its original worker queue. Retry metadata is carried in message headers. After three failed processing attempts, the event is routed to that worker's DLQ. Malformed messages go directly to the DLQ.

## 5. Run the Lab 5 scheduler and client

Start the Lab 5 Room Booking Service and Exam Scheduler exactly as described in `lab5-assignment/README.md`. Start the Lab 5 client with its existing environment variables, then schedule the provided 30-exam batch:

```powershell
cd lab5-assignment
python prepare_rooms.py
python exams.py schedule-batch exams.csv
```

Use a fresh Lab 5 service process for a clean run. Do not run the single-exam example first because it uses one of the same exam IDs.

## 6. Evidence and experiment record

Run at least 30 exams. During the run, stop one Notifier process with Ctrl+C and leave the other running. Record actual console output and inspect the generated `timetable.json` and `worker_state.sqlite3`.

Fill in the table with observed results only:

| Measurement | Actual result |
|---|---:|
| Exams submitted | [fill after run] |
| Notifier worker 1 processed | [fill after run] |
| Notifier worker 2 processed | [fill after run] |
| Notifier retries | [fill after run] |
| Notifier DLQ messages | [fill after run] |
| Timetable entries | [fill after run] |
| Duplicate timetable message IDs | [must be 0; verify] |

To count the outbox records and processed IDs, open Python from the repository root:

```powershell
python -c "import sqlite3; c=sqlite3.connect('lab6-assignment/worker_state.sqlite3'); print('outbox by notifier:',c.execute('select worker_id,count(*) from outbox group by worker_id').fetchall()); print('processed:',c.execute('select worker,count(*) from processed group by worker').fetchall())"
```

Check timetable entry counts:

```powershell
python -c "import json; d=json.load(open('lab6-assignment/timetable.json',encoding='utf-8')); x=[e for day in d.values() for e in day]; ids=[e['message_id'] for e in x]; print('entries:',len(x),'unique IDs:',len(set(ids)))"
```

Do not commit generated `.log`, `.sqlite3`, or runtime JSON files. Include real retry/DLQ console excerpts in your submitted report after the experiment.

## Reliability notes

- Publisher uses persistent messages and publisher confirms.
- Consumers use manual ACK and acknowledge only after the effect or durable retry/DLQ publication succeeds.
- Each worker has its own retry route and DLQ.
- `message_id` deduplication prevents repeated effects. Notifier outbox insertion and deduplication share one SQLite transaction; Timetable writes via atomic file replacement and checks message IDs before appending.
- This is a teaching prototype. The best-effort publisher can lose an event if RabbitMQ fails after the booking succeeds; a transactional outbox is the production solution.
