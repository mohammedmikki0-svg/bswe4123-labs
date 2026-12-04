"""Send at least 50 different exam requests and print status counts and timings.

Example: python load_test.py 50
Run against the two live services; see README for setup.
"""

import collections
import json
import os
import statistics
import sys
import time
from datetime import date, timedelta

import httpx

ROOMS_URL = os.getenv("ROOM_SERVICE_URL", "http://127.0.0.1:8001")
EXAMS_URL = os.getenv("EXAM_SCHEDULER_URL", "http://127.0.0.1:8002")
COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 50
if COUNT < 50 or COUNT > 9999:
    raise SystemExit("Please test between 50 and 9999 requests")

ROOMS = [
    {"id": "B101", "building": "B", "capacity": 15},
    {"id": "B205", "building": "B", "capacity": 30},
    {"id": "C301", "building": "C", "capacity": 60},
    {"id": "A401", "building": "A", "capacity": 120},
]


def percentile(values, q):
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    lower = int(pos)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (pos - lower)


def main():
    # Setup is resilient if the room service is already set to 30% failure.
    with httpx.Client(timeout=20.0) as client:
        for room in ROOMS:
            for attempt in range(50):
                try:
                    reply = client.post(f"{ROOMS_URL}/rooms", json=room)
                except httpx.RequestError:
                    continue
                if reply.status_code in (201, 409):
                    break
            else:
                raise RuntimeError(f"Could not create room {room['id']}")

        statuses = collections.Counter()
        durations = []
        rows = []
        for i in range(COUNT):
            # Separate dates prevent accidental conflict; keeps the focus on retries.
            exam = {
                "id": f"EXAM-{i+1:04d}",
                "course_code": f"BSWE{1000+i:04d}",
                "day": (date.today() + timedelta(days=i+1)).isoformat(),
                "start_hour": 9,
                "end_hour": 11,
                "students": [10, 20, 40, 80][i % 4],
            }
            rid = f"lab4-batch-{i+1:04d}"
            start = time.perf_counter()
            try:
                reply = client.post(
                    f"{EXAMS_URL}/exams", json=exam,
                    headers={"X-Request-ID": rid}, timeout=30.0,
                )
                status = reply.status_code
            except httpx.RequestError:
                status = 0
            duration_ms = round((time.perf_counter()-start)*1000, 1)
            statuses[status] += 1
            durations.append(duration_ms)
            rows.append({"request_id": rid, "status": status, "duration_ms": duration_ms})
            print(f"{rid}: {status} {duration_ms:.1f}ms")

    print("Status counts:", dict(sorted(statuses.items())))
    print(f"POST /exams p50={percentile(durations, .5):.1f} ms p95={percentile(durations,.95):.1f} ms")
    print("Run analyze_logs.py to count successes after retries and trace one request.")
    if os.getenv("RESULTS_JSON"):
        with open(os.environ["RESULTS_JSON"], "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2)


if __name__ == "__main__":
    main()
