"""
queue.py — Redis Streams wrapper.

Vocabulary used throughout this module:
  stream   — a Redis Stream key (e.g. "jobs")
  group    — a consumer group: a named cursor + pending-entries list
  PEL      — Pending Entries List: messages read by this group but not yet ACKed
  lag      — messages in the stream that have NOT been delivered to the group yet
  DLQ      — dead-letter stream: jobs that exhausted all retry attempts

This module is the only place that calls Redis Streams commands.
"""
import time
from typing import Optional

import redis

from src.config import (
    REDIS_HOST, REDIS_PORT,
    REDIS_STREAM, REDIS_GROUP, REDIS_CONSUMER, REDIS_DLQ,
    MAX_RETRIES,
)


def get_client() -> redis.Redis:
    """Return a Redis client with decode_responses=True (all values are str)."""
    return redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


def wait_for_redis(r: redis.Redis, retries: int = 10, delay: float = 1.0) -> None:
    """Block until Redis responds to PING. Raises RuntimeError after retries."""
    for attempt in range(retries):
        try:
            r.ping()
            return
        except (redis.ConnectionError, redis.TimeoutError):
            time.sleep(delay)
    raise RuntimeError(f"Cannot connect to Redis at {REDIS_HOST}:{REDIS_PORT}")


def ensure_group(
    r: redis.Redis,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
) -> None:
    """
    Create the consumer group if it does not exist.

    id="$" means "deliver only messages added AFTER this call".
    id="0" means "start from the very beginning of the stream".

    We use "0" here so that if the worker restarts, it re-reads any pending
    (unacknowledged) messages from before the restart.

    mkstream=True creates the stream key itself if it does not exist yet —
    otherwise Redis raises an error if you try to create a group on a
    non-existent stream.
    """
    try:
        r.xgroup_create(stream, group, id="0", mkstream=True)
    except redis.exceptions.ResponseError as exc:
        # "BUSYGROUP Consumer Group name already exists" is expected on restart.
        if "BUSYGROUP" not in str(exc):
            raise


def publish(r: redis.Redis, fields: dict, stream: str = REDIS_STREAM) -> str:
    """
    XADD a job to the stream.

    XADD key * field1 value1 field2 value2 …
    The '*' tells Redis to auto-generate a millisecond-precision ID.

    All values must be strings (Redis Streams store byte strings).
    Returns the generated message ID, e.g. "1718000000000-0".
    """
    return r.xadd(stream, fields)


def read_pending(
    r: redis.Redis,
    consumer: str = REDIS_CONSUMER,
    count: int = 10,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
) -> list[tuple[str, dict]]:
    """
    Re-read messages that this consumer has already received but not ACKed.

    XREADGROUP GROUP group consumer STREAMS key 0-0
    '0-0' means "give me all pending messages for this consumer from the start".
    Returns a list of (message_id, fields_dict) tuples.
    """
    result = r.xreadgroup(group, consumer, {stream: "0-0"}, count=count)
    if result:
        return result[0][1]   # list[(id, dict)]
    return []


def read_new(
    r: redis.Redis,
    consumer: str = REDIS_CONSUMER,
    count: int = 1,
    block_ms: int = 1000,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
) -> list[tuple[str, dict]]:
    """
    Block and read the next message NOT yet delivered to this group.

    XREADGROUP GROUP group consumer COUNT 1 BLOCK ms STREAMS key >
    '>' means "only messages newer than the group's last-delivered-id".
    Returns a list of (message_id, fields_dict) tuples; empty list on timeout.
    """
    result = r.xreadgroup(group, consumer, {stream: ">"}, count=count, block=block_ms)
    if result:
        return result[0][1]
    return []


def ack(
    r: redis.Redis,
    msg_id: str,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
) -> None:
    """
    XACK removes the message from the PEL, signalling successful processing.
    After XACK the message still exists in the stream but is no longer pending.
    """
    r.xack(stream, group, msg_id)


def delivery_count(
    r: redis.Redis,
    msg_id: str,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
) -> int:
    """
    How many times this message has been delivered to any consumer in the group.
    Redis increments this counter each time XREADGROUP returns the message.
    Returns 0 if the message is no longer in the PEL (already ACKed or not found).
    """
    entries = r.xpending_range(stream, group, msg_id, msg_id, count=1)
    if entries:
        return entries[0]["times_delivered"]
    return 0


def dead_letter(
    r: redis.Redis,
    msg_id: str,
    fields: dict,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
    dlq: str = REDIS_DLQ,
) -> None:
    """
    Copy the message to the DLQ stream, then ACK it in the main stream.
    The DLQ entry records the original message ID so it can be correlated.
    """
    r.xadd(dlq, {"original_id": msg_id, **fields})
    ack(r, msg_id, stream, group)


def stream_lag(
    r: redis.Redis,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
) -> int:
    """
    Messages in the stream that have NOT yet been delivered to this group.
    Redis 7.0+ reports this as the 'lag' field in XINFO GROUPS.
    Returns 0 if the stream or group does not exist yet.
    """
    try:
        for info in r.xinfo_groups(stream):
            if info["name"] == group:
                return info.get("lag") or 0
    except redis.exceptions.ResponseError:
        pass
    return 0


def pending_count(
    r: redis.Redis,
    stream: str = REDIS_STREAM,
    group: str = REDIS_GROUP,
) -> int:
    """Messages delivered to this group but not yet ACKed (the PEL size)."""
    try:
        info = r.xpending(stream, group)
        return info.get("pending", 0)
    except redis.exceptions.ResponseError:
        return 0


def dlq_length(r: redis.Redis, dlq: str = REDIS_DLQ) -> int:
    """Total entries in the dead-letter stream."""
    try:
        return r.xlen(dlq)
    except redis.exceptions.ResponseError:
        return 0
