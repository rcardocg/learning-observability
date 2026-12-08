"""
telemetry.py — the ONLY module that configures logging, metrics, and tracing.

Rule: no other src/ file imports logging, datadog, or ddtrace directly.
Everything goes through the three objects returned by init().

Usage (at the top of producer.py and worker.py):

    from src import telemetry
    log, metrics, tracer = telemetry.init()

    log.info("job_published", extra={"job_id": "...", "job_type": "..."})
    metrics.count("jobs.published", tags=["job_type:stock_entry"])
    with tracer.start("producer.publish") as span:
        tracer.inject(span, carrier_dict)

Design: two modes controlled by USE_DATADOG env var.
  USE_DATADOG=false (default):
    - Logs go to stdout as JSON (always).
    - Metrics are also written as JSON log lines (visible without an agent).
    - Traces use a no-op tracer (trace IDs logged but no spans sent).
  USE_DATADOG=true:
    - Logs still go to stdout as JSON.
    - Metrics are sent to DogStatsD AND logged as JSON.
    - Traces are sent to the Datadog APM agent AND trace IDs are logged.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from src.config import DD_AGENT_HOST, DD_DOGSTATSD_PORT, DD_SERVICE, DD_ENV


# ── Structured JSON logging ───────────────────────────────────────────────────

# Standard LogRecord attributes we do NOT want to re-emit as extra fields.
_LOG_RESERVED = frozenset({
    "args", "created", "exc_info", "exc_text", "filename", "funcName",
    "levelname", "levelno", "lineno", "message", "module", "msecs",
    "msg", "name", "pathname", "process", "processName", "relativeCreated",
    "stack_info", "thread", "threadName", "taskName",
})


class _JSONFormatter(logging.Formatter):
    """
    Formats every log record as a single JSON line.

    The standard Python logger writes records as text. We override format()
    so every log call produces a machine-parseable JSON object instead.
    That object is what Datadog's log-collection agent expects.

    The 'event' field comes from the log message (e.g. log.info("job_published")).
    Any keyword passed via log.info("...", extra={...}) is merged in at the
    top level — that's how job_id, job_type, etc. reach the log line.
    """
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            "service": DD_SERVICE,
            "env": DD_ENV,
        }
        # Merge extra fields (from log.info(..., extra={k: v}))
        for k, v in record.__dict__.items():
            if k not in _LOG_RESERVED and not k.startswith("_"):
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def _make_logger(name: str) -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JSONFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return logging.getLogger(name)


# ── Metrics ───────────────────────────────────────────────────────────────────

class _ConsoleMetrics:
    """
    Emit metrics as structured JSON log lines.

    This is the default when USE_DATADOG=false. It means you can see every
    metric in the terminal output without needing a Datadog account.
    Every line is a valid JSON object with metric_type, name, value, and tags.
    """

    def __init__(self, log: logging.Logger) -> None:
        self._log = log

    def _emit(self, kind: str, name: str, value: float, tags: list[str] | None) -> None:
        # Tags must be low-cardinality (job_type, status). Never tag with job_id.
        self._log.info(
            "metric",
            extra={"metric_type": kind, "metric_name": name,
                   "metric_value": value, "metric_tags": tags or []},
        )

    def count(self, name: str, tags: list[str] | None = None) -> None:
        self._emit("count", name, 1, tags)

    def gauge(self, name: str, value: float, tags: list[str] | None = None) -> None:
        self._emit("gauge", name, value, tags)

    def distribution(self, name: str, value: float, tags: list[str] | None = None) -> None:
        self._emit("distribution", name, value, tags)


class _DogStatsDMetrics:
    """
    Send metrics via DogStatsD (UDP to the Datadog Agent) AND log them.

    DogStatsD is a UDP protocol: if the agent is not listening, packets are
    silently dropped. The process never crashes or blocks. This is by design —
    observability should not be on the critical path of the application.

    We always log even when sending to DogStatsD so the terminal shows what is
    happening (useful during development with --profile datadog).
    """

    def __init__(self, log: logging.Logger) -> None:
        from datadog import initialize, statsd as _statsd  # import only when needed
        initialize(statsd_host=DD_AGENT_HOST, statsd_port=DD_DOGSTATSD_PORT)
        self._statsd = _statsd
        self._console = _ConsoleMetrics(log)

    def count(self, name: str, tags: list[str] | None = None) -> None:
        self._console.count(name, tags)
        self._statsd.increment(name, tags=tags)

    def gauge(self, name: str, value: float, tags: list[str] | None = None) -> None:
        self._console.gauge(name, value, tags)
        self._statsd.gauge(name, value, tags=tags)

    def distribution(self, name: str, value: float, tags: list[str] | None = None) -> None:
        self._console.distribution(name, value, tags)
        self._statsd.distribution(name, value, tags=tags)


# ── Traces ───────────────────────────────────────────────────────────────────

class _NullSpan:
    """A span that does nothing — used when tracing is disabled."""
    trace_id: str = "0"

    def set_tag(self, key: str, value: Any) -> None:
        pass

    def set_error(self) -> None:
        pass


class _NullTracer:
    """
    No-op tracer for USE_DATADOG=false.

    We still log the trace_id=0 so the log lines have a consistent shape.
    When a student switches to USE_DATADOG=true they see real IDs in the
    same field without changing anything else.
    """

    @contextmanager
    def start(self, name: str, carrier: dict | None = None) -> Iterator[_NullSpan]:
        yield _NullSpan()

    def inject(self, span: Any, carrier: dict) -> dict:
        """Return carrier unchanged (no context to inject)."""
        return carrier

    def extract(self, carrier: dict) -> None:
        return None


class _DatadogTracer:
    """
    Real distributed tracer backed by ddtrace.

    Trace context is propagated through the job payload using the Datadog
    HTTP propagation format (x-datadog-trace-id / x-datadog-parent-id).
    We embed those header values as fields in the Redis Stream message so
    the worker can reconstruct the trace and create a child span.

    Why HTTP propagation format in a stream?
    The HTTPPropagator is just a dict-based encoding of a 64-bit trace ID
    and a 64-bit span ID. It works for any carrier — HTTP headers, message
    headers, database rows — not just HTTP. We use it here because it is
    stable and well-documented.
    """

    def __init__(self) -> None:
        import ddtrace
        from ddtrace.propagation.http import HTTPPropagator
        self._tracer = ddtrace.tracer
        self._propagator = HTTPPropagator

    @contextmanager
    def start(self, name: str, carrier: dict | None = None) -> Iterator[Any]:
        """
        Start a span. If carrier contains trace context, this span is a child
        of that remote trace. Otherwise it starts a new root trace.
        """
        ctx = self._propagator.extract(carrier) if carrier else None
        span = self._tracer.start_span(name, child_of=ctx, service=DD_SERVICE, activate=True)
        try:
            yield span
        except Exception:
            span.error = 1
            raise
        finally:
            span.finish()

    def inject(self, span: Any, carrier: dict) -> dict:
        """Fill carrier with the current span's trace context."""
        self._propagator.inject(span.context, carrier)
        return carrier

    def extract(self, carrier: dict) -> Any:
        return self._propagator.extract(carrier)


