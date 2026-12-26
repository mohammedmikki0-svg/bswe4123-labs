"""RabbitMQ topology and persistent event publishing for Lab 6."""
import json
import os
import uuid
from datetime import datetime, timezone

import pika

AMQP_URL = os.getenv("AMQP_URL", "amqp://guest:guest@localhost:5672/%2F")
EVENT_EXCHANGE = "exams.events"
RETRY_EXCHANGE = "exams.retry"
DLX_EXCHANGE = "exams.dlx"
WORKERS = ("notifier", "timetable")


def connection():
    params = pika.URLParameters(AMQP_URL)
    params.heartbeat = 30
    params.blocked_connection_timeout = 10
    return pika.BlockingConnection(params)


def declare_topology(ch):
    ch.exchange_declare(EVENT_EXCHANGE, exchange_type="topic", durable=True)
    ch.exchange_declare(RETRY_EXCHANGE, exchange_type="direct", durable=True)
    ch.exchange_declare(DLX_EXCHANGE, exchange_type="direct", durable=True)
    for worker in WORKERS:
        main_q = f"exams.{worker}"
        dlq = f"exams.{worker}.dlq"
        ch.queue_declare(main_q, durable=True)
        ch.queue_bind(main_q, EVENT_EXCHANGE, routing_key="exam.scheduled")
        # Exponential retry delays: 2 seconds, then 4 seconds.
        for attempt, delay_ms in ((1, 2000), (2, 4000)):
            retry_q = f"exams.{worker}.retry.{attempt}"
            ch.queue_declare(
                retry_q, durable=True,
                arguments={
                    "x-message-ttl": delay_ms,
                    "x-dead-letter-exchange": RETRY_EXCHANGE,
                    "x-dead-letter-routing-key": f"{worker}.main",
                },
            )
            ch.queue_bind(retry_q, RETRY_EXCHANGE, routing_key=f"{worker}.retry.{attempt}")
        ch.queue_bind(main_q, RETRY_EXCHANGE, routing_key=f"{worker}.main")
        ch.queue_declare(dlq, durable=True)
        ch.queue_bind(dlq, DLX_EXCHANGE, routing_key=worker)


def publish_exam_scheduled(exam: dict) -> str:
    """Publish only after Lab 5 booking succeeds. Caller handles broker failures."""
    event = {
        "event_type": "exam.scheduled",
        "message_id": str(uuid.uuid4()),
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "data": {
            "exam_id": exam["exam_id"],
            "course_code": exam["course_code"],
            "day": exam["day"],
            "start_hour": exam["start_hour"],
            "end_hour": exam["end_hour"],
            "students": exam["students"],
            "room": exam["room"],
            "booking_id": exam["booking_id"],
        },
    }
    body = json.dumps(event, separators=(",", ":"), ensure_ascii=False).encode()
    conn = connection()
    try:
        ch = conn.channel()
        declare_topology(ch)
        ch.confirm_delivery()
        ch.basic_publish(
            exchange=EVENT_EXCHANGE,
            routing_key="exam.scheduled",
            body=body,
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=event["message_id"],
                timestamp=int(datetime.now(timezone.utc).timestamp()),
            ),
            mandatory=True,
        )
    finally:
        conn.close()
    return event["message_id"]
