# Lesson 06 — Distributed Traces

## 1. Concept

A **distributed trace** is a record of a single request's journey across multiple services or processes. It is composed of **spans** — timed, named units of work. Each span has a trace ID (shared by all spans in the same request) and a span ID (unique to that span). A span can be the child of another span, forming a tree.

**Context propagation** is the act of passing the trace ID and parent span ID from one process to another. Without it, the producer's span and the worker's span would be two unrelated traces.

> **If you know `traceroute`:** A distributed trace is `traceroute` for application code.
> - `traceroute` sends probes with TTL=1, 2, 3 … and records each hop's latency, building a path from source to destination.
> - A distributed trace records every service a request passes through — `producer.publish` → queue → `worker.process` — building the same kind of path.
> - Each hop = a **span**. The sequence of hops = the **trace**. The ICMP echo sequence number that ties a probe to its reply = the **trace ID**.
>
> The flame graph Datadog renders is the application equivalent of a `traceroute` table: each row is a hop, the width is time spent there, and nesting shows which call spawned which.

## 2. Why it matters here

Logs tell you a job took 480 ms. Metrics tell you p95 is elevated. A trace shows you exactly *where* those 480 ms were spent — was it queue wait time, or slow processing? A single trace for one job spans from `producer.publish` to `worker.process`, making the end-to-end latency breakdown visible at the individual-job level.

## 3. What we build

| File | What changes |
|---|---|
| `src/telemetry.py` | `_NullTracer`, `_DatadogTracer`, `_NullSpan`; `tracer.start()`, `tracer.inject()`, `tracer.extract()` |
| `src/jobs.py` | `_dd_trace_id` and `_dd_parent_id` fields already added in lesson 02 |
| `src/producer.py` | `tracer.start("producer.publish")` → `tracer.inject(span, carrier)` → job carries `_dd_trace_id` |
| `src/worker.py` | Builds carrier from job fields → `tracer.start("worker.process", carrier=carrier)` |

## 4. Implementation notes

### Why HTTPPropagator in a message queue?

`HTTPPropagator` is not specific to HTTP. It is just a convention for encoding a 64-bit trace ID and a 64-bit span ID into a string dict:
```
x-datadog-trace-id:   "12345678901234567"
x-datadog-parent-id:  "98765432109876543"
x-datadog-sampling-priority: "1"
```
We embed these dict values as fields in the Redis Stream message. The worker reads them and calls `HTTPPropagator.extract()` to reconstruct the `Context` object before starting its span.

> **Network analogy — MPLS label stacking:** Context propagation works like MPLS labels. When a packet enters an MPLS network, the ingress router pushes a label (the trace ID) onto the packet. Each subsequent router reads the label, pushes its own (a child span ID), and forwards the packet with both labels still attached. The labels travel *inside the packet header*, not in a side channel — just as our trace IDs travel inside the Redis Stream message fields, not in a separate tracking table. `HTTPPropagator.inject()` = label push; `HTTPPropagator.extract()` = label pop and read.

### Two alternatives we rejected

**Option A — Generate a UUID trace ID in the job and use it manually.**
Works for correlation in logs (search by trace_id), but Datadog APM would not connect the producer and worker spans into one trace — it only does that via its own context format.

**Option B — Use OpenTelemetry's W3C `traceparent` header.**
Correct and vendor-neutral, but requires the `opentelemetry-sdk` package and configuration of OTLP exporters. Too much setup for this learning project; the ddtrace approach is two lines.

### The null tracer

`USE_DATADOG=false` uses `_NullTracer`, which returns a `_NullSpan` with no-op methods. This means you can call `span.set_tag(...)` without an `if` guard everywhere. When you switch to `USE_DATADOG=true`, the same code sends real spans with no changes.

> **OS analogy:** This is like a no-op firewall rule — `ACCEPT` with no logging and no counters. The packet still travels through the rule chain; nothing breaks; nothing is recorded. Switching to `USE_DATADOG=true` is like enabling the `LOG` target on that rule: same path, now with output.

### Why `tracer.start()` is a context manager

Starting a span without finishing it leaks memory in ddtrace. Using `with tracer.start(...) as span:` guarantees the span is finished even if the body raises. We catch exceptions, mark the span as errored, and re-raise.

## 5. Check it

### Without agent (trace IDs are "none" in logs)

```bash
cd worker-observability/
python -m src.producer 2>&1 | grep trace_id | head -3
```

Expected:
```
"trace_id": "none"
```

The null tracer does not inject anything, so `carrier.get("x-datadog-trace-id", "none")` returns `"none"`.

### With agent (real trace IDs)

```bash
source .env
make up-dd
USE_DATADOG=true python -m src.producer &
USE_DATADOG=true python -m src.worker
```

Log lines now show:
```json
{"event": "job_published", "trace_id": "7563792145213952065", ...}
```

Open Datadog → APM → Traces. Filter by `service:worker-obs`. You should see flame graphs with two spans: `producer.publish` and `worker.process` as its child.

### Actual output (without agent)

```
$ python3 -c "
from src import telemetry
log, metrics, tracer = telemetry.init()
with tracer.start('test.span') as span:
    span.set_tag('test', 'value')
    log.info('span_active', extra={'trace_id': getattr(span, 'trace_id', 'none')})
"
```

Output:
```json
{"event": "span_active", "trace_id": "0", ...}
```

The null span has `trace_id = "0"`. The log line is valid and consistent.

## 6. Common mistakes

**"The producer and worker spans appear as two separate traces in Datadog."**
The carrier was not embedded in the job, or the worker built the carrier from the wrong field names. Check that `_dd_trace_id` / `_dd_parent_id` appear in the stream entry (`XRANGE jobs - + COUNT 1`), and that the worker maps them to `x-datadog-trace-id` / `x-datadog-parent-id` before calling `HTTPPropagator.extract()`.

**"`tracer.start()` raises `TypeError: start_span() got an unexpected keyword argument 'activate'`"**
The ddtrace API changed between major versions. With ddtrace 4.x, `start_span(name, child_of=ctx, activate=True)` is correct. Check your installed version: `python -c "import ddtrace; print(ddtrace.__version__)"`.

**"I see `NoneType has no attribute 'context'` in `tracer.inject(span, carrier)`."**
This happens if `tracer.start()` is used outside a `with` block so `span` is `None`. Always use the context manager form.

## 7. Say it out loud

Trace context propagation embeds two numbers — a trace ID and a parent span ID — into every message that crosses a process boundary; the receiving process reconstructs them and starts a child span, which stitches the flame graph together. The null tracer is not a stub to remove later; it is the design that lets the same application code run with or without a Datadog account.

---

[← Lesson 05: Metrics](05-metrics.md) · [→ Lesson 07: Monitors and Dashboard](07-monitors-and-dashboard.md)
