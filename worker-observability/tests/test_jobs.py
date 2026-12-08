"""
Unit tests for src/jobs.py.
No Redis required — these run entirely in-process.
"""
import time
from unittest.mock import patch

import pytest

from src.jobs import Job, simulate_work, FAILURE_RATE, WORK_DURATION_S, JOB_TYPES


class TestJobCreation:
    def test_new_generates_unique_ids(self):
        """Each Job.new() call produces a different job_id (UUID)."""
        a, b = Job.new(), Job.new()
        assert a.job_id != b.job_id

    def test_new_selects_valid_type(self):
        """job_type is always one of the known JOB_TYPES strings."""
        for _ in range(20):
            assert Job.new().job_type in JOB_TYPES

    def test_new_attempt_is_zero(self):
        """A freshly created job starts at attempt=0 (not yet tried)."""
        assert Job.new().attempt == 0

    def test_new_published_at_is_utc_iso(self):
        """published_at is an ISO-8601 string with timezone info (UTC)."""
        from datetime import datetime, timezone
        j = Job.new()
        dt = datetime.fromisoformat(j.published_at)
        assert dt.tzinfo is not None


class TestSerialization:
    def test_round_trip(self):
        """to_stream() → from_stream() preserves all Job fields exactly."""
        j = Job.new()
        j2 = Job.from_stream(j.to_stream())
        assert j2.job_id == j.job_id
        assert j2.job_type == j.job_type
        assert j2.published_at == j.published_at
        assert j2.attempt == j.attempt

    def test_attempt_survives_round_trip(self):
        """attempt counter (retry count) is not lost when the job is re-read from Redis."""
        j = Job.new()
        j.attempt = 2
        j2 = Job.from_stream(j.to_stream())
        assert j2.attempt == 2

    def test_all_values_are_strings(self):
        """Redis Streams only accept string values — to_stream() must not emit ints or None."""
        fields = Job.new().to_stream()
        assert all(isinstance(v, str) for v in fields.values()), \
            "Redis Streams require string values; got non-string"

    def test_private_trace_fields_absent_when_empty(self):
        """Trace propagation fields (_dd_*) are omitted from the payload when not set."""
        fields = Job.new().to_stream()
        assert "_dd_trace_id" not in fields
        assert "_dd_parent_id" not in fields

    def test_private_trace_fields_present_when_set(self):
        """Trace propagation fields are included in the payload when explicitly set."""
        j = Job.new()
        j._dd_trace_id = "12345"
        j._dd_parent_id = "67890"
        fields = j.to_stream()
        assert fields["_dd_trace_id"] == "12345"
        assert fields["_dd_parent_id"] == "67890"


class TestE2eLatency:
    def test_latency_is_positive(self):
        """e2e_latency_ms() returns elapsed ms since the job was created (at least 10 ms)."""
        j = Job.new()
        time.sleep(0.01)
        assert j.e2e_latency_ms() >= 10.0

    def test_latency_grows_over_time(self):
        """e2e_latency_ms() increases as wall-clock time passes — it's not cached."""
        j = Job.new()
        t1 = j.e2e_latency_ms()
        time.sleep(0.05)
        t2 = j.e2e_latency_ms()
        assert t2 > t1


class TestSimulateWork:
    def test_success_path(self):
        """When random() is forced to 1.0 (above FAILURE_RATE), simulate_work returns True."""
        with patch("random.random", return_value=1.0):
            assert simulate_work(Job.new()) is True

    def test_failure_path(self):
        """When random() is forced to 0.0 (below FAILURE_RATE), simulate_work returns False."""
        with patch("random.random", return_value=0.0):
            assert simulate_work(Job.new()) is False

    def test_takes_approximately_50ms(self):
        """simulate_work sleeps ~50 ms to mimic real I/O work (keeps metrics meaningful)."""
        j = Job.new()
        t0 = time.monotonic()
        simulate_work(j)
        elapsed_ms = (time.monotonic() - t0) * 1000
        assert 40 <= elapsed_ms <= 200, f"Expected ~50 ms, got {elapsed_ms:.1f} ms"

    def test_failure_rate_is_roughly_5_percent(self):
        """Over 400 trials, failures land near FAILURE_RATE — confirms the constant is wired in."""
        failures = sum(1 for _ in range(400) if not simulate_work(Job.new()))
        low, high = 400 * FAILURE_RATE * 0.3, 400 * FAILURE_RATE * 3.0
        assert low <= failures <= high, \
            f"Failure rate out of expected range: {failures}/400"
