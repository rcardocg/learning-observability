# Lesson 09 — Failure Test

## 1. Concept

A **failure test** is a controlled experiment where you deliberately break part of a system and observe how your monitoring responds. Its purpose is to validate that:
1. Your monitors fire when they should.
2. The recovery path works and monitors resolve cleanly.
3. The time-to-detect (TTD) matches your expectations.

A monitor that only fires in production — when you need it most — but has never been tested is a monitor you cannot trust.

## 2. Why it matters here

We designed the queue-lag monitor with a 5-minute evaluation window and a threshold of 50. The failure test verifies those numbers: does the lag actually cross 50 when the worker stops? Does the monitor fire after 5 minutes? Does it recover within 5 minutes of the worker restarting? Answering these questions from data is the difference between a theorised threshold and a validated one.

## 3. What we build

| File | Purpose |
|---|---|
| `scripts/failure_test.sh` | Stops worker, waits, restarts it, records timestamps |

## 4. Implementation notes

### What the script measures

```
T0  worker stopped
T1  queue.lag > 50 observed
T2  worker restarted
T3  queue.lag < 10 observed (recovery)
```

Expected durations (with producer at 5 jobs/s):
- T0 → T1: ~10 s (at 5 jobs/s, lag reaches 50 in 10 s)
- T2 → T3: ~20 s (worker at ~18 jobs/s drains the backlog: 5 × 120 s = 600 jobs / 18 ≈ 33 s, but lag falls below 50 faster since we also process ~18 jobs/s while only 5 arrive)

### Why the monitor fires later than T1

The queue-lag monitor uses `avg(last_5m)`. Even if lag jumps to 300 at T1, the 5-minute average is a mix of the high value and the preceding 0s. The monitor fires when the 5-minute average consistently exceeds 50 — approximately T1 + 5 minutes.

### Dead letters during the backlog drain

When the worker restarts and drains 600 queued jobs, some will fail (5% failure rate). Those go to the PEL, are retried up to 3 times, and after 3 deliveries, go to the DLQ. This is expected and healthy behaviour. After the drain, check:
```bash
redis-cli XLEN jobs:dlq
```
You should see dead-lettered entries. The DLQ monitor will have fired.

### Stopping the worker by PID vs docker compose

The script accepts a worker PID for running the worker with `python -m src.worker`. If you run the worker in a container: comment out the `kill` line and use `docker compose stop worker` / `docker compose start worker` instead.

## 5. Check it

```bash
# Terminal 1: start producer and worker
source .env
USE_DATADOG=true python -m src.producer &
PROD_PID=$!
USE_DATADOG=true python -m src.worker &
WORKER_PID=$!

# Terminal 2: run failure test
bash scripts/failure_test.sh $WORKER_PID
```

Expected console output:
```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Worker Observability — Failure Test
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

[18:00:00] T0=18:00:00 — stopping worker
[18:00:00] Sent SIGTERM to PID 12345
[18:00:00] Polling queue lag every 5s for up to 120s...
[18:00:05]   queue.lag=25  (elapsed=5s)
[18:00:10]   queue.lag=51  (elapsed=10s)
[18:00:10] ✓ T1=18:00:10 — queue lag crossed 50 (lag=51) after 10s
[18:00:10] Waiting 110s more (total pause = 2 min from T0)...
[18:02:00] T2=18:02:00 — restarting worker
  Run in another terminal:  python -m src.worker
  Then press Enter here to continue monitoring.

[18:02:05]   queue.lag=600
[18:02:10]   queue.lag=510
[18:02:20]   queue.lag=420
[18:02:40]   queue.lag=8
[18:02:40] ✓ T3=18:02:40 — queue lag recovered below 10 (lag=8)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Failure Test Summary
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  T0 (worker stopped):    18:00:00
  T1 (lag > 50):          18:00:10
  T2 (worker restarted):  18:02:00
  T3 (lag recovered < 10):18:02:40

  Expected monitor behaviour:
  - 'queue lag high' fires ~5 min after T1 → ~18:05:10
  - 'queue lag high' recovers ~5 min after T3 → ~18:07:40
  - 'dlq non-empty' may fire if retried jobs exhaust MAX_RETRIES during drain
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

### In Datadog

After the test, open the dashboard (URL from `terraform output dashboard_url`). You should see:
- A large spike in `queue.lag` chart starting at T0
- A sharp drop back to 0 after T2
- A bump in `jobs.failed` and `jobs.dead_lettered` during the drain
- The queue-lag monitor alert notification around T0 + 5 min

## 6. Common mistakes

**"The queue lag never reaches 50."**
Check that the producer is running: `ps aux | grep producer` or look for `job_published` log lines. If the producer is stopped, there are no new messages and lag stays at 0.

**"The monitor never fires even though lag was above 50 for 5+ minutes."**
Check the monitor evaluation window in Datadog → Monitors → Manage Monitors. Also check that `USE_DATADOG=true` and the agent is running: `docker compose --profile datadog ps`. Metrics must actually reach Datadog for monitors to evaluate.

**"The queue drains much faster than expected."**
Normal — the worker processes ~18 jobs/s while only 5 jobs/s arrive. A 2-minute backlog (600 jobs) drains in ~33 seconds. The lag chart spike is sharp and narrow.

## 7. Say it out loud

A failure test is not about breaking things; it is about confirming that your monitoring would catch a real failure before you find out about it from a user. The expected output of a failure test is a monitor that fires, a log of exactly when it fired relative to the actual failure, and a monitor that recovers cleanly once the problem is fixed.

---

[← Lesson 08: Terraform](08-terraform.md) · [→ Lesson 10: Teardown and Trade-offs](10-teardown-and-tradeoffs.md)
