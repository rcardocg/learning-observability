"""
producer.py — entry point.

Publishes one synthetic job every 200 ms to the Redis Stream "jobs".
Run with:  python -m src.producer
Stop with: Ctrl-C

Environment:
  USE_DATADOG=false (default) → metrics logged as JSON, no-op tracer
  USE_DATADOG=true            → metrics sent to DogStatsD, spans to APM
"""
import signal
import time

from src import telemetry
from src.queue import get_client, wait_for_redis, stream_lag, publish
from src.jobs import Job

PUBLISH_INTERVAL_S: float = 0.2   # 200 ms → ~5 jobs/second

log, metrics, tracer = telemetry.init()


def main() -> None:
    r = get_client()
    wait_for_redis(r)
    log.info("producer_started", extra={"interval_ms": int(PUBLISH_INTERVAL_S * 1000)})

    running = True

    def _shutdown(sig, frame):
        nonlocal running
        log.info("producer_stopping")
        running = False

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    while running:
        job = Job.new()
        carrier: dict = {}

        # Start a trace span. For the null tracer this is a no-op.
        # For the Datadog tracer this creates a root span and fills carrier
        # with the trace context headers so the worker can continue the trace.
        with tracer.start("producer.publish", carrier=None) as span:
            tracer.inject(span, carrier)
            job._dd_trace_id = carrier.get("x-datadog-trace-id", "")
            job._dd_parent_id = carrier.get("x-datadog-parent-id", "")
            msg_id = publish(r, job.to_stream())

        metrics.count("jobs.published", tags=[f"job_type:{job.job_type}"])
        metrics.gauge("queue.lag", stream_lag(r), tags=["queue:jobs"])

        log.info(
            "job_published",
            extra={
                "job_id": job.job_id,
                "job_type": job.job_type,
                "msg_id": msg_id,
                "trace_id": carrier.get("x-datadog-trace-id", "none"),
            },
        )

        time.sleep(PUBLISH_INTERVAL_S)


if __name__ == "__main__":
    main()
