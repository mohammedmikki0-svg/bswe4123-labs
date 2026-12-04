"""Analyze JSON logs without uploading the log files to GitHub.

Usage: python analyze_logs.py room.log scheduler.log [--id lab4-batch-0003]
"""

from collections import Counter, defaultdict
import json
import sys


def percentile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    pos = (len(ordered)-1)*q
    low = int(pos)
    high = min(low+1, len(ordered)-1)
    return round(ordered[low] + (ordered[high]-ordered[low])*(pos-low), 1)


def main():
    args = sys.argv[1:]
    rid = args[args.index("--id") + 1] if "--id" in args else None
    if "--id" in args:
        args = args[:args.index("--id")]
    if not args:
        raise SystemExit("Usage: python analyze_logs.py room.log scheduler.log [--id REQUEST_ID]")
    rows = []
    for path in args:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    rows.sort(key=lambda x: x.get("time", ""))
    if rid:
        for row in rows:
            if row.get("request_id") == rid:
                print(json.dumps(row, ensure_ascii=False))
        return
    requests = [r for r in rows if r.get("service") == "scheduler" and r.get("message") == "request"
                and r.get("method") == "POST" and r.get("path") == "/exams"
                and r.get("request_id", "").startswith("lab4-batch-")]
    retried = {r["request_id"] for r in rows if r.get("service") == "scheduler" and r.get("message") == "retry"}
    successes = [r for r in requests if r.get("status") == 201]
    durations = [r["duration_ms"] for r in requests]
    print("POST /exams requests:", len(requests))
    print("Status counts:", dict(sorted(Counter(r["status"] for r in requests).items())))
    print("Succeeded after at least one retry:", sum(r["request_id"] in retried for r in successes))
    print("p50 (ms):", percentile(durations,.5))
    print("p95 (ms):", percentile(durations,.95))
    trail = next((r["request_id"] for r in successes if r["request_id"] in retried), None)
    if trail:
        print("Example request for full trace:", trail)
        print("Run with --id", trail)


if __name__ == "__main__":
    main()
