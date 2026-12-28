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

## Measured results (2026-12-28 10:44)

### Step 2 - docker compose ps

```text
NAME                          IMAGE                   COMMAND                  SERVICE     CREATED          STATUS                    PORTS
lab7-assignment-notifier-1    exam-system:lab7        "python consumers/no…"   notifier    19 seconds ago   Up 6 seconds              
lab7-assignment-rabbitmq-1    rabbitmq:3-management   "docker-entrypoint.s…"   rabbitmq    19 seconds ago   Up 18 seconds (healthy)   4369/tcp, 5671-5672/tcp, 15671/tcp, 15691-15692/tcp, 25672/tcp, 0.0.0.0:15672->15672/tcp, [::]:15672->15672/tcp
lab7-assignment-rooms-1       exam-system:lab7        "uvicorn room_servic…"   rooms       19 seconds ago   Up 18 seconds (healthy)   
lab7-assignment-scheduler-1   exam-system:lab7        "uvicorn exam_schedu…"   scheduler   19 seconds ago   Up 6 seconds (healthy)    0.0.0.0:8002->8002/tcp, [::]:8002->8002/tcp
lab7-assignment-timetable-1   exam-system:lab7        "python consumers/ti…"   timetable   19 seconds ago   Up 6 seconds              
```

### Step 1 - image size

```text
WARNING: This output is designed for human readability. For machine-readable output, please use --format.
IMAGE              ID             DISK USAGE   CONTENT SIZE   EXTRA
exam-system:lab7   b4b710edff81        241MB         57.2MB   U    
```

### Step 1 - user inside the container

```text
appuser
```

### Step 1 - rebuild after changing one .py file

```text
#7 CACHED
#8 [timetable 3/7] COPY requirements.txt .
#8 CACHED
#9 [timetable 4/7] RUN pip install --no-cache-dir -r requirements.txt
#9 CACHED
#10 CACHED
#11 [notifier 6/7] COPY *.py exams.csv ./
#12 [timetable 7/7] COPY consumers/*.py consumers/
Rebuild time: 1.4 s
```

### Step 4 - 30 exams

```text
[01/30] NEW 201: EXAM-0101 [request e29d3c04e78b]
[02/30] NEW 201: EXAM-0102 [request ed83c7c76b3f]
[03/30] NEW 201: EXAM-0103 [request dae78c1df2ba]
[04/30] NEW 201: EXAM-0104 [request 6d5de39c1951]
[05/30] NEW 201: EXAM-0105 [request b8f839883f78]
[06/30] NEW 201: EXAM-0106 [request f82395568c4e]
[07/30] NEW 201: EXAM-0107 [request ada85b04ee60]
[08/30] NEW 201: EXAM-0108 [request 4af783d3efe8]
[09/30] NEW 201: EXAM-0109 [request ebac9b17f050]
[10/30] NEW 201: EXAM-0110 [request 2be137fea972]
[11/30] NEW 201: EXAM-0111 [request 213ec004a052]
[12/30] NEW 201: EXAM-0112 [request 5586eaef2468]
[13/30] NEW 201: EXAM-0113 [request 5f1498cd550b]
[14/30] NEW 201: EXAM-0114 [request 4816663ef69e]
[15/30] NEW 201: EXAM-0115 [request 0058b5e2aeb5]
[16/30] NEW 201: EXAM-0116 [request ac600c2245d9]
[17/30] NEW 201: EXAM-0117 [request 936962ce912f]
[18/30] NEW 201: EXAM-0118 [request c9871fdb5658]
[19/30] NEW 201: EXAM-0119 [request 16cd0768ab20]
[20/30] NEW 201: EXAM-0120 [request a039d30c5039]
[21/30] NEW 201: EXAM-0121 [request 3b4645107621]
[22/30] NEW 201: EXAM-0122 [request 19136a85fc82]
[23/30] NEW 201: EXAM-0123 [request a85505f7b0da]
[24/30] NEW 201: EXAM-0124 [request 0b3aa0c39f78]
[25/30] NEW 201: EXAM-0125 [request 4db71d5e7f45]
[26/30] NEW 201: EXAM-0126 [request d23cf0b06aa5]
[27/30] NEW 201: EXAM-0127 [request cf6dc941d122]
[28/30] NEW 201: EXAM-0128 [request 2ccf37bca5cb]
[29/30] NEW 201: EXAM-0129 [request 1f3d923c963b]
[30/30] NEW 201: EXAM-0130 [request 799536a85049]
Batch counts: {'new': 30, 'replayed': 0, 'rejected': 0, 'unknown': 0}
```

