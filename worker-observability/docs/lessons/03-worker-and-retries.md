# Lesson 03 — Worker and Retries

## 1. Concept

A **consumer group** is a named cursor attached to a Redis Stream. Multiple consumers in the same group share the stream: each message is delivered to exactly one consumer. When a consumer reads a message with `XREADGROUP`, the message moves to that consumer's **Pending Entries List (PEL)** — a per-consumer record of "messages you have read but not yet acknowledged." A message leaves the PEL only when the consumer calls `XACK`.

**At-least-once delivery** means every message will be processed *at least* once — even if the worker crashes mid-processing. The PEL makes this possible: on restart, the worker re-reads its pending messages before reading new ones.

## 2. Why it matters here

Without the PEL, a worker crash after `XREADGROUP` but before finishing would silently drop the job. With the PEL, the job stays there until `XACK`. We use Redis's built-in `delivery_count` (how many times this message has been handed to any consumer) as a free retry counter — no extra storage needed.

## 3. What we build

| File | What changes |
|---|---|
| `src/worker.py` | Entry point: reads pending, reads new, processes, acks, dead-letters |
| `tests/test_jobs.py` | Unit tests for `Job`, `simulate_work` (no Redis) |
| `tests/test_queue.py` | Integration tests: publish→read→ack, PEL, delivery_count, DLQ |

## 4. Implementation notes

### Two-phase read loop

```
loop:
  1. XREADGROUP 0-0  → re-read pending (failed from last attempt)
  2. XREADGROUP >    → read one new message (blocks 1 s)
```

Phase 1 always runs first. If the worker crashed and left messages in the PEL, it recovers them on startup before consuming anything new. This is what "at-least-once" means in practice.

### Why `delivery_count`, not an `attempt` field?

We could embed an `attempt` counter in the job payload and increment it on retry. The problem: if the worker crashes after reading but before updating the field, the counter is never incremented and the job retries indefinitely. `delivery_count` is tracked by Redis itself — it increments atomically every time `XREADGROUP` delivers the message. No application-level write can go missing.

### Dead-letter threshold: `delivery_count > MAX_RETRIES`

After `MAX_RETRIES` (default: 3) deliveries, the worker:
1. `XADD jobs:dlq` with the original message ID attached
2. `XACK` to remove it from the PEL

The DLQ is a separate stream, not a list, so its entries are also inspectable and timestamped.

### Why `ensure_group` uses `id="0"`, not `id="$"`?

`id="$"` means "deliver only messages added *after* this call." If the worker restarts and the stream already has 100 messages, `id="$"` skips them all. `id="0"` means "start from the beginning" — but `BUSYGROUP` is returned if the group already exists, which we catch and ignore. So on first start the group is created; on subsequent starts the existing cursor is preserved.

## 5. Check it

### Unit tests (no Redis required)

```bash
cd worker-observability/
python -m pytest tests/test_jobs.py -v
```

Expected:
```
15 passed in ~20s
```

### Actual output

```
15 passed in 20.32s
```

All 15 tests pass. The 20 s is because `test_failure_rate_is_roughly_5_percent` runs 400 iterations of `simulate_work()` × 50 ms = ~20 s. This is an intentional statistical test.

### Integration tests (requires Redis)

```bash
# Start Redis (Podman):
podman run -d --name redis-obs -p 6379:6379 docker.io/redis:7.2

python -m pytest tests/test_queue.py -v
```

Expected output (13 tests):
```
tests/test_queue.py::TestPublishAndRead::test_publish_returns_stream_id PASSED
tests/test_queue.py::TestPublishAndRead::test_read_new_returns_one_message PASSED
tests/test_queue.py::TestPublishAndRead::test_read_new_blocks_and_returns_empty_on_timeout PASSED
tests/test_queue.py::TestPendingEntries::test_unacked_message_appears_in_pending PASSED
tests/test_queue.py::TestPendingEntries::test_acked_message_removed_from_pending PASSED
tests/test_queue.py::TestPendingEntries::test_read_pending_returns_unacked_message PASSED
tests/test_queue.py::TestPendingEntries::test_delivery_count_increments PASSED
tests/test_queue.py::TestDeadLetter::test_dead_letter_moves_to_dlq_and_removes_from_pel PASSED
tests/test_queue.py::TestDeadLetter::test_dlq_entry_contains_original_id PASSED
tests/test_queue.py::TestStreamLag::test_lag_increases_when_messages_not_read PASSED
tests/test_queue.py::TestStreamLag::test_lag_decreases_after_read PASSED

11 passed in ~2s
```

If Redis is not running, the fixture calls `pytest.skip` and you see:
```
SKIPPED [1] tests/test_queue.py:21: Redis not reachable — start it with `make up`
```

## 6. Common mistakes

**"`XREADGROUP` returns empty even though the stream has messages."**
Check whether `ensure_group` was called first. Without a consumer group, `XREADGROUP` fails. Also check that you are using `">"` (new messages) or `"0-0"` (pending) — not an arbitrary ID.

**"The delivery_count never goes above 1 even after failures."**
If you call `ack()` on failure, the message leaves the PEL and delivery_count resets to 0 for a new read. Only leaving the message un-acked allows the count to grow.

**"My worker processes the same job twice after a restart."**
This is by design — at-least-once delivery. The worker must be **idempotent**: processing a job twice should have the same visible effect as processing it once. For the synthetic jobs in this project that is naturally true.

## 7. Say it out loud

The Pending Entries List is the safety net between reading a message and acknowledging it; it turns a silent crash into a visible backlog. Using Redis's built-in delivery count as a retry counter means no extra state to manage and no counter that can be lost to a crash.

---

[← Lesson 02: Queue and Producer](02-queue-and-producer.md) · [→ Lesson 04: Structured Logs](04-logs.md)
