# Lesson 07 — Monitors and Dashboard

## 1. Concept

A **monitor** is an automated condition that watches a metric and fires an alert when the condition is true for a defined evaluation window. A monitor has:
- A **query** (what metric to watch and how to aggregate it)
- A **threshold** (the value that triggers the alert)
- An **evaluation window** (how long the condition must hold before firing)
- A **message** (what to say and who to notify)

A **dashboard** is a collection of charts that gives a human operator an at-a-glance view of system health. Monitors fire when things are wrong; dashboards show why.

## 2. Why it matters here

Without monitors, the only way to know the DLQ is growing is to look at the terminal. With monitors, Datadog pages you. Without a dashboard, correlating queue depth, latency, and failure rate requires three separate queries. With a dashboard, the correlation is visible in one screen.

## 3. What we build

Three monitors and one dashboard. The Terraform code is in lesson 08. This lesson explains the design choices.

## 4. The three monitors

---

### Monitor 1 — Dead-letter queue non-empty

| Field | Value |
|---|---|
| Query | `avg(last_1m):avg:dlq.depth{*} >= 1` |
| Threshold | critical = 1 |
| Evaluation window | 1 minute |
| Recovers when | `dlq.depth` returns to 0 |

**Why this threshold?**
A dead-lettered job means a business event was permanently discarded after `MAX_RETRIES` attempts. Zero tolerance: the threshold is 1 because even one dead-lettered job requires investigation. The 1-minute window avoids firing on a single metrics flush that briefly shows 0 before the next data point arrives.

**Why not use the `jobs.dead_lettered` count instead of `dlq.depth` gauge?**
A count metric (DogStatsD `increment`) only appears in a data point when an event happens. If no jobs are dead-lettered, there is no data point, and Datadog's `no data` handling can mask the alert. A gauge (`dlq.depth`) is reported every loop iteration — including when it is 0 — so the monitor always has fresh data.

---

### Monitor 2 — Queue lag sustained above threshold

| Field | Value |
|---|---|
| Query | `avg(last_5m):avg:queue.lag{queue:jobs} > 50` |
| Threshold | warning = 25, critical = 50 |
| Evaluation window | 5 minutes |
| Recovers when | `queue.lag` falls below 25 (warning recovery) |

**Why 50 and 5 minutes?**
The producer publishes at 5 jobs/s. The worker processes at ~18 jobs/s (1 job / 55 ms). Under normal operation, lag stays near 0. When the worker stops, lag grows at ~5 jobs/s. It hits 50 after ~10 seconds. The 5-minute window means the monitor does not fire on a momentary hiccup (e.g., a container restart). It fires when the worker has been degraded for more than 5 minutes.

**Why not alert immediately at lag > 0?**
The lag briefly touches 1 during normal operation (the gap between `XADD` and the next `XREADGROUP`). Alerting on lag = 1 would create constant noise.

---

### Monitor 3 — End-to-end latency p95 too high

| Field | Value |
|---|---|
| Query | `avg(last_5m):p95:jobs.e2e_latency_ms{*} > 500` |
| Threshold | warning = 300 ms, critical = 500 ms |
| Evaluation window | 5 minutes |
| Recovers when | p95 falls below 300 ms (warning recovery) |

**Why p95, not avg?**
The average is pulled down by the 95% of jobs that succeed on the first attempt in ~55 ms. The p95 captures the worst-performing 5% — which includes retried jobs (delivery_count=2 or 3) that waited in the PEL and accumulated extra latency. If p95 is elevated, it means the retry path is slow or the queue is backing up.

**Why 500 ms?**
Under healthy conditions, p95 should be ~60–80 ms (processing time + queue wait for a nearly-empty queue). 500 ms means jobs are waiting ~440 ms in the queue before being consumed, which corresponds to a lag of ~2 jobs — a very early warning of worker slowdown.

---

## 5. The dashboard

Six widgets in a 2×3 grid:

1. **Job Throughput** — published vs processed rate. The gap between them is the net queue growth rate.
2. **Queue Lag** — `queue.lag` and `queue.pending`. Lag = not yet read; pending = read but not acked.
3. **DLQ Depth** — `dlq.depth` as a bar chart. Any bar > 0 is worth investigating.
4. **End-to-End Latency** — `jobs.e2e_latency_ms` avg and p95. The divergence between avg and p95 shows retry impact.
5. **Processing Duration** — `jobs.duration_ms` avg and p95. Should stay near 55 ms. If this rises, something is wrong with `simulate_work` (or in production, with the actual job logic).
6. **Failure Rate** — `jobs.failed` and `jobs.dead_lettered` as rates. `failed` retries; `dead_lettered` does not.

## 6. Check it

No code runs in this lesson. The check is design-level:

```bash
# Read and understand all three monitor queries above.
# For each, answer:
# 1. What single failure mode would cause this monitor to fire?
# 2. What action would you take when it fires?
# 3. When does it recover?
```

The answers are in §4 of this lesson.

## 7. Common mistakes

**"I set evaluation_window to 1 minute for the queue depth monitor."**
A 1-minute window fires immediately when the worker stops for 10 seconds. This creates alert fatigue because any brief container restart or deployment would page you. A 5-minute window is a deliberate choice to separate "momentary disruption" from "sustained degradation."

**"I monitor `jobs.failed` rate instead of `dlq.depth`."**
`jobs.failed` fires every time a job fails — including retries that will eventually succeed. The DLQ is for jobs that are permanently lost. Alert on the DLQ, not on individual failures.

**"I set warning and critical to the same threshold."**
Warning should fire before critical. It gives the on-call engineer a chance to investigate before paging. Set warning at ~50% of critical.

## 8. Say it out loud

A monitor's evaluation window is a deliberate delay between when a condition becomes true and when the alert fires; it distinguishes a momentary spike from a sustained problem worth waking someone up for. The DLQ monitor has a 1-minute window because any dead-lettered job is an immediate data-loss event, while the queue-depth monitor uses 5 minutes because a brief restart is not.

---

[← Lesson 06: Distributed Traces](06-traces.md) · [→ Lesson 08: Terraform](08-terraform.md)
