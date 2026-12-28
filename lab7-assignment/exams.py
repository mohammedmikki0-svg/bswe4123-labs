"""Small command-line client for the university Exam Scheduler (Lab Assignment 5).

Examples:
  python exams.py rooms
  python exams.py schedule EXAM-0101 BSWE1001 2027-02-01 8 10 25
  python exams.py show EXAM-0101
  python exams.py schedule-batch exams.csv
  python exams.py schedule-batch exams.csv --stop-after 15
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone

import httpx

ROOMS_URL = os.getenv("EXAMS_ROOM_URL", "http://127.0.0.1:8001").rstrip("/")
SCHEDULER_URL = os.getenv("EXAMS_SCHEDULER_URL", "http://127.0.0.1:8002").rstrip("/")
TIMEOUT = float(os.getenv("EXAMS_TIMEOUT", "2"))
RETRIES = int(os.getenv("EXAMS_RETRIES", "3"))   # Maximum total attempts
BACKOFF = float(os.getenv("EXAMS_BACKOFF", "0.5"))
LOG_FILE = os.getenv("EXAMS_LOG_FILE", "client.log")
if TIMEOUT <= 0 or RETRIES < 1 or BACKOFF < 0:
    raise ValueError("EXAMS_TIMEOUT > 0, EXAMS_RETRIES >= 1 and EXAMS_BACKOFF >= 0 required")


def log(level: str, message: str, rid: str, **fields):
    item = {
        "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "level": level, "service": "client", "request_id": rid,
        "message": message, **fields,
    }
    with open(LOG_FILE, "a", encoding="utf-8") as fp:
        fp.write(json.dumps(item, ensure_ascii=False) + "\n")


def call(method: str, url: str, body: dict | None = None, key: str | None = None):
    """Retry a POST only when it has an idempotency key.

    Same correlation id/key on all attempts. None means *no reply* and the
    outcome is unknown. A received 4xx is definitive; a final received 5xx
    is reported as such, not incorrectly called a lost response.
    """
    rid = uuid.uuid4().hex[:12]
    safe = method in ("GET", "PUT", "DELETE") or (method == "POST" and bool(key))
    max_attempts = RETRIES if safe else 1
    headers = {"X-Request-ID": rid}
    if key:
        headers["Idempotency-Key"] = key
    path = "/" + url.split("/", 3)[-1]
    started = time.perf_counter()
    with httpx.Client() as client:
        for attempt in range(1, max_attempts + 1):
            reply = None
            try:
                reply = client.request(method, url, json=body, headers=headers, timeout=TIMEOUT)
                if reply.status_code < 500:
                    duration = round((time.perf_counter() - started) * 1000, 1)
                    replayed = reply.headers.get("Idempotent-Replayed", "").lower() == "true"
                    log("INFO", "request", rid, method=method, path=path,
                        status=reply.status_code, attempts=attempt, replayed=replayed,
                        duration_ms=duration)
                    return reply, rid
                reason = f"HTTP {reply.status_code}"
            except httpx.TimeoutException:
                reason = "timeout"
            except httpx.RequestError:
                reason = "connection error"
            log("WARNING", "attempt failed", rid, method=method, path=path,
                attempt=attempt, reason=reason)
            if attempt < max_attempts:
                time.sleep(BACKOFF * 2 ** (attempt - 1))
            else:
                duration = round((time.perf_counter() - started) * 1000, 1)
                if reply is None:
                    log("ERROR", "unknown outcome", rid, method=method, path=path,
                        attempts=attempt, duration_ms=duration)
                else:
                    log("ERROR", "request", rid, method=method, path=path,
                        status=reply.status_code, attempts=attempt, replayed=False,
                        duration_ms=duration)
                return reply, rid
    raise AssertionError("No return")


def show(reply, rid, success_text):
    if reply is None:
        print(f"UNKNOWN (no reply; it may have succeeded). Check with 'show'! [request {rid}]")
        return "unknown"
    replay = reply.headers.get("Idempotent-Replayed", "").lower() == "true"
    if 200 <= reply.status_code < 300:
        tag = "REPLAYED" if replay else "NEW"
        print(f"{tag} {reply.status_code}: {success_text} [request {rid}]")
        return "replayed" if replay else "new"
    try:
        data = reply.json()
    except ValueError:
        data = {}
    error = data.get("error", {})
    print(f"REJECTED {reply.status_code}: {error.get('message', reply.text[:100])} [request {rid}]")
    for part in error.get("details", []):
        print(f"   {part.get('field', '?')}: {part.get('problem', '?')}")
    return "rejected"


def cmd_rooms(args):
    reply, rid = call("GET", ROOMS_URL + "/rooms")
    state = show(reply, rid, "rooms")
    if state == "new":
        for room in sorted(reply.json(), key=lambda r: (r["capacity"], r["id"])):
            print(f"  {room['id']:6} {room['building']:<10} capacity {room['capacity']}")
    return state == "new"


def exam_body(args):
    return {"id": args.id, "course_code": args.course_code,
            "day": args.day, "start_hour": args.start_hour,
            "end_hour": args.end_hour, "students": args.students}


def cmd_schedule(args):
    body = exam_body(args)
    key = None if args.no_key else (args.key or uuid.uuid4().hex)
    reply, rid = call("POST", SCHEDULER_URL + "/exams", body, key)
    text = f"{body['id']} in {reply.json().get('room', {}).get('id', '?')}" if reply is not None and reply.status_code < 300 else body["id"]
    return show(reply, rid, text) in ("new", "replayed")


def cmd_show(args):
    reply, rid = call("GET", SCHEDULER_URL + "/exams/" + args.id)
    state = show(reply, rid, f"booking for {args.id}")
    if state == "new":
        data = reply.json()
        booking = data["booking"]
        room = data["room"]
        print(f"  {room['id']} ({room['building']}, capacity {room['capacity']})")
        print(f"  {booking['course_code']} {booking['day']} {booking['start_hour']}:00-{booking['end_hour']}:00")
    return state == "new"


def batch_key(exam_id: str) -> str:
    """Stable across runs: identical exam id -> identical key."""
    return hashlib.sha256(("exam-scheduler:" + exam_id).encode("utf-8")).hexdigest()[:32]


def cmd_batch(args):
    with open(args.file, encoding="utf-8-sig", newline="") as fp:
        records = list(csv.DictReader(fp))
    expected = {"id", "course_code", "day", "start_hour", "end_hour", "students"}
    if not records or not expected.issubset(records[0]):
        print(f"CSV needs headers: {', '.join(sorted(expected))}")
        return False
    counts = {"new": 0, "replayed": 0, "rejected": 0, "unknown": 0}
    try:
        for index, record in enumerate(records, 1):
            body = {k: record[k].strip() for k in expected}
            for key in ("start_hour", "end_hour", "students"):
                try:
                    body[key] = int(body[key])
                except ValueError:
                    pass  # Let Pydantic return 422 with all validation errors.
            key = batch_key(body["id"])
            reply, rid = call("POST", SCHEDULER_URL + "/exams", body, key)
            print(f"[{index:02d}/{len(records)}] ", end="", flush=True)
            state = show(reply, rid, body["id"])
            counts[state] += 1
            if args.stop_after is not None and index >= args.stop_after:
                raise KeyboardInterrupt()
    except KeyboardInterrupt:
        print(f"INTERRUPTED after {sum(counts.values())} exams (simulated Ctrl+C)")
        print("Partial counts:", counts)
        return False
    print("Batch counts:", counts)
    return counts["unknown"] == 0 and counts["rejected"] == 0


def main():
    parser = argparse.ArgumentParser(description="Exam booking CLI (safe on weak networks)")
    sub = parser.add_subparsers(dest="command", required=True)
    rooms = sub.add_parser("rooms", help="list available rooms")
    rooms.set_defaults(func=cmd_rooms)
    schedule = sub.add_parser("schedule", help="schedule a single exam")
    for name in ("id", "course_code", "day"):
        schedule.add_argument(name)
    for name in ("start_hour", "end_hour", "students"):
        schedule.add_argument(name, type=int)
    schedule.add_argument("--key", help="use an explicit Idempotency-Key")
    schedule.add_argument("--no-key", action="store_true", help="unsafe POST: do not retry")
    schedule.set_defaults(func=cmd_schedule)
    get = sub.add_parser("show", help="show the booking for an exam")
    get.add_argument("id")
    get.set_defaults(func=cmd_show)
    batch = sub.add_parser("schedule-batch", help="schedule CSV of exams safely")
    batch.add_argument("file", help="CSV path")
    batch.add_argument("--stop-after", type=int, default=None,
                       help="demonstrate interruption after N completed rows")
    batch.set_defaults(func=cmd_batch)
    args = parser.parse_args()
    return 0 if args.func(args) else 1


if __name__ == "__main__":
    sys.exit(main())