### Step 4 - emails per notifier copy

```text
[('notifier-1986dd491b7a', 10, 10), ('notifier-1cbbfa42ec19', 10, 10), ('notifier-a1528f0fd343', 10, 10)]
```

### Step 4 - notifier log lines

```text
notifier-2  | notifier-a1528f0fd343 consuming exams.notifier; Ctrl+C to stop
notifier-2  | notifier-a1528f0fd343: processed EXAM-0102 90099c18-e0e1-4f1f-9b92-c16a5f4436c2
notifier-2  | notifier-a1528f0fd343: processed EXAM-0105 894d05fd-8595-40f6-897c-9557c8f925c7
notifier-2  | notifier-a1528f0fd343: processed EXAM-0108 8faa6846-9130-48d9-83b6-8a53ae725aee
notifier-2  | notifier-a1528f0fd343: processed EXAM-0111 757989d5-62e1-4c7a-9174-bd8a652d429a
notifier-2  | notifier-a1528f0fd343: processed EXAM-0114 9df60ccf-d99d-4ea7-b3e0-39eac46a2a4a
notifier-2  | notifier-a1528f0fd343: processed EXAM-0117 51423917-987b-463f-8838-e80f0cd5525f
notifier-2  | notifier-a1528f0fd343: processed EXAM-0120 eb373761-7cde-4272-a8bf-0f3fc83c80c0
notifier-2  | notifier-a1528f0fd343: processed EXAM-0123 9501dba7-43de-4bab-a7ca-e9302b6891a2
notifier-2  | notifier-a1528f0fd343: processed EXAM-0126 14caa665-45aa-4b28-b475-0eb4149a01da
notifier-2  | notifier-a1528f0fd343: processed EXAM-0129 57372720-4e89-44db-962b-f209d6365ef1
notifier-1  | notifier-1cbbfa42ec19 consuming exams.notifier; Ctrl+C to stop
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0101 9866daae-ebd9-41bf-beef-86722891fa73
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0104 cda0ebbc-a251-40bc-8b7c-778e1f0a146d
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0107 e0b8628a-8d88-41a5-9f81-35169cb8ba6b
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0110 f1492a9b-11fe-455c-bee2-9919d932065f
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0113 46b49a91-8b9c-4266-97d2-3cd0683543b2
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0116 eb68cdb3-2c09-4509-8c61-dfc9158a62e2
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0119 ca1c5e96-dacf-4077-bf02-430f9ef54116
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0122 45d96bbb-dfd6-4d80-9b17-3aa13ba986d2
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0125 157b0f2f-504f-4966-90a2-7ee8dd6ee5da
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0128 3338d888-bc8b-4f3c-b246-0577ec409b00
notifier-3  | notifier-1986dd491b7a consuming exams.notifier; Ctrl+C to stop
notifier-3  | notifier-1986dd491b7a: processed EXAM-0103 9bc8dbb7-4018-442b-95cd-48c6305b57dc
notifier-3  | notifier-1986dd491b7a: processed EXAM-0106 efdac06f-b9fe-4cd6-95e0-aca9902a21f2
notifier-3  | notifier-1986dd491b7a: processed EXAM-0109 86f49d65-698f-43e0-841f-666918449e29
notifier-3  | notifier-1986dd491b7a: processed EXAM-0112 d000b9db-02db-44c8-86c1-3e3275cd6df8
notifier-3  | notifier-1986dd491b7a: processed EXAM-0115 32d2f452-f2fb-4190-ad73-c9f11a8a6b84
notifier-3  | notifier-1986dd491b7a: processed EXAM-0118 942234b5-eaea-4258-aa3a-e91de98e761a
notifier-3  | notifier-1986dd491b7a: processed EXAM-0121 84c0135b-3a31-4456-aca3-bac35a5ebb79
notifier-3  | notifier-1986dd491b7a: processed EXAM-0124 245a6df3-0010-43c7-a47f-cc060ac64b63
notifier-3  | notifier-1986dd491b7a: processed EXAM-0127 0a3b33c0-12b5-4656-8d3e-1ef419896702
notifier-3  | notifier-1986dd491b7a: processed EXAM-0130 1b1abc82-d702-466a-b2e2-3ef9c71f8a4d
```

