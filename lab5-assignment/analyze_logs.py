"""Measure p50/p95 for one batch from JSON logs. Logs must stay local (not committed).

Usage:
  python analyze_logs.py client.log scheduler.log room.log
  python analyze_logs.py client.log scheduler.log room.log --id 4d3acb
"""
from collections import defaultdict
import json
import sys


def percentile(values, fraction):
    data = sorted(values)
    if not data:
        return None
    pos = (len(data) - 1) * fraction
    lower = int(pos)
    upper = min(lower + 1, len(data) - 1)
    return round(data[lower] + (data[upper] - data[lower]) * (pos - lower), 1)


def main():
    args = sys.argv[1:]
    requested = None
    if "--id" in args:
        pos = args.index("--id")
        requested = args[pos + 1]
        del args[pos:pos + 2]
    if len(args) != 3:
        raise SystemExit("Usage: python analyze_logs.py client.log scheduler.log room.log [--id REQUEST_ID]")
    rows = []
    for name in args:
        with open(name, encoding="utf-8") as fp:
            for line in fp:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    rows.sort(key=lambda row: row.get("time", ""))
    if requested:
        for row in rows:
            if row.get("request_id") == requested:
                print(json.dumps(row, ensure_ascii=False))
        return
    groups = defaultdict(list)
    for row in rows:
        if row.get("message") != "request":
            continue
        svc, method, path = row.get("service"), row.get("method"), row.get("path", "")
        if method == "POST" and path == "/exams" and svc in ("client", "scheduler"):
            groups[svc].append(row["duration_ms"])
        elif svc == "rooms" and method == "PUT" and path.startswith("/bookings/exam-"):
            groups[svc].append(row["duration_ms"])
    print("Measured response time (ms):")
    for svc, target in (("client", "POST /exams"), ("scheduler", "POST /exams"), ("rooms", "PUT /bookings/{id}")):
        values = groups[svc]
        print(f"{svc:10} {target:25} count={len(values):2} p50={percentile(values, 0.5)} p95={percentile(values, 0.95)}")
    client_requests = [row for row in rows if row.get("service") == "client" and row.get("message") == "request" and row.get("method") == "POST" and row.get("path") == "/exams"]
    print("Client replayed:", sum(row.get("replayed") for row in client_requests))
    print("Client successful:", sum(row.get("status") == 201 for row in client_requests))


if __name__ == "__main__":
    main()
