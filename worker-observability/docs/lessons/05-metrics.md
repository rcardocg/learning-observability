# Lesson 05 — Metrics

## 1. Concept

A **metric** is a numeric measurement with a name, a value, a timestamp, and a set of tags. Unlike logs (one line per event), metrics are **aggregated**: a monitoring backend receives millions of data points and stores summaries like "the 95th-percentile processing time over the last 5 minutes."

Three metric types used here:
- **Count** (`jobs.published`, `jobs.processed`, `jobs.failed`, `jobs.dead_lettered`): how many times something happened.
- **Gauge** (`queue.lag`, `queue.pending`, `dlq.depth`): what the current value is; the last value wins.
- **Distribution** (`jobs.duration_ms`, `jobs.e2e_latency_ms`): a full histogram of values; allows p50/p95/p99 queries.

> **If you know Linux `/proc`:** Every metric type maps directly to something the kernel already exposes:
> - **Count** → `cat /proc/net/dev` RX/TX packet counters: monotonically increasing integers the OS increments on each event. You compute the rate by diffing two readings.
> - **Gauge** → `cat /proc/meminfo` `MemAvailable`: the current value at the moment you read it; the previous reading is gone.
> - **Distribution** → `ss -i` RTT variance or `tc -s qdisc` histogram: a spread of values where you need a percentile query to understand the range.
>
> The difference is that `/proc` is per-host and ephemeral. This project sends the same numbers to a time-series database so you can query across hosts and over time.

## 2. Why it matters here

Logs tell you *what* happened to a specific job. Metrics tell you *how the system is behaving in aggregate*. "Job `a3f9` took 51 ms" is a log. "P95 processing time rose from 55 ms to 480 ms over the last 5 minutes" is a metric. Monitors (lesson 07) fire on metrics, not on individual log lines.

## 3. What we build

| File | What changes |
|---|---|
| `src/telemetry.py` | `_ConsoleMetrics`, `_DogStatsDMetrics` classes; `init()` returns them |
| `src/producer.py` | Calls `metrics.count("jobs.published")`, `metrics.gauge("queue.lag")` |
| `src/worker.py` | Calls count/gauge/distribution after each job |

## 4. Implementation notes

### Low-cardinality tags (critical rule)

Tags must be **low-cardinality**: a small, bounded set of values. `job_type` has two values (`stock_entry`, `supply_request`). `status` has three (`success`, `failed`, `dead_lettered`).

**Never tag with job_id, trace_id, or any per-request identifier.** Here is why: Datadog (and every other time-series database) creates one time series per unique tag combination. If you tag with job_id, a system doing 5 jobs/second creates 5 × 86,400 = 432,000 new time series *per day*. At millions of jobs, the backend runs out of memory, queries slow down, and your bill explodes. This is called a **cardinality bomb**.

Rule of thumb: a tag value should appear in a monitoring query as a human-readable label, like `job_type:stock_entry`. If you would not write it in a query, do not tag with it.

> **Network analogy — the SNMP MIB problem:** An SNMP MIB gives every counter a fixed OID — `1.3.6.1.2.1.2.2.1.10.1` for `ifInOctets` on interface index 1. The interface index is part of the OID structure, not a free-form string. If a router has 10,000 interfaces, you still have exactly 10,000 OIDs — bounded. A cardinality bomb is what happens when you use an unbounded string tag instead of a bounded index: one entry per interface versus one entry per packet.

### Why both console and Datadog metrics?

`_DogStatsDMetrics` delegates to `_ConsoleMetrics` before sending to DogStatsD. This means:
1. During development without an agent, you see metrics in the terminal.
2. During development with an agent, you see metrics in both places.
3. If the agent is unreachable, you lose Datadog metrics but keep the terminal output.

### DogStatsD is UDP — why that matters

DogStatsD sends metrics over UDP. UDP is "fire and forget": there is no acknowledgement, no retry, no connection. If the agent is not listening, the packet is dropped silently. This is intentional: a metric counter drop is infinitely preferable to blocking or crashing the application.

> **OS/Network analogy:** SNMP traps and syslog-over-UDP use the same transport for the same reason. A management station that is temporarily down must not cause a router or server to block its critical path. The design principle is: **observability instrumentation must have zero impact on the system it observes.** A dropped metric is a minor data gap; a blocked or crashed application is an outage.

### `distribution` vs `histogram`

The `datadog` package offers both `statsd.histogram()` and `statsd.distribution()`. We use `distribution()`:
- `histogram()` aggregates at the agent level before sending to Datadog. The result is correct within one host but statistically wrong across multiple hosts (you get the average of p95s, not the true global p95).
- `distribution()` sends individual data points (or pre-aggregated sketches) and Datadog computes global percentiles server-side. This is more expensive but statistically correct.

## 5. Check it

### Without agent (default)

```bash
cd worker-observability/
python -m src.producer 2>&1 | grep '"event": "metric"' | head -3 | python3 -m json.tool
```

Expected — metric events appear in the JSON log stream:
```json
{
  "event": "metric",
  "metric_type": "count",
  "metric_name": "jobs.published",
  "metric_value": 1,
  "metric_tags": ["job_type:stock_entry"]
}
```

### Actual output recorded

```
$ python3 -c "
from src import telemetry
log, metrics, _ = telemetry.init()
metrics.count('jobs.published', tags=['job_type:stock_entry'])
metrics.gauge('queue.lag', 3, tags=['queue:jobs'])
metrics.distribution('jobs.duration_ms', 51.2, tags=['job_type:stock_entry'])
" 2>&1 | python3 -m json.tool
```

Output (3 JSON objects):
```
[telemetry_initialized line]
{"event": "metric", "metric_type": "count", "metric_name": "jobs.published", "metric_value": 1, "metric_tags": ["job_type:stock_entry"], ...}
{"event": "metric", "metric_type": "gauge", "metric_name": "queue.lag", "metric_value": 3, "metric_tags": ["queue:jobs"], ...}
{"event": "metric", "metric_type": "distribution", "metric_name": "jobs.duration_ms", "metric_value": 51.2, "metric_tags": ["job_type:stock_entry"], ...}
```

### With agent (optional)

```bash
# Requires DD_API_KEY in .env
source .env
make up-dd
USE_DATADOG=true python -m src.producer &
USE_DATADOG=true python -m src.worker
```

After ~2 minutes, open Datadog → Metrics → Explorer and search for `jobs.published`.

## 6. Common mistakes

**"I tagged with `job_id` and now Datadog is showing millions of time series."**
Delete the custom metrics in Datadog's UI, remove the high-cardinality tag, and redeploy. The lesson is in lesson 05 §4.

**"I see the metric in the logs but not in Datadog."**
Check that `USE_DATADOG=true` is set and the agent is running: `docker compose --profile datadog ps`. Then check the agent's DogStatsD port: `telnet localhost 8125` should connect.

**"My gauge for `queue.lag` shows 0 all the time."**
The producer and worker run at different speeds. If the worker is fast enough, lag stays at 0 — that is healthy. Stop the worker for a few seconds and watch the gauge climb.

## 7. Say it out loud

A metric tag must be low-cardinality because every unique tag combination creates a separate time series in the monitoring database; tagging with a per-request ID creates as many time series as requests and will eventually crash the backend. DogStatsD's UDP transport is intentionally fire-and-forget: a lost metric counter is a minor data gap, while a blocked or crashing application is a service outage.

---

[← Lesson 04: Structured Logs](04-logs.md) · [→ Lesson 06: Distributed Traces](06-traces.md)