# ── Public factory ─────────────────────────────────────────────────────────────

def init(use_datadog: bool | None = None):
    """
    Initialise and return (logger, metrics, tracer).

    Call this once at the top of each entry-point (producer.py, worker.py).
    The returned objects are process-global singletons; calling init() more
    than once just re-creates them (safe, idempotent).

    Parameters
    ----------
    use_datadog:
        True  → DogStatsD + APM (Datadog Agent must be reachable).
        False → console metrics + no-op tracer.
        None  → read USE_DATADOG env var (default: "false").
    """
    if use_datadog is None:
        use_datadog = os.getenv("USE_DATADOG", "false").lower() == "true"

    log = _make_logger(DD_SERVICE)

    if use_datadog:
        try:
            met: _ConsoleMetrics | _DogStatsDMetrics = _DogStatsDMetrics(log)
        except Exception as exc:
            log.warning("dogstatsd_init_failed", extra={"error": str(exc)})
            met = _ConsoleMetrics(log)
        try:
            trc: _NullTracer | _DatadogTracer = _DatadogTracer()
        except Exception as exc:
            log.warning("ddtrace_init_failed", extra={"error": str(exc)})
            trc = _NullTracer()
    else:
        met = _ConsoleMetrics(log)
        trc = _NullTracer()

    log.info(
        "telemetry_initialized",
        extra={"use_datadog": use_datadog, "dd_agent_host": DD_AGENT_HOST},
    )
    return log, met, trc
