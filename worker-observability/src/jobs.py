"""
jobs.py — job model, work simulation, and failure simulation.

A Job carries only synthetic data. No personal information is ever put in a job.
All fields are strings so they round-trip through Redis Streams without conversion loss.
"""
import random
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import ClassVar

FAILURE_RATE: float = 0.05          # ~5 % of jobs fail (simulated)
WORK_DURATION_S: float = 0.050      # 50 ms of simulated work
JOB_TYPES: tuple[str, ...] = ("stock_entry", "supply_request")


@dataclass
class Job:
    job_id: str
    job_type: str
    published_at: str    # ISO-8601 UTC, e.g. "2024-01-01T00:00:00+00:00"
    attempt: int = 0

    # Fields added by the telemetry layer (lesson 06); ignored until then.
    _dd_trace_id: str = ""
    _dd_parent_id: str = ""

    # Reserved field names that must NOT appear in metric tags.
    _PRIVATE_FIELDS: ClassVar[tuple[str, ...]] = ("_dd_trace_id", "_dd_parent_id")

    @classmethod
    def new(cls) -> "Job":
        """Create a fresh synthetic job. No personal data."""
        return cls(
            job_id=uuid.uuid4().hex,
            job_type=random.choice(JOB_TYPES),
            published_at=datetime.now(timezone.utc).isoformat(),
        )

    def to_stream(self) -> dict[str, str]:
        """
        Serialise to a Redis Streams field-value dict.
        Redis Streams store everything as byte strings; we convert here.
        Private trace fields are only included when non-empty.
        """
        data = {
            "job_id": self.job_id,
            "job_type": self.job_type,
            "published_at": self.published_at,
            "attempt": str(self.attempt),
        }
        if self._dd_trace_id:
            data["_dd_trace_id"] = self._dd_trace_id
        if self._dd_parent_id:
            data["_dd_parent_id"] = self._dd_parent_id
        return data

    @classmethod
    def from_stream(cls, fields: dict[str, str]) -> "Job":
        """Deserialise from a Redis Streams field-value dict."""
        return cls(
            job_id=fields["job_id"],
            job_type=fields["job_type"],
            published_at=fields["published_at"],
            attempt=int(fields.get("attempt", "0")),
            _dd_trace_id=fields.get("_dd_trace_id", ""),
            _dd_parent_id=fields.get("_dd_parent_id", ""),
        )

    def e2e_latency_ms(self) -> float:
        """
        Milliseconds from when the job was published to now.
        Used to measure end-to-end latency including queue wait time.
        """
        published = datetime.fromisoformat(self.published_at)
        now = datetime.now(timezone.utc)
        return (now - published).total_seconds() * 1000.0


def simulate_work(job: Job) -> bool:
    """
    Simulate 50 ms of CPU work.
    Returns True (success) ~95 % of the time and False (failure) ~5 % of the time.
    The randomness is seeded per call, not globally, so tests can patch random.random.
    """
    time.sleep(WORK_DURATION_S)
    return random.random() >= FAILURE_RATE
