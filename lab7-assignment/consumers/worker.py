"""Shared reliable worker loop. Each worker owns its retry and DLQ queues."""
import json
import os
import random
import socket
import sqlite3
import time
from pathlib import Path

import pika

from event_bus import AMQP_URL, declare_topology, connection, RETRY_EXCHANGE, DLX_EXCHANGE

# Lab 7: all consumer files live in one directory (a shared volume in Compose).
ROOT = Path(os.getenv("DATA_DIR", str(Path(__file__).resolve().parents[1])))
DB_PATH = ROOT / "worker_state.sqlite3"
MAX_RETRIES = 3


def init_db():
    with sqlite3.connect(DB_PATH, timeout=30) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS processed (
            worker TEXT NOT NULL, message_id TEXT NOT NULL,
            PRIMARY KEY(worker, message_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT UNIQUE, worker_id TEXT,
            recipient TEXT, subject TEXT, body TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS retries (
            id INTEGER PRIMARY KEY AUTOINCREMENT, worker_id TEXT, message_id TEXT,
            attempt INTEGER, reason TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")


def already_processed(worker, message_id):
    with sqlite3.connect(DB_PATH) as db:
        return db.execute("SELECT 1 FROM processed WHERE worker=? AND message_id=?",
                          (worker, message_id)).fetchone() is not None


def mark_processed(worker, message_id):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT OR IGNORE INTO processed(worker,message_id) VALUES(?,?)",
                   (worker, message_id))


def notifier_effect(event, worker_id):
    """Write one JSONL outbox line, protected by SQLite's write lock and unique ID."""
    data = event["data"]
    outbox_path = ROOT / "outbox.jsonl"
    line = json.dumps({
        "message_id": event["message_id"],
        "worker_id": worker_id,
        "recipient": "students-of-course",
        "subject": f"Exam scheduled: {data['exam_id']}",
        "body": (f"{data['course_code']} on {data['day']} at "
                 f"{data['start_hour']}:00 in room {data['room']['id']}"),
    }, ensure_ascii=False)
    with sqlite3.connect(DB_PATH, timeout=30) as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT 1 FROM outbox WHERE message_id=?",
                              (event["message_id"],)).fetchone()
        if existing:
            return
        already_written = False
        if outbox_path.exists():
            with outbox_path.open("r", encoding="utf-8") as fp:
                already_written = any(
                    json.loads(row).get("message_id") == event["message_id"]
                    for row in fp if row.strip()
                )
        if not already_written:
            with outbox_path.open("a", encoding="utf-8") as fp:
                fp.write(line + "\n")
                fp.flush()
                os.fsync(fp.fileno())
        db.execute("INSERT INTO outbox(message_id,worker_id,recipient,subject,body) VALUES(?,?,?,?,?)",
                   (event["message_id"], worker_id, "students-of-course",
                    f"Exam scheduled: {data['exam_id']}", line))
        db.execute("INSERT OR IGNORE INTO processed(worker,message_id) VALUES(?,?)",
                   ("notifier", event["message_id"]))

def timetable_effect(event, worker_id):
    data = event["data"]
    path = ROOT / "timetable.json"
    import tempfile
    import os
    # Atomic replace prevents partially-written JSON after a crash.
    records = {}
    if path.exists():
        records = json.loads(path.read_text(encoding="utf-8"))
    day_items = records.setdefault(data["day"], [])
    if not any(x["message_id"] == event["message_id"] for x in day_items):
        day_items.append({"message_id": event["message_id"], **data})
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix="timetable-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            json.dump(records, fp, indent=2, ensure_ascii=False)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    mark_processed("timetable", event["message_id"])


def connect_with_backoff(worker_id):
    """Wait for RabbitMQ: 1, 2, 4, 8 ... seconds, at most 30."""
    wait = 1
    while True:
        try:
            return connection()
        except (pika.exceptions.AMQPConnectionError, OSError) as exc:
            print(f"{worker_id}: RabbitMQ not reachable ({type(exc).__name__}); "
                  f"retry in {wait} s", flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 30)


def run(worker):
    init_db()
    worker_id = os.getenv("WORKER_ID") or f"{worker}-{socket.gethostname()}"
    conn = connect_with_backoff(worker_id)
    ch = conn.channel()
    declare_topology(ch)
    ch.confirm_delivery()
    queue = f"exams.{worker}"
    ch.basic_qos(prefetch_count=1)
    print(f"{worker_id} consuming {queue}; Ctrl+C to stop", flush=True)

    def callback(channel, method, properties, body):
        try:
            event = json.loads(body)
            message_id = event.get("message_id")
            data = event.get("data")
            required = {"exam_id", "course_code", "day", "start_hour",
                        "end_hour", "students", "room", "booking_id"}
            if (not isinstance(event, dict)
                    or event.get("event_type") != "exam.scheduled"
                    or not isinstance(message_id, str) or not message_id
                    or not isinstance(data, dict)
                    or not required.issubset(data)
                    or not isinstance(data.get("room"), dict)
                    or not data["room"].get("id")):
                raise ValueError("malformed event")
        except Exception as exc:
            channel.basic_publish(DLX_EXCHANGE, worker, body,
                pika.BasicProperties(delivery_mode=2, content_type="application/json",
                                     headers={"reason": f"malformed: {exc}"}))
            channel.basic_ack(method.delivery_tag)
            return

        if already_processed(worker, message_id):
            channel.basic_ack(method.delivery_tag)
            print(f"{worker_id}: duplicate ignored {message_id}", flush=True)
            return

        try:
            if worker == "notifier":
                # Controlled failure injection for the required 30% experiment.
                if random.random() < float(os.getenv("NOTIFIER_FAIL_RATE", "0")):
                    raise RuntimeError("injected notifier failure")
                notifier_effect(event, worker_id)
            else:
                timetable_effect(event, worker_id)
            channel.basic_ack(method.delivery_tag)
            print(f"{worker_id}: processed {data['exam_id']} {message_id}", flush=True)
        except Exception as exc:
            headers = properties.headers or {}
            attempt = int(headers.get("x-lab-retry", 0)) + 1
            with sqlite3.connect(DB_PATH) as db:
                db.execute("INSERT INTO retries(worker_id,message_id,attempt,reason) VALUES(?,?,?,?)",
                           (worker_id, message_id, attempt, str(exc)))
            if attempt >= MAX_RETRIES:
                channel.basic_publish(DLX_EXCHANGE, worker, body,
                    pika.BasicProperties(delivery_mode=2, content_type="application/json",
                                         headers={"reason": str(exc), "x-lab-retry": attempt}))
                channel.basic_ack(method.delivery_tag)
                print(f"{worker_id}: sent to DLQ {message_id}", flush=True)
            else:
                # Publish to a worker-specific TTL queue, then ACK original only after publish.
                channel.basic_publish(RETRY_EXCHANGE, f"{worker}.retry.{attempt}", body,
                    pika.BasicProperties(delivery_mode=2, content_type="application/json",
                                         headers={"x-lab-retry": attempt, "last-error": str(exc)}))
                channel.basic_ack(method.delivery_tag)
                print(f"{worker_id}: retry {attempt}/{MAX_RETRIES-1} for {message_id}", flush=True)

    ch.basic_consume(queue=queue, on_message_callback=callback, auto_ack=False)
    try:
        ch.start_consuming()
    finally:
        conn.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("worker", choices=("notifier", "timetable"))
    run(parser.parse_args().worker)
