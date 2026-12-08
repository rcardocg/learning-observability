# Lesson 00 — The Test Suite

The tests are split into two files that mirror a hard boundary in the system: **business logic** (no external dependencies) vs. **queue mechanics** (requires Redis).

---

## `tests/test_jobs.py` — unit tests, no Redis needed

These run entirely in-process. They prove the data model and work simulation are correct before anything touches the network.

### `TestJobCreation`
Checks the invariants of `Job.new()`:
- Every call produces a **unique UUID** (`job_id`).
- `job_type` is always one of the known `JOB_TYPES` strings.
- `attempt` starts at **0** — the job has not been tried yet.
- `published_at` is a valid **UTC ISO-8601 timestamp** — required for e2e latency calculations.

### `TestSerialization`
`Job` travels over Redis Streams as a flat `dict[str, str]`. These tests verify the round-trip:
- `to_stream()` → `from_stream()` preserves every field exactly.
- The `attempt` counter (retry count) survives serialization.
- **All values are strings** — Redis Streams reject any other type.
- Datadog trace propagation fields (`_dd_trace_id`, `_dd_parent_id`) are **omitted when not set** and included when they are — so spans only link across services when there is actually a parent trace.

### `TestE2eLatency`
`e2e_latency_ms()` measures wall-clock milliseconds since `published_at`:
- Returns a positive value immediately after creation.
- Keeps **growing** as time passes — it is not cached.

### `TestSimulateWork`
`simulate_work()` stands in for real I/O work:
- Returns `True` on success, `False` on failure — controlled by `random.random()`.
- Mocking `random.random` to `1.0` or `0.0` forces the success or failure path deterministically.
- Sleeps **~50 ms** to make latency metrics meaningful.
- Over 400 trials the failure rate lands near `FAILURE_RATE` (5%) — confirms the constant is actually wired in.

---

## `tests/test_queue.py` — integration tests, requires Redis

These tests prove the Redis Streams mechanics that power at-least-once delivery and retries. Run `make up` before running them.

### `TestPublishAndRead`
- `publish()` returns a Redis Stream ID in `<milliseconds>-<sequence>` form.
- `read_new()` delivers the published message to the consumer with the correct `job_id`.
- A **blocking read** (`block_ms`) returns `[]` on timeout instead of raising — no busy-loop.

### `TestPendingEntries`
Redis keeps a Pending Entry List (PEL) per consumer group — the at-least-once guarantee:
- A **read-but-not-acked** message stays in the PEL so it is never silently dropped.
- `ack()` removes it from the PEL — signals the job was processed successfully.
- `read_pending()` re-delivers the same message ID so a restarted worker can retry it.
- Redis tracks a **delivery count** per message; it increments on every re-delivery and is used to detect stuck jobs before they hit the retry limit.

### `TestDeadLetter`
When a job exhausts its retries:
- `dead_letter()` **atomically acks** the message (clears the PEL) and appends it to the DLQ stream.
- The DLQ entry stores the **original Stream ID** so the failed job can be traced back to its first delivery.

### `TestStreamLag`
`stream_lag()` returns the number of messages not yet delivered to any consumer in the group:
- Increases as messages are published and not read — the metric that triggers scaling alerts.
- Drops to **0** after all messages are consumed — confirms the worker is keeping up.

---

## Why the split matters

| | `test_jobs.py` | `test_queue.py` |
|---|---|---|
| Requires Redis | No | Yes |
| What it proves | Data model and business logic | At-least-once delivery and retry mechanics |
| Runs in CI without infra | Yes | No (skip with `--ignore=tests/test_queue.py`) |
| Speed | Fast (~20 s, mostly `simulate_work` sleeps) | Slower (real network round-trips) |

---

[← Index](../../README.md) · [→ Lesson 01: What and Why](01-what-and-why.md)
