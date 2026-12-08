"""
worker.py — entry point.

Consumes jobs from the Redis Stream "jobs" with consumer group "workers".

Retry policy (at-least-once delivery via the PEL):
  1. On each loop, re-read any pending messages (delivered but not ACKed).
  2. Read one new message (blocks up to 1 s).
  3. Attempt to process the job.
     - Success → XACK (removes from PEL).
     - Failure, delivery_count < MAX_RETRIES → do NOT ack; leave in PEL.
       Redis increments the delivery count automatically on each re-read.
     - Failure, delivery_count >= MAX_RETRIES → dead-letter and XACK.

Run with:  python -m src.worker
Stop with: Ctrl-C

Environment:
  USE_DATADOG=false (default) → metrics logged as JSON, no-op tracer
  USE_DATADOG=true            → metrics sent to DogStatsD, spans to APM
  REDIS_CONSUMER              → unique name for this worker instance (default: worker-1)
"""
import signal
import time

from src import telemetry
from src.queue import (
    get_client, wait_for_redis, ensure_group,
    read_pending, read_new, ack, delivery_count, dead_letter,
    stream_lag, pending_count, dlq_length,
)
from src.jobs import Job, simulate_work
from src.config import MAX_RETRIES, REDIS_CONSUMER

log, metrics, tracer = telemetry.init()


def _process(r, msg_id: str, fields: dict) -> None:
    """
    Process one message and update metrics.

    The delivery_count is maintained by Redis: it increments each time
    XREADGROUP delivers this message to any consumer in the group.
    We use it as the retry counter so we do not need to store it ourselves.
    """
    job = Job.from_stream(fields)
    deliveries = delivery_count(r, msg_id)

    # Build the carrier dict for trace context extraction.
    # If the producer embedded trace context, we continue the trace here.
    carrier = {
        k: v for k, v in fields.items()
        if k.startswith("x-datadog-") or k in ("_dd_trace_id", "_dd_parent_id")
    }
    # Remap the stream field names to the HTTP propagation header names.
    if "_dd_trace_id" in fields:
        carrier["x-datadog-trace-id"] = fields["_dd_trace_id"]
    if "_dd_parent_id" in fields:
        carrier["x-datadog-parent-id"] = fields["_dd_parent_id"]

    if deliveries > MAX_RETRIES:
        # Exhausted all retries → move to dead-letter stream and ACK.
        with tracer.start("worker.dead_letter", carrier=carrier) as span:
            span.set_tag("job.type", job.job_type)
            span.set_tag("job.deliveries", deliveries)
            span.set_error()
            dead_letter(r, msg_id, fields)

        metrics.count("jobs.dead_lettered", tags=[f"job_type:{job.job_type}"])
        metrics.gauge("dlq.depth", dlq_length(r))
        log.info(
            "job_dead_lettered",
            extra={
                "job_id": job.job_id, "job_type": job.job_type,
                "msg_id": msg_id, "deliveries": deliveries,
            },
        )
        return

    t0 = time.monotonic()

    with tracer.start("worker.process", carrier=carrier) as span:
        span.set_tag("job.type", job.job_type)
        span.set_tag("job.delivery_count", deliveries)
        success = simulate_work(job)
        duration_ms = (time.monotonic() - t0) * 1000

        base_tags = [f"job_type:{job.job_type}"]

        if success:
            ack(r, msg_id)
            metrics.count("jobs.processed", tags=base_tags + ["status:success"])
            metrics.distribution("jobs.duration_ms", duration_ms, tags=base_tags)
            metrics.distribution("jobs.e2e_latency_ms", job.e2e_latency_ms(), tags=base_tags)
            log.info(
                "job_processed",
                extra={
                    "job_id": job.job_id, "job_type": job.job_type,
                    "status": "success", "attempt": deliveries,
                    "duration_ms": round(duration_ms, 2),
                    "e2e_latency_ms": round(job.e2e_latency_ms(), 2),
                },
            )
        else:
            # Do NOT ack. The message stays in the PEL.
            # Redis increments delivery_count automatically on the next re-read.
            span.set_error()
            metrics.count("jobs.failed", tags=base_tags + [f"attempt:{deliveries}"])
            log.info(
                "job_failed",
                extra={
                    "job_id": job.job_id, "job_type": job.job_type,
                    "status": "failed", "attempt": deliveries,
                    "will_retry": deliveries < MAX_RETRIES,
                },
            )


def main() -> None:
    r = get_client()
    wait_for_redis(r)
    ensure_group(r)
    log.info("worker_started", extra={"consumer": REDIS_CONSUMER, "max_retries": MAX_RETRIES})

    running = True

    def _shutdown(sig, frame):
        nonlocal running
        log.info("worker_stopping")
        running = False

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    while running:
        # Phase 1: re-process anything this consumer left in the PEL.
        for msg_id, fields in read_pending(r):
            if not running:
                break
            _process(r, msg_id, fields)

        # Phase 2: block up to 1 s for the next new message.
        for msg_id, fields in read_new(r):
            if not running:
                break
            _process(r, msg_id, fields)

        # Report queue health (always — both console and Datadog modes).
        lag = stream_lag(r)
        pend = pending_count(r)
        dlq = dlq_length(r)
        metrics.gauge("queue.lag", lag, tags=["queue:jobs"])
        metrics.gauge("queue.pending", pend, tags=["queue:jobs"])
        metrics.gauge("dlq.depth", dlq)


if __name__ == "__main__":
    main()