### Step 3 - ps with rooms stopped

```text
NAME                          IMAGE                   COMMAND                  SERVICE     CREATED              STATUS                        PORTS
lab7-assignment-notifier-1    exam-system:lab7        "python consumers/no…"   notifier    About a minute ago   Up About a minute             
lab7-assignment-notifier-2    exam-system:lab7        "python consumers/no…"   notifier    About a minute ago   Up About a minute             
lab7-assignment-notifier-3    exam-system:lab7        "python consumers/no…"   notifier    About a minute ago   Up About a minute             
lab7-assignment-rabbitmq-1    rabbitmq:3-management   "docker-entrypoint.s…"   rabbitmq    About a minute ago   Up About a minute (healthy)   4369/tcp, 5671-5672/tcp, 15671/tcp, 15691-15692/tcp, 25672/tcp, 0.0.0.0:15672->15672/tcp, [::]:15672->15672/tcp
lab7-assignment-rooms-1       exam-system:lab7        "uvicorn room_servic…"   rooms       About a minute ago   Exited (0) 30 seconds ago     
lab7-assignment-scheduler-1   exam-system:lab7        "uvicorn exam_schedu…"   scheduler   About a minute ago   Up 58 seconds (unhealthy)     0.0.0.0:8002->8002/tcp, [::]:8002->8002/tcp
lab7-assignment-timetable-1   exam-system:lab7        "python consumers/ti…"   timetable   About a minute ago   Up About a minute             
```

### Step 3 - scheduler live and ready

```text
{"status":"ok"} HTTP 200

{"error":{"status":503,"message":"Room Booking Service is not ready","request_id":"e08fbf898347"}} HTTP 503
```

### Step 3 - schedule an exam with rooms stopped

```text
REJECTED 503: Room Booking Service cannot be reached [request c7c704690639]
```

### Step 3 - scheduler log lines

