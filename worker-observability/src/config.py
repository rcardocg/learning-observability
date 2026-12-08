"""
config.py — the single place that reads environment variables.

Rule: no other module in src/ calls os.getenv() directly.
Every setting has a sensible default so the project runs locally without a .env file.
"""
import os

# Redis
REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
REDIS_STREAM: str = os.getenv("REDIS_STREAM", "jobs")
REDIS_GROUP: str = os.getenv("REDIS_GROUP", "workers")
REDIS_CONSUMER: str = os.getenv("REDIS_CONSUMER", "worker-1")
REDIS_DLQ: str = os.getenv("REDIS_DLQ", "jobs:dlq")
MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "3"))

# Datadog / telemetry (optional — project runs without the agent)
DD_AGENT_HOST: str = os.getenv("DD_AGENT_HOST", "localhost")
DD_DOGSTATSD_PORT: int = int(os.getenv("DD_DOGSTATSD_PORT", "8125"))
DD_TRACE_AGENT_URL: str = os.getenv("DD_TRACE_AGENT_URL", "http://localhost:8126")
DD_SERVICE: str = os.getenv("DD_SERVICE", "worker-obs")
DD_ENV: str = os.getenv("DD_ENV", "local")
