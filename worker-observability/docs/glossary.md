# Glossary

This glossary is split into two sections:

- **[Core concepts](#core-concepts)** — vendor-neutral ideas that apply to any observable system.
- **[Implementation concepts](#implementation-concepts)** — terms specific to the tools and design decisions in this project.

When a core concept is realised by a specific tool, the implementation section says how.

---

## Core concepts

### Observability

The property of a system that lets you understand its internal state from the data it emits — without modifying or redeploying it. A system is observable when you can ask "why is this slow?" or "which jobs are failing?" and answer the question from the data already flowing out of it. Logs, metrics, and traces are the three signals that together make a system observable.

---

### Structured log

A log line written as a machine-parseable key-value record (usually JSON) rather than free-form text. Each field has a stable name, a type, and a consistent meaning across all lines. A structured log line can be queried, filtered, and aggregated by a log collector; a plain-text log line can only be grepped.

Contrast: `"[INFO] processed job a3f9 in 51ms"` (unstructured) vs `{"event":"job_processed","job_id":"a3f9","duration_ms":51}` (structured).

---

### Metric

A numeric measurement with a name, a value, a timestamp, and a set of tags. Unlike a log (one record per event), metrics are aggregated: a monitoring backend stores summaries like "p95 processing time over the last 5 minutes."

Three types used in this project:

| Type | Meaning | Example |
|---|---|---|
| **Count** | How many times something happened | `jobs.published`, `jobs.failed` |
| **Gauge** | The current value at this instant; previous value is irrelevant | `queue.lag`, `dlq.depth` |
| **Distribution** | A spread of values that supports percentile queries | `jobs.duration_ms`, `jobs.e2e_latency_ms` |

---

### Cardinality (metric tag cardinality)

The number of unique values a metric tag can take. High-cardinality tags (e.g. `job_id`, `trace_id`, `user_id`) create one time series per unique value. Because monitoring backends store one time series per unique tag combination, high cardinality means exponential storage growth, slow queries, and high cost.

**Cardinality bomb:** what happens when a high-cardinality value (like a per-request ID) is used as a metric tag. A system doing 5 jobs/second would create 5 × 86 400 = 432 000 new time series per day.

Rule: a tag should be a human-readable label you would write in a monitoring query, like `job_type:stock_entry`. If you would not write it in a query, do not tag with it.

---

### Distributed trace

A record of a single request's journey across multiple services or processes. It is composed of **spans** (see below). All spans from the same request share one **trace ID**.

Analogy: `traceroute` for application code — each hop is a span, the sequence of hops is the trace.

---

### Span

A timed, named unit of work within a trace. Each span has:
- A **name** (`producer.publish`, `worker.process`)
- A **start time** and **duration**
- A **trace ID** shared with every other span in the same request
- A **span ID** unique to this span
- Optionally a **parent span ID** linking it to the span that created it

---

### Context propagation

The act of passing a trace ID and parent span ID from one process to another across a boundary (a queue message, an HTTP request, a gRPC call). Without it, the producer span and the worker span are two unrelated traces.

The propagated data — trace ID + parent span ID — is called the **trace context** or **carrier**.

---

### Monitor

An automated condition that watches a metric and fires an alert when the condition is true for a defined evaluation window. The evaluation window is a deliberate delay: it separates a momentary spike from a sustained problem worth paging someone for.

A monitor has four parts:
- **Query** — what metric to watch and how to aggregate it
- **Threshold** — the value that triggers the alert
- **Evaluation window** — how long the condition must hold before firing
- **Message** — what to say and who to notify

---

### Dashboard

A collection of charts that gives an operator an at-a-glance view of system health. Monitors fire when something is wrong; dashboards show why.

---

### Dead-letter queue (DLQ)

A separate queue where messages are moved when they have failed processing too many times. A message in the DLQ will not be retried automatically. It represents a permanently unprocessable event that requires human investigation.

The DLQ is a signal, not a solution: its depth gauge should alert at ≥ 1 because any dead-lettered message is a data-loss event.

---

### At-least-once delivery

A delivery guarantee: every message will be processed *at least* once — even if the consumer crashes mid-processing. This requires the queue to hold the message in a pending state until the consumer explicitly acknowledges it. The side effect is that a consumer may process the same message more than once after a crash, so processing must be **idempotent**.

---

### Idempotency

The property of an operation where running it multiple times produces the same visible outcome as running it once. Required under at-least-once delivery.

---

### Queue lag

The number of messages in the queue that have not yet been read by any consumer. Lag grows when the producer publishes faster than the consumer reads. Sustained lag above a threshold indicates the consumer is degraded or stopped.

Distinct from **pending**: lag counts messages not yet read; pending counts messages that have been read but not yet acknowledged.

---

### p95 / percentile

The value below which 95% of measurements fall. p95 processing time of 480 ms means that 95% of jobs complete in under 480 ms, and 5% take longer. The average is pulled down by the fast majority; the p95 captures the slow tail — the jobs that are retrying or waiting in a backed-up queue.

Use p95 (or p99) for latency monitors. Use average only when you care about total throughput, not individual request experience.

---

### Background worker

A process that reads work from a queue, does something with it, and reports the result. It has no HTTP endpoint. The only way to know it is healthy is to watch what it emits — which is exactly why a background worker is the right subject for learning observability.

---

## Implementation concepts

### Redis Stream

The queue backend used in this project. An append-only log where each entry is a dict of string key-value pairs. Producers write with `XADD`; consumers read with `XREAD` or `XREADGROUP`. The stream keeps every entry until explicitly deleted or trimmed — unlike a list, which removes an entry the moment a consumer pops it.

Relevant commands: `XADD`, `XRANGE`, `XLEN`, `XREADGROUP`, `XACK`, `XPENDING`.

---

### Consumer group

A named cursor attached to a Redis Stream. The group's cursor advances only when a consumer calls `XACK`. All consumers in the same group share the stream: each message is delivered to exactly one consumer in the group. This is what enables at-least-once delivery in Redis.

This project uses one group named `workers`.

---

### Pending Entries List (PEL)

A per-consumer record inside a Redis consumer group of "messages you have read but not yet acknowledged." A message enters the PEL when `XREADGROUP` delivers it and leaves the PEL when the consumer calls `XACK`. The PEL is the difference between "the job might have been processed" and "I know it was."

Inspect it with `XPENDING`. The `delivery_count` field in each PEL entry tracks how many times the message has been delivered to any consumer — used as a free retry counter without extra storage.

---

### Two-phase read loop

The read strategy used by the worker:

1. `XREADGROUP 0-0` — re-reads any pending message (read but not acked, left over from a crash)
2. `XREADGROUP >` — reads one new message (blocks up to 1 s if none available)

Phase 1 always runs first. This is what makes the worker recover correctly after a crash: it re-processes whatever was in-flight before consuming anything new.

---

### DogStatsD

The metrics collection agent protocol used by the Datadog Agent. The application sends metrics over **UDP** to a local agent, which batches and forwards them to Datadog's backend. UDP is intentional: it is fire-and-forget. A lost metric is a minor data gap; a blocked or crashing application is an outage.

This project uses the `datadog` Python package's `DogStatsDClient`.

---

### ddtrace

Datadog's Python tracing library. It provides `Tracer.start_span()` and `HTTPPropagator.inject()` / `HTTPPropagator.extract()` for context propagation. Used in `src/telemetry.py` to create spans and stitch them into a trace across the producer and worker processes.

---

### HTTPPropagator (ddtrace)

A ddtrace utility that encodes a trace context (trace ID + parent span ID) into a string dict:
```
x-datadog-trace-id:   "12345678901234567"
x-datadog-parent-id:  "98765432109876543"
```
Despite the name, it is not specific to HTTP. This project embeds these strings as fields in the Redis Stream message so the worker can reconstruct the trace context when it reads the message.

`inject()` = write context into the carrier dict.  
`extract()` = read context from the carrier dict.

---

### Null tracer / null span

`_NullTracer` and `_NullSpan` in `src/telemetry.py` — no-op implementations of the tracer interface used when `USE_DATADOG=false`. They have the same method signatures as the real tracer so calling code requires no `if USE_DATADOG:` guards. Switching to `USE_DATADOG=true` sends real spans with no code changes.

---

### telemetry module (`src/telemetry.py`)

The single module in this project that creates loggers, metrics clients, and tracers. No other module creates these objects. This is a single-responsibility boundary: when something is wrong with logging or metrics, there is one file to look at. It also means changing the log format or switching from Datadog to another backend is a one-file change.

`telemetry.init()` returns a `(log, metrics, tracer)` triple.

---

### Console metrics (`_ConsoleMetrics`)

A metrics implementation that writes metric events as structured log lines instead of sending UDP packets. Used when `USE_DATADOG=false`. `_DogStatsDMetrics` delegates to `_ConsoleMetrics` before sending to DogStatsD, so metrics are always visible in the terminal regardless of whether a Datadog agent is running.

---

### `USE_DATADOG` flag

An environment variable (default: `false`) that switches all three observability signals between their null/console implementations and their Datadog implementations. Setting it to `true` requires a running Datadog Agent (`make up-dd`) and a valid `DD_API_KEY`.

---

### `DD_SERVICE` and `DD_ENV`

Datadog reserved tags that appear in every log line, metric, and trace. Datadog uses them to correlate the three signals: a log line, a metric data point, and a trace span with the same `service` and `env` can be linked in the Datadog UI. This project sets them in `src/telemetry.py` so they are present even when logs are printed to a terminal with no agent running.

---

### `delivery_count` (Redis)

A field Redis maintains per PEL entry, tracking how many times the message has been handed to any consumer via `XREADGROUP`. Used in this project as a retry counter without any application-level write. After `MAX_RETRIES` deliveries the worker dead-letters the job. Because Redis increments this atomically, it cannot be lost to a crash.

---

### `jobs:dlq` stream

The dead-letter stream in this project. It is a separate Redis Stream (not a list) so its entries are inspectable and timestamped. The `dlq.depth` gauge is reported every worker loop iteration, including when it is 0, ensuring the DLQ monitor always has fresh data.

---

[← Back to lessons](lessons/01-what-and-why.md)
