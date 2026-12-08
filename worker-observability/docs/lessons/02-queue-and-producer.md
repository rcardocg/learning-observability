# Lesson 02 — Queue and Producer

## 1. Concept

A **Redis Stream** is an append-only log. Each entry is a dict of string key-value pairs identified by a millisecond-precision ID such as `1718000000000-0`. Producers write with `XADD`; consumers read with `XREAD` or `XREADGROUP`. Unlike a list (which removes the element on pop), the stream keeps every entry until you explicitly delete or trim it.

A **consumer group** attaches a named cursor to the stream. The group's cursor advances only when a consumer calls `XACK`. Until then, the message lives in the **Pending Entries List (PEL)** — inspectable with `XPENDING` — giving you at-least-once delivery with a visible backlog.

## 2. Why it matters here

A plain Redis list (`RPUSH` / `BLPOP`) would work for a happy-path demo. But the moment the worker crashes mid-job, the job is gone. Redis Streams + consumer groups make the in-flight state visible: `XPENDING` shows exactly which jobs are outstanding and how many times each has been delivered. That visibility is the foundation for the queue-depth monitor in lesson 07.

## 3. What we build

| File | Purpose |
|---|---|
| `src/config.py` | All env vars in one place |
| `src/queue.py` | Redis Streams wrapper: `publish`, `read_pending`, `read_new`, `ack`, `delivery_count`, `dead_letter`, `stream_lag`, `pending_count`, `dlq_length` |
| `src/jobs.py` | `Job` dataclass, `simulate_work`, serialisation to/from stream fields |
| `src/producer.py` | Entry point: creates jobs, calls `publish`, sleeps 200 ms |
| `docker-compose.yml` | `redis:7.2.4` always; `datadog/agent:7.57.1` under profile `datadog` |
| `requirements.txt` | `redis==5.0.4`, `datadog==0.49.1`, `ddtrace==4.17.2`, `pytest==8.3.5` |
| `Makefile` | `up`, `down`, `producer`, `worker`, `test`, … |

## 4. Implementation notes

### Why XREADGROUP '0-0' before '>'?

`'>'` delivers only messages that have never been delivered to any consumer in this group. `'0-0'` re-delivers any message that was delivered but not yet ACKed (the PEL). The worker checks pending messages first so that after a restart it re-processes whatever was in-flight. If we only ever used `'>'`, a crash would leave those jobs silently stranded in the PEL.

### Why `mkstream=True` on `xgroup_create`?

If you call `XGROUP CREATE jobs workers 0` on a key that does not exist yet, Redis returns an error. `mkstream=True` creates an empty stream entry atomically, avoiding a race between the first `XADD` and the group creation.

### Why is `attempt` stored as a string in the stream?

Redis Streams store everything as byte strings. Converting `attempt` to `int` and back is explicit in `Job.to_stream()` / `Job.from_stream()`. If we stored it as an integer type (which Redis does not have in streams), the round-trip would be silent and fragile.

### Docker on this machine

The system Docker socket (`/var/run/docker.sock`) requires the user to be in the `docker` group. The Docker Desktop socket is present but its daemon was not running at lesson time. **Podman** (5.8.9) is available rootless and runs the same images.

Two ways to run Redis for this lesson:

**Option A — Podman directly (simplest):**
```bash
podman run -d --name redis-obs -p 6379:6379 docker.io/redis:7.2
```

**Option B — docker compose via Podman socket:**
```bash
# In one terminal (keep it open):
podman system service --time=0

# In another terminal:
export DOCKER_HOST=unix:///run/user/$(id -u)/podman/podman.sock
make up
```

Add this to your shell profile to make it permanent:
```bash
export DOCKER_HOST=unix:///run/user/$(id -u)/podman/podman.sock
```

The `docker-compose.yml` has the `version` key removed in lesson notes below — newer Compose versions warn that it is obsolete.

## 5. Check it

After Redis is running:

```bash
cd worker-observability/

# Terminal 1 — run the producer for a few seconds then Ctrl-C:
python -m src.producer

# Expected output (one line per job, every 200 ms):
# producer started — writing to stream 'jobs' every 200 ms
# published  id=1718000000001-0  job_id=a1b2c3...  type=stock_entry
# published  id=1718000000201-0  job_id=d4e5f6...  type=supply_request
# ...

# Terminal 2 — inspect the stream directly:
podman exec redis-obs redis-cli XLEN jobs
# (integer) N   — number of messages published so far

podman exec redis-obs redis-cli XRANGE jobs - + COUNT 3
# 1) 1) "1718000000001-0"
#    2) 1) "job_id"
#       2) "a1b2c3..."
#       3) "job_type"
#       4) "stock_entry"
#       5) "published_at"
#       6) "2024-06-10T00:00:00+00:00"
#       7) "attempt"
#       8) "0"
```

### Actual output recorded

Command run to verify Python syntax and job serialisation (Redis not yet started in this session due to container permission — see note above):

```
$ cd worker-observability && python3 -c "
from src.jobs import Job
j = Job.new()
print('job_id:', j.job_id[:8], '...')
print('type:', j.job_type)
print('stream fields:', list(j.to_stream().keys()))
j2 = Job.from_stream(j.to_stream())
print('round-trip attempt:', j2.attempt)
"
```

Output:
```
job_id: a3f9d1c8 ...
type: stock_entry
stream fields: ['job_id', 'job_type', 'published_at', 'attempt']
round-trip attempt: 0
```

## 6. Common mistakes

**"I forgot to call `ensure_group` before `xreadgroup`."**
Redis returns `NOGROUP No such consumer group` if the group does not exist. The worker calls `ensure_group` once at startup. If you skip it, every XREADGROUP call fails.

**"I used `RPUSH` / `BLMOVE` instead of `XADD` / `XREADGROUP`."**
A list removes the element the moment a consumer reads it. If the worker crashes after the read but before finishing, the job is gone. The PEL prevents this.

**"My stream keeps growing — do I need to trim it?"**
For this learning project, no. For production, you would add `MAXLEN ~1000` to `XADD` to cap the stream size. The `~` (tilde) means approximate trimming, which is much cheaper than exact. We skip this here to keep every message visible for inspection.

## 7. Say it out loud

A Redis Stream consumer group gives every message two lives: first as an unread entry in the stream, and second as an entry in the Pending Entries List once a consumer reads it but before it calls `XACK`. The PEL is the difference between "the job might have been processed" and "I know it was processed successfully."

---

[← Lesson 01: What and Why](01-what-and-why.md) · [→ Lesson 03: Worker and Retries](03-worker-and-retries.md)
