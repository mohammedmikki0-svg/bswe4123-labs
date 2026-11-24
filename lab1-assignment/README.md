# Lab Assignment 1: Is the Service Up, Slow or Down?

## How it works

I used the `service.py` from Lab 1 and kept the `/info` endpoint. I added a `/health` endpoint which returns `status: ok` and `uptime_seconds`. The uptime is counted from when the service starts.

The `monitor.py` file checks ports 8001, 8002, and 8003 every 2 seconds. If a service replies in 500 ms or less, it shows `UP` and the response time. If it replies after 500 ms, it shows `SLOW`. When a check fails, the monitor first shows `SUSPECT`. It shows `DOWN` after 3 failed checks in a row.

## Running the program

From the main `bswe4123-labs` folder, install the packages and then open the assignment folder:

```bash
python -m pip install -r requirements.txt
cd lab1-assignment
```

Open four terminals and make sure each one is in this `lab1-assignment` folder before running the commands below.

Run the services in the first three terminals:

```bash
uvicorn service:app --port 8001
uvicorn service:app --port 8002
uvicorn service:app --port 8003
```

Run the monitor in the fourth terminal:

```bash
python monitor.py
```

To test a stopped service, use `Ctrl+C` in the terminal for port 8003, then start it again. To make port 8002 slow, stop that copy and restart it with a delay of 0.8 seconds. On Windows PowerShell:

```powershell
$env:HEALTH_DELAY = "0.8"
uvicorn service:app --port 8002
```

## Step 3: Output from a one-minute test

This is the output from an actual local test. The response times will be different on another computer.

```text
8001: UP (3.5 ms) | 8002: UP (1.8 ms) | 8003: UP (1.9 ms)
8001: UP (2.1 ms) | 8002: UP (1.2 ms) | 8003: UP (1.4 ms)
8001: UP (1.7 ms) | 8002: UP (1.6 ms) | 8003: UP (1.0 ms)
8001: UP (2.3 ms) | 8002: UP (1.2 ms) | 8003: UP (1.7 ms)
8001: UP (1.5 ms) | 8002: UP (1.0 ms) | 8003: UP (1.1 ms)
8001: UP (1.6 ms) | 8002: UP (1.1 ms) | 8003: UP (1.0 ms)
8001: UP (1.5 ms) | 8002: UP (1.1 ms) | 8003: SUSPECT (1/3 failed)
8001: UP (2.7 ms) | 8002: UP (2.1 ms) | 8003: SUSPECT (2/3 failed)
8001: UP (1.9 ms) | 8002: UP (1.2 ms) | 8003: DOWN (3 failed)
8001: UP (1.9 ms) | 8002: UP (3.0 ms) | 8003: DOWN (4 failed)
8001: UP (1.9 ms) | 8002: UP (1.6 ms) | 8003: DOWN (5 failed)
8001: UP (1.5 ms) | 8002: UP (1.0 ms) | 8003: DOWN (6 failed)
8001: UP (1.7 ms) | 8002: UP (0.9 ms) | 8003: DOWN (7 failed)
8001: UP (1.5 ms) | 8002: UP (1.0 ms) | 8003: DOWN (8 failed)
8001: UP (1.7 ms) | 8002: UP (1.0 ms) | 8003: UP (5.9 ms)
8001: UP (1.4 ms) | 8002: UP (0.9 ms) | 8003: UP (1.0 ms)
8001: UP (1.7 ms) | 8002: UP (1.3 ms) | 8003: UP (1.2 ms)
8001: UP (1.6 ms) | 8002: UP (0.9 ms) | 8003: UP (1.0 ms)
8001: UP (1.5 ms) | 8002: UP (1.0 ms) | 8003: UP (1.0 ms)
8001: UP (2.0 ms) | 8002: SUSPECT (1/3 failed) | 8003: UP (1.1 ms)
8001: UP (1.9 ms) | 8002: SLOW (806.6 ms) | 8003: UP (1.6 ms)
8001: UP (1.4 ms) | 8002: SLOW (801.7 ms) | 8003: UP (1.1 ms)
8001: UP (1.4 ms) | 8002: SLOW (801.5 ms) | 8003: UP (1.1 ms)
8001: UP (1.7 ms) | 8002: SLOW (801.6 ms) | 8003: UP (1.1 ms)
8001: UP (1.5 ms) | 8002: SLOW (801.6 ms) | 8003: UP (1.1 ms)
8001: UP (3.0 ms) | 8002: SLOW (804.3 ms) | 8003: UP (2.3 ms)
8001: UP (1.9 ms) | 8002: SLOW (801.7 ms) | 8003: UP (1.5 ms)
8001: UP (1.4 ms) | 8002: SLOW (801.4 ms) | 8003: UP (1.1 ms)
8001: UP (1.6 ms) | 8002: SLOW (801.4 ms) | 8003: UP (1.2 ms)
8001: UP (2.3 ms) | 8002: SLOW (801.5 ms) | 8003: UP (1.6 ms)
```

### Explanation of the changes

- At the beginning, all three services showed `UP` because they answered quickly.
- Around 12 seconds, service 8003 was stopped during the test. The first two failed checks showed `SUSPECT`, and the third one changed to `DOWN`. It stayed `DOWN` while the service was stopped.
- Around 27 seconds, port 8003 was started again. The next successful check changed its state back to `UP` and cleared the failure count.
- Around 38 seconds, port 8002 was restarted with a 0.8-second delay for `/health`. During the restart, one check showed `SUSPECT`, but the next check was successful and the status became `SLOW` (about 800 ms). It was slow because it took more than 500 ms to answer.

## Step 4: Avoiding a false DOWN result

I chose a timeout of **1.2 seconds** and **3 consecutive failed checks** before showing `DOWN`.

A timeout of 1.2 seconds gives the deliberately slow service (0.8 seconds) enough time to answer. If the timeout was too short, even a slow service could look like it failed. A longer timeout would give slow services more time, but the monitor would also have to wait longer for a service that is not responding.

I used 3 failed checks because one missed response can happen because of a temporary network problem. Waiting for 3 checks reduces false alarms. The disadvantage is that the monitor takes longer to confirm a real failure. Using only 1 check would detect a failure faster, but it could report `DOWN` even for a short problem.
