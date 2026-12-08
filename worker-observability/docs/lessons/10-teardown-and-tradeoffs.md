# Lesson 10 — Teardown and Trade-offs

## 1. Concept

**Teardown** is the deliberate act of removing every resource the project created: containers, streams, Terraform-managed monitors and dashboards. A clean teardown is as important as a clean setup. Resources left running cost money (Datadog custom metrics are billed per time series) and create confusion on the next run.

**Trade-offs** are the decisions where you chose one approach over another. Every architectural choice has a cost. Recording the trade-offs you made — and why — is what turns a demo into a document you can reason about later.

## 2. Why it matters here

After running the failure test, you have:
- A Redis container with a stream and a DLQ containing dead-lettered jobs
- A Datadog agent container (if you used `--profile datadog`)
- Three monitors and one dashboard in Datadog, billing your account
- Local `terraform.tfstate` recording what was created

Leaving these running is not a problem for the learning project, but it is a bad habit for real work.

## 3. What we build

No new code. This lesson uses existing Makefile targets.

## 4. Teardown steps

```bash
cd worker-observability/

# 1. Stop the producer and worker (Ctrl-C if running in foreground,
#    or kill by PID if running in background).

# 2. Destroy Terraform resources (monitors and dashboard in Datadog).
#    Requires credentials in environment (source .env first).
set -a && source .env && set +a
make tf-destroy
# Expected: 4 destroyed (3 monitors + 1 dashboard)

# 3. Stop all containers (Redis + Datadog Agent if profile was used).
make down
# Expected: containers stopped and removed.

# 4. Verify Redis is gone.
redis-cli ping 2>&1
# Expected: "Could not connect to Redis at 127.0.0.1:6379: Connection refused"

# 5. Verify no Terraform state remains locally.
ls terraform/terraform.tfstate 2>/dev/null || echo "state file gone"
# Note: terraform destroy removes resources but keeps terraform.tfstate.
# The state file now records "0 resources managed". That is correct.
```

## 5. Trade-offs made in this project

### Trade-off 1: Redis Streams over RabbitMQ

**Chosen:** Redis Streams with consumer groups.
**Rejected:** RabbitMQ.

**Reason:** Redis is already the most common dependency in small stacks (cache, session store, pub/sub). Adding it here means one fewer service to operate. RabbitMQ has better protocol-level features (priority queues, exchange routing, message TTL), but those are YAGNI for this learning project. The key Streams features we needed — acknowledgement, pending entry visibility, consumer group fan-out — are all present.

**Cost:** Redis Streams lacks some convenience features of AMQP (native message TTL, dead-letter exchange routing, priority queues). In a production system doing complex routing, RabbitMQ is the better choice.

---

### Trade-off 2: `delivery_count` over an `attempt` field in the payload

**Chosen:** Use Redis's built-in `delivery_count` from XPENDING as the retry counter.
**Rejected:** Embed an `attempt` counter in the job JSON and increment it on failure.

**Reason:** An application-side counter requires a write that can be lost if the worker crashes between the counter increment and the XADD. Redis's delivery_count is updated atomically by the XREADGROUP command itself. The counter cannot be lost.

**Cost:** You cannot see the retry count inside the stream entry without a separate XPENDING call. With an embedded counter, the stream entry itself shows the retry history. We accept this cost because correctness matters more than convenience.

---

### Trade-off 3: `distribution()` over `histogram()` for latency metrics

**Chosen:** `statsd.distribution()` — sends individual data points (or sketches); Datadog computes global percentiles server-side.
**Rejected:** `statsd.histogram()` — aggregates locally; generates `.avg`, `.95percentile`, etc. as separate metrics.

**Reason:** With a single worker, `histogram()` works fine — the local p95 is the global p95. But if you scale to multiple workers, `histogram()` gives you the average of per-host p95 values, not the true global p95. `distribution()` is statistically correct at any scale. The cost: it requires the Distribution Metrics feature to be enabled on your Datadog plan.

---

### Trade-off 4: Console metrics (USE_DATADOG=false) as a first-class mode

**Chosen:** Every metric is always logged as a JSON line, even when DogStatsD is active.
**Rejected:** Metrics only go to DogStatsD; nothing in the console.

**Reason:** During development and in CI, there is often no Datadog agent. Logging metrics as JSON means you can grep for them, pipe them to `jq`, and verify they have the right names and tags without needing a Datadog account. It also means the first four lessons work without any credentials.

**Cost:** Double-writing metrics (log + DogStatsD) adds a small amount of I/O. At 5 jobs/s, this is negligible. At 50,000 jobs/s, you would want to disable the console logging path.

---

### Trade-off 5: Local Terraform state

**Chosen:** Store `terraform.tfstate` locally (in `terraform/`).
**Rejected:** Remote state (Terraform Cloud, S3, GCS).

**Reason:** This is a single-developer learning project. Remote state is essential when multiple people run Terraform against the same environment (concurrent runs can corrupt local state). Here, only one person runs Terraform, so local state is sufficient.

**Cost:** If the state file is deleted, Terraform loses track of what it created and `terraform destroy` will not clean up. The mitigation is the `.gitignore` entry (don't commit it) and the teardown instructions in this lesson.

## 6. Check it

```bash
make tf-destroy && make down
```

Expected final state:
- No running containers: `podman ps | grep -E "redis|datadog"` → empty
- No Terraform resources: open Datadog → Monitors → `[Worker Obs]` → no results

## 7. Say it out loud

Teardown is a first-class operation in a learning project because it confirms you understand what you created and closes the billing loop; a monitor left running is a monitor that sends alerts and costs money for work you thought was done. Recording trade-offs is not academic — it is the documentation that tells the next engineer (or your future self) why the system looks the way it does, so they change the right thing when requirements change.

---

[← Lesson 09: Failure Test](09-failure-test.md) · [← Back to index](../../README.md)
