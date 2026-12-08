"""
Integration tests for src/queue.py.
Requires Redis running at REDIS_HOST:REDIS_PORT (default localhost:6379).
Skip with:  pytest tests/test_queue.py --ignore=tests/test_queue.py
Or mark all tests as skipped when Redis is unavailable (see skip_if_no_redis fixture).
"""
import pytest
import uuid
import redis as _redis

from src.queue import (
    get_client, ensure_group, publish, read_pending, read_new,
    ack, delivery_count, dead_letter, stream_lag, pending_count, dlq_length,
)
from src.config import REDIS_STREAM, REDIS_GROUP, REDIS_CONSUMER, REDIS_DLQ


# ── Fixtures ───────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def redis_client():
    """Return a Redis client; skip all tests in this module if Redis is unavailable."""
    r = get_client()
    try:
        r.ping()
    except (_redis.ConnectionError, _redis.TimeoutError):
        pytest.skip("Redis not reachable — start it with `make up` before running integration tests")
    return r


@pytest.fixture(autouse=True)
def clean_streams(redis_client):
    """Delete test streams before each test so they do not interfere."""
    test_stream = "test:jobs"
    test_dlq = "test:dlq"
    redis_client.delete(test_stream, test_dlq)
    yield
    redis_client.delete(test_stream, test_dlq)


STREAM = "test:jobs"
GROUP = "test-workers"
CONSUMER = "test-consumer-1"
DLQ = "test:dlq"


def _ensure(r):
    ensure_group(r, stream=STREAM, group=GROUP)


def _publish(r, job_type="stock_entry"):
    from src.jobs import Job
    j = Job.new()
    j.job_type = job_type
    return publish(r, j.to_stream(), stream=STREAM), j


# ── Tests ──────────────────────────────────────────────────────────────────────

class TestPublishAndRead:
    def test_publish_returns_stream_id(self, redis_client):
        _ensure(redis_client)
        msg_id, _ = _publish(redis_client)
        assert "-" in msg_id, f"Expected a stream ID like '123456-0', got: {msg_id}"

    def test_read_new_returns_one_message(self, redis_client):
        _ensure(redis_client)
        msg_id, job = _publish(redis_client)
        msgs = read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        assert len(msgs) == 1
        got_id, fields = msgs[0]
        assert got_id == msg_id
        assert fields["job_id"] == job.job_id

    def test_read_new_blocks_and_returns_empty_on_timeout(self, redis_client):
        _ensure(redis_client)
        msgs = read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        assert msgs == []


class TestPendingEntries:
    def test_unacked_message_appears_in_pending(self, redis_client):
        _ensure(redis_client)
        _publish(redis_client)
        # Read but do NOT ack
        read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        # Should now be in PEL
        assert pending_count(redis_client, stream=STREAM, group=GROUP) == 1

    def test_acked_message_removed_from_pending(self, redis_client):
        _ensure(redis_client)
        _publish(redis_client)
        msgs = read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        msg_id, _ = msgs[0]
        ack(redis_client, msg_id, stream=STREAM, group=GROUP)
        assert pending_count(redis_client, stream=STREAM, group=GROUP) == 0

    def test_read_pending_returns_unacked_message(self, redis_client):
        _ensure(redis_client)
        msg_id, _ = _publish(redis_client)
        read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        # Re-read via pending
        pending = read_pending(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP)
        assert len(pending) == 1
        assert pending[0][0] == msg_id

    def test_delivery_count_increments(self, redis_client):
        _ensure(redis_client)
        _publish(redis_client)
        # First delivery
        msgs = read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        msg_id, _ = msgs[0]
        assert delivery_count(redis_client, msg_id, stream=STREAM, group=GROUP) == 1
        # Re-read (pending delivery)
        read_pending(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP)
        assert delivery_count(redis_client, msg_id, stream=STREAM, group=GROUP) == 2


class TestDeadLetter:
    def test_dead_letter_moves_to_dlq_and_removes_from_pel(self, redis_client):
        _ensure(redis_client)
        msg_id, job = _publish(redis_client)
        read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        dead_letter(redis_client, msg_id, {"job_id": job.job_id, "job_type": job.job_type},
                    stream=STREAM, group=GROUP, dlq=DLQ)
        # PEL should be clear
        assert pending_count(redis_client, stream=STREAM, group=GROUP) == 0
        # DLQ should have one entry
        assert dlq_length(redis_client, dlq=DLQ) == 1

    def test_dlq_entry_contains_original_id(self, redis_client):
        _ensure(redis_client)
        msg_id, job = _publish(redis_client)
        read_new(redis_client, consumer=CONSUMER, stream=STREAM, group=GROUP, block_ms=200)
        dead_letter(redis_client, msg_id, {"job_id": job.job_id},
                    stream=STREAM, group=GROUP, dlq=DLQ)
        entries = redis_client.xrange(DLQ, "-", "+", count=1)
        assert entries[0][1]["original_id"] == msg_id


class TestStreamLag:
    def test_lag_increases_when_messages_not_read(self, redis_client):
        _ensure(redis_client)
        _publish(redis_client)
        _publish(redis_client)
        lag = stream_lag(redis_client, stream=STREAM, group=GROUP)
        assert lag == 2

    def test_lag_decreases_after_read(self, redis_client):
        _ensure(redis_client)
        _publish(redis_client)
        _publish(redis_client)
        read_new(redis_client, consumer=CONSUMER, count=2, stream=STREAM, group=GROUP, block_ms=200)
        lag = stream_lag(redis_client, stream=STREAM, group=GROUP)
        assert lag == 0