```text
scheduler-1  | {"time": "2026-12-28T10:46:15.971+00:00", "level": "INFO", "service": "scheduler", "request_id": "6011765528b6", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 7.3}
scheduler-1  | {"time": "2026-12-28T10:46:21.253+00:00", "level": "INFO", "service": "scheduler", "request_id": "d0ba7cc5c716", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 8.1}
scheduler-1  | {"time": "2026-12-28T10:46:26.652+00:00", "level": "INFO", "service": "scheduler", "request_id": "6b6e4fcb06f2", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 7.0}
scheduler-1  | {"time": "2026-12-28T10:46:31.949+00:00", "level": "INFO", "service": "scheduler", "request_id": "fbdb6994817a", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 10.4}
scheduler-1  | {"time": "2026-12-28T10:46:37.353+00:00", "level": "INFO", "service": "scheduler", "request_id": "3083b9f65d50", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 6.4}
scheduler-1  | {"time": "2026-12-28T10:46:42.607+00:00", "level": "INFO", "service": "scheduler", "request_id": "0e38a11192ae", "message": "request", "method": "GET", "path": "/health/live", "status": 200, "duration_ms": 2.8}
scheduler-1  | {"time": "2026-12-28T10:46:42.657+00:00", "level": "INFO", "service": "scheduler", "request_id": "e08fbf898347", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 9.5}
scheduler-1  | {"time": "2026-12-28T10:46:43.106+00:00", "level": "INFO", "service": "scheduler", "request_id": "d79e516c7e4e", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 15.1}
scheduler-1  | {"time": "2026-12-28T10:46:43.734+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 2, "reason": "connection error", "backoff_seconds": 0.5}
scheduler-1  | {"time": "2026-12-28T10:46:44.239+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 3, "reason": "connection error", "backoff_seconds": 1.0}
scheduler-1  | {"time": "2026-12-28T10:46:45.246+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 4, "reason": "connection error", "backoff_seconds": 2.0}
scheduler-1  | {"time": "2026-12-28T10:46:47.251+00:00", "level": "ERROR", "service": "scheduler", "request_id": "c7c704690639", "message": "upstream attempts exhausted", "path": "/bookings/exam-EXAM-0901", "attempt": 4, "reason": "connection error", "status": 503}
scheduler-1  | {"time": "2026-12-28T10:46:47.252+00:00", "level": "INFO", "service": "scheduler", "request_id": "c7c704690639", "message": "request", "method": "POST", "path": "/exams", "status": 503, "duration_ms": 3525.9}
scheduler-1  | {"time": "2026-12-28T10:46:47.773+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 2, "reason": "connection error", "backoff_seconds": 0.5}
scheduler-1  | {"time": "2026-12-28T10:46:48.280+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 3, "reason": "connection error", "backoff_seconds": 1.0}
scheduler-1  | {"time": "2026-12-28T10:46:48.475+00:00", "level": "INFO", "service": "scheduler", "request_id": "d9472da50620", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 11.5}
scheduler-1  | {"time": "2026-12-28T10:46:49.287+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 4, "reason": "connection error", "backoff_seconds": 2.0}
scheduler-1  | {"time": "2026-12-28T10:46:51.293+00:00", "level": "ERROR", "service": "scheduler", "request_id": "c7c704690639", "message": "upstream attempts exhausted", "path": "/bookings/exam-EXAM-0901", "attempt": 4, "reason": "connection error", "status": 503}
scheduler-1  | {"time": "2026-12-28T10:46:51.293+00:00", "level": "INFO", "service": "scheduler", "request_id": "c7c704690639", "message": "request", "method": "POST", "path": "/exams", "status": 503, "duration_ms": 3538.8}
scheduler-1  | {"time": "2026-12-28T10:46:52.301+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 2, "reason": "connection error", "backoff_seconds": 0.5}
scheduler-1  | {"time": "2026-12-28T10:46:52.806+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 3, "reason": "connection error", "backoff_seconds": 1.0}
scheduler-1  | {"time": "2026-12-28T10:46:53.772+00:00", "level": "INFO", "service": "scheduler", "request_id": "ab2d5f1f599a", "message": "request", "method": "GET", "path": "/health/ready", "status": 503, "duration_ms": 6.0}
scheduler-1  | {"time": "2026-12-28T10:46:53.810+00:00", "level": "WARNING", "service": "scheduler", "request_id": "c7c704690639", "message": "retry", "path": "/bookings/exam-EXAM-0901", "attempt": 4, "reason": "connection error", "backoff_seconds": 2.0}
scheduler-1  | {"time": "2026-12-28T10:46:55.816+00:00", "level": "ERROR", "service": "scheduler", "request_id": "c7c704690639", "message": "upstream attempts exhausted", "path": "/bookings/exam-EXAM-0901", "attempt": 4, "reason": "connection error", "status": 503}
scheduler-1  | {"time": "2026-12-28T10:46:55.816+00:00", "level": "INFO", "service": "scheduler", "request_id": "c7c704690639", "message": "request", "method": "POST", "path": "/exams", "status": 503, "duration_ms": 3521.2}
```

### Step 3 - ps after rooms started again

