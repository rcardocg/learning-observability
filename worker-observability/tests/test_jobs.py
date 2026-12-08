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
        a, b = Job.new(), Job.new()
        assert a.job_id != b.job_id

    def test_new_selects_valid_type(self):
        for _ in range(20):
            assert Job.new().job_type in JOB_TYPES

    def test_new_attempt_is_zero(self):
        assert Job.new().attempt == 0

    def test_new_published_at_is_utc_iso(self):
        from datetime import datetime, timezone
        j = Job.new()
        # Must parse without error and be timezone-aware
        dt = datetime.fromisoformat(j.published_at)
        assert dt.tzinfo is not None


class TestSerialization:
    def test_round_trip(self):
        j = Job.new()
        j2 = Job.from_stream(j.to_stream())
        assert j2.job_id == j.job_id
        assert j2.job_type == j.job_type
        assert j2.published_at == j.published_at
        assert j2.attempt == j.attempt

    def test_attempt_survives_round_trip(self):
        j = Job.new()
        j.attempt = 2
        j2 = Job.from_stream(j.to_stream())
        assert j2.attempt == 2

    def test_all_values_are_strings(self):
        fields = Job.new().to_stream()
        assert all(isinstance(v, str) for v in fields.values()), \
            "Redis Streams require string values; got non-string"

    def test_private_trace_fields_absent_when_empty(self):
        fields = Job.new().to_stream()
        assert "_dd_trace_id" not in fields
        assert "_dd_parent_id" not in fields

    def test_private_trace_fields_present_when_set(self):
        j = Job.new()
        j._dd_trace_id = "12345"
        j._dd_parent_id = "67890"
        fields = j.to_stream()
        assert fields["_dd_trace_id"] == "12345"
        assert fields["_dd_parent_id"] == "67890"


class TestE2eLatency:
    def test_latency_is_positive(self):
        j = Job.new()
        time.sleep(0.01)
        assert j.e2e_latency_ms() >= 10.0

    def test_latency_grows_over_time(self):
        j = Job.new()
        t1 = j.e2e_latency_ms()
        time.sleep(0.05)
        t2 = j.e2e_latency_ms()
        assert t2 > t1


class TestSimulateWork:
    def test_success_path(self):
        with patch("random.random", return_value=1.0):   # 1.0 >= FAILURE_RATE → success
            assert simulate_work(Job.new()) is True

    def test_failure_path(self):
        with patch("random.random", return_value=0.0):   # 0.0 < FAILURE_RATE → failure
            assert simulate_work(Job.new()) is False

    def test_takes_approximately_50ms(self):
        j = Job.new()
        t0 = time.monotonic()
        simulate_work(j)
        elapsed_ms = (time.monotonic() - t0) * 1000
        assert 40 <= elapsed_ms <= 200, f"Expected ~50 ms, got {elapsed_ms:.1f} ms"

    def test_failure_rate_is_roughly_5_percent(self):
        # Statistical test: over 400 trials, the failure count should be near 5%.
        # Probability of this failing randomly is < 0.001.
        failures = sum(1 for _ in range(400) if not simulate_work(Job.new()))
        low, high = 400 * FAILURE_RATE * 0.3, 400 * FAILURE_RATE * 3.0
        assert low <= failures <= high, \
            f"Failure rate out of expected range: {failures}/400"
