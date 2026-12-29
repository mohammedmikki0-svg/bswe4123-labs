# Lab Assignment 6 — Event-Driven Exam Notifications

**Course:** BSWE 4123 — Distributed Software Systems Lab  
**Student:** Ahmed Hammam Mekki  
**Student ID:** 120230218

## Relationship to Lab 5

This folder extends the existing Lab 5 Exam Scheduler and Room Booking Service. Keep the original `lab5-assignment/` unchanged. The Lab 5 client still schedules exams through `POST /exams`; after the scheduler has successfully booked the room, it publishes an `exam.scheduled` event.

## Files

- `event_bus.py`: durable topic exchange, durable consumer queues, worker-specific retry queues and DLQs, persistent event publisher.
- `consumers/notifier.py` and `consumers/timetable.py`: separate consumer entry points; `worker.py` contains their shared reliable processing loop.
- `requirements.txt`: RabbitMQ client dependency.
- `outbox.jsonl`, `timetable.json`, `worker_state.sqlite3`, and logs are generated locally and ignored by Git.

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

## 3. Start the integrated Lab 6 Exam Scheduler

The file `lab6-assignment/exam_scheduler.py` is based on the existing Lab 5 scheduler and adds event publishing after a successful room booking. The original `lab5-assignment/exam_scheduler.py` is left unchanged.

Start the Room Booking Service from a separate terminal:

```powershell
cd lab5-assignment
$env:ROOM_DELAY="0"
$env:ROOM_FAIL_RATE="0"
python -m uvicorn room_service:app --port 8001 --no-access-log
```

Start the integrated Exam Scheduler from another terminal, from the repository root:

```powershell
cd lab6-assignment
$env:ROOM_SERVICE_URL="http://127.0.0.1:8001"
$env:ROOM_TIMEOUT="1"
$env:ROOM_MAX_RETRIES="3"
python -m uvicorn exam_scheduler:app --port 8002 --no-access-log
```

When `POST /exams` successfully books a room, the scheduler publishes a persistent `exam.scheduled` event with a unique `message_id`. If RabbitMQ is unavailable, the booking still returns successfully and the scheduler logs the publishing failure.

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

Keep the integrated Lab 6 Exam Scheduler running from the previous step. In a third terminal, run the Lab 5 client with its existing environment variables, then schedule the provided 30-exam batch:

```powershell
cd lab5-assignment
python prepare_rooms.py
python exams.py schedule-batch exams.csv
```

Use a fresh Lab 5 service process for a clean run. Do not run the single-exam example first because it uses one of the same exam IDs.

## 6. Evidence and experiment record

Run at least 30 exams. During the run, stop one Notifier process with Ctrl+C and leave the other running. Record actual console output and inspect the generated `outbox.jsonl`, `timetable.json`, and `worker_state.sqlite3`.

Fill in the table with observed results only:

| Measurement | Actual result |
|---|---:|
| Exams submitted | 30 |
| Notifier worker 1 processed | 5 (stopped after exam 15) |
| Notifier worker 2 processed | 23 |
| Notifier retries | 20 |
| Notifier DLQ messages | 2 |
| Timetable entries | 30 |
| Duplicate timetable message IDs | 0 |

To count emails per worker and retries, open Python from the repository root:

```powershell
python -c "import sqlite3; c=sqlite3.connect('lab6-assignment/worker_state.sqlite3'); print('emails by notifier:',c.execute('select worker_id,count(*) from outbox group by worker_id').fetchall()); print('retry attempts:',c.execute('select worker_id,count(*) from retries group by worker_id').fetchall()); print('retry details:',c.execute('select worker_id,message_id,attempt,reason from retries').fetchall()); print('processed:',c.execute('select worker,count(*) from processed group by worker').fetchall())"
```

Check the JSONL outbox and timetable counts:

```powershell
python -c "import json; d=json.load(open('lab6-assignment/timetable.json',encoding='utf-8')); x=[e for day in d.values() for e in day]; ids=[e['message_id'] for e in x]; print('timetable entries:',len(x),'unique IDs:',len(set(ids))); o=[json.loads(line) for line in open('lab6-assignment/outbox.jsonl',encoding='utf-8') if line.strip()]; print('outbox lines:',len(o),'unique IDs:',len({e['message_id'] for e in o}))"
```

Count dead-letter messages with `docker exec lab6-rabbitmq rabbitmqctl list_queues name messages` and read `exams.notifier.dlq` / `exams.timetable.dlq`. Do not commit generated `.log`, `.sqlite3`, `.jsonl`, or runtime JSON files. Include real retry/DLQ console excerpts in your submitted report after the experiment.

## Reliability notes

- Publisher uses persistent messages and publisher confirms.
- Consumers use manual ACK and acknowledge only after the effect or durable retry/DLQ publication succeeds.
- Notifier writes one JSON line per unique event to `outbox.jsonl`; SQLite serializes concurrent notifier writes and keeps an idempotency record.
- Each worker has its own retry route and DLQ.
- `message_id` deduplication prevents repeated effects. Notifier outbox insertion and deduplication share one SQLite transaction; Timetable writes via atomic file replacement and checks message IDs before appending.
- This is a teaching prototype. The best-effort publisher can lose an event if RabbitMQ fails after the booking succeeds; a transactional outbox is the production solution.

## Recorded run (2026-12-29 09:43 UTC)

Run automatically on a GitHub Actions runner, with AI assistance. 30% Notifier failure injection; notifier-1 was stopped during the batch.

`Batch counts: {'new': 30, 'replayed': 0, 'rejected': 0, 'unknown': 0}`

Timetable DLQ messages: 0

```text
notifier-1: retry 1/2 for 373a4f18-c004-4cbf-b44a-e3e9e1b212de
notifier-1: retry 1/2 for 1d462f8e-678a-4c73-ad48-576bb675c0fd
notifier-1: retry 1/2 for 5fbae9eb-eed9-4bae-93e3-e881c839d14b
notifier-2: retry 1/2 for 886132bc-3b8e-4819-ab24-ba97f31c083a
notifier-2: retry 1/2 for d1c48f69-aeb0-45b5-a7a7-bb0c2c0c24cb
notifier-2: retry 1/2 for 393a868e-6222-4c26-bde4-566c0772a3fb
notifier-2: retry 1/2 for 9340d746-89f4-41c2-8ab2-b23572bc2e82
notifier-2: retry 1/2 for bb05c78d-3c01-492a-bdfc-d7079cb50ffb
notifier-2: retry 1/2 for e6da4b52-41a9-42bb-8eb8-9171f4fad38f
notifier-2: retry 1/2 for e49a3f7d-01f9-49a0-ac27-204e57a3055a
notifier-2: retry 1/2 for 368c237e-021b-4554-9d1c-22933c9c5ee8
notifier-2: retry 1/2 for d070620e-0229-4265-899f-3ad66ff655dc
notifier-2: retry 2/2 for 373a4f18-c004-4cbf-b44a-e3e9e1b212de
notifier-2: retry 2/2 for 1d462f8e-678a-4c73-ad48-576bb675c0fd
notifier-2: retry 2/2 for 9340d746-89f4-41c2-8ab2-b23572bc2e82
```