```text
NAME                          IMAGE                   COMMAND                  SERVICE     CREATED              STATUS                        PORTS
lab7-assignment-notifier-1    exam-system:lab7        "python consumers/no…"   notifier    About a minute ago   Up About a minute             
lab7-assignment-notifier-2    exam-system:lab7        "python consumers/no…"   notifier    About a minute ago   Up About a minute             
lab7-assignment-notifier-3    exam-system:lab7        "python consumers/no…"   notifier    About a minute ago   Up About a minute             
lab7-assignment-rabbitmq-1    rabbitmq:3-management   "docker-entrypoint.s…"   rabbitmq    2 minutes ago        Up 2 minutes (healthy)        4369/tcp, 5671-5672/tcp, 15671/tcp, 15691-15692/tcp, 25672/tcp, 0.0.0.0:15672->15672/tcp, [::]:15672->15672/tcp
lab7-assignment-rooms-1       exam-system:lab7        "uvicorn room_servic…"   rooms       About a minute ago   Up 30 seconds (healthy)       
lab7-assignment-scheduler-1   exam-system:lab7        "uvicorn exam_schedu…"   scheduler   About a minute ago   Up About a minute (healthy)   0.0.0.0:8002->8002/tcp, [::]:8002->8002/tcp
lab7-assignment-timetable-1   exam-system:lab7        "python consumers/ti…"   timetable   About a minute ago   Up About a minute             
```

### Step 3 - same exam after recovery

```text
NEW 201: EXAM-0901 in B101 [request dcf6de189e79]
```

### Step 3 - an exam booked before the stop

```text
REJECTED 404: Exam booking not found [request 2e599db1e115]
```

### Step 3 - consumer waiting with backoff

```text
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0107 e0b8628a-8d88-41a5-9f81-35169cb8ba6b
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0110 f1492a9b-11fe-455c-bee2-9919d932065f
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0113 46b49a91-8b9c-4266-97d2-3cd0683543b2
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0116 eb68cdb3-2c09-4509-8c61-dfc9158a62e2
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0119 ca1c5e96-dacf-4077-bf02-430f9ef54116
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0122 45d96bbb-dfd6-4d80-9b17-3aa13ba986d2
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0125 157b0f2f-504f-4966-90a2-7ee8dd6ee5da
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0128 3338d888-bc8b-4f3c-b246-0577ec409b00
notifier-1  | notifier-1cbbfa42ec19: processed EXAM-0901 5013dd77-9226-44d8-9c8c-2346eef967da
notifier-1  | notifier-1cbbfa42ec19: RabbitMQ not reachable (gaierror); retry in 1 s
notifier-1  | notifier-1cbbfa42ec19: RabbitMQ not reachable (gaierror); retry in 2 s
notifier-1  | notifier-1cbbfa42ec19: RabbitMQ not reachable (gaierror); retry in 4 s
notifier-1  | notifier-1cbbfa42ec19: RabbitMQ not reachable (gaierror); retry in 8 s
notifier-1  | notifier-1cbbfa42ec19: RabbitMQ not reachable (AMQPConnectionError); retry in 16 s
notifier-1  | notifier-1cbbfa42ec19 consuming exams.notifier; Ctrl+C to stop
```

### Step 4 - three copies of Room Booking

```text
addresses of 'rooms': ['172.18.0.2', '172.18.0.6', '172.18.0.7']

Same room and time, 6 different exams (one copy would accept only 1):
  PUT EXAM-9001: 201
  PUT EXAM-9002: 201
  PUT EXAM-9003: 201
  PUT EXAM-9004: 409
  PUT EXAM-9005: 409
  PUT EXAM-9006: 409

Read the first booking 9 times:
  [404, 404, 200, 404, 200, 404, 404, 200, 200]

Who answers:
  {'status': 'ready', 'container': 'a7516615a7b2', 'bookings': 2}
  {'status': 'ready', 'container': '75aeaea24c2d', 'bookings': 1}
  {'status': 'ready', 'container': '75aeaea24c2d', 'bookings': 1}
  {'status': 'ready', 'container': '2d9a7adca089', 'bookings': 1}
  {'status': 'ready', 'container': '75aeaea24c2d', 'bookings': 1}
  {'status': 'ready', 'container': 'a7516615a7b2', 'bookings': 2}
  {'status': 'ready', 'container': '75aeaea24c2d', 'bookings': 1}
  {'status': 'ready', 'container': '2d9a7adca089', 'bookings': 1}
  {'status': 'ready', 'container': 'a7516615a7b2', 'bookings': 2}
```

These results were produced on a GitHub Actions runner.
