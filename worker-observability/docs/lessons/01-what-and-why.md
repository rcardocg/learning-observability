# Lesson 01 — What and Why

## 1. Concept

**Observability** is the property of a system that lets you understand its internal state from its external outputs — logs, metrics, and traces — without having to modify or redeploy it. A system is observable when you can ask "why is it slow?" or "which jobs are failing?" and get a data-driven answer.

**A background worker** is a process that reads work from a queue, does something with it, and reports the result. It has no HTTP endpoint. The only way to know it is healthy is to watch what it emits.

## 2. Why it matters here

This project practises every layer of observability on the smallest possible working system: one producer, one worker, one queue. There are no load balancers, no service meshes, no databases — just the three moving parts that appear in every real job-processing pipeline. Getting the instrumentation right at this scale makes it easier to reason about it at any scale.

## 3. What we build

This lesson produces only the directory tree and planning documents. No runnable code is written here.

### File tree

```
worker-observability/
├── README.md                  prerequisites, run order, lesson index
├── Makefile                   up, down, producer, worker, test, failure-test, tf-*
├── docker-compose.yml         redis (always); datadog-agent (profile: datadog)
├── requirements.txt           pinned library versions
├── .env.example               variable names with placeholder values
├── .gitignore                 .env, terraform state, __pycache__
│
├── src/
│   ├── __init__.py
│   ├── config.py              all settings read from environment (one place)
│   ├── telemetry.py           only module that creates loggers, metrics, tracer
│   ├── queue.py               Redis Streams: publish, read, ack, dead-letter
│   ├── jobs.py                Job dataclass, simulate_work, failure simulation
│   ├── producer.py            entry point: builds jobs, publishes every 200 ms
│   └── worker.py              entry point: reads, processes, retries, dead-letters
│
├── tests/
│   ├── __init__.py
│   ├── test_jobs.py           unit tests (no Redis, no Datadog)
│   └── test_queue.py          integration tests (requires Redis)
│
├── terraform/
│   ├── main.tf                provider, 3 monitors, 1 dashboard
│   ├── variables.tf
│   ├── outputs.tf
│   └── terraform.tfvars.example
│
├── scripts/
│   └── failure_test.sh        stops worker, waits 2 min, restarts, prints timestamps
│
└── docs/
    ├── write-up.md            template for student reflection
    └── lessons/
        ├── 01-what-and-why.md         (this file)
        ├── 02-queue-and-producer.md
        ├── 03-worker-and-retries.md
        ├── 04-logs.md
        ├── 05-metrics.md
        ├── 06-traces.md
        ├── 07-monitors-and-dashboard.md
        ├── 08-terraform.md
        ├── 09-failure-test.md
        └── 10-teardown-and-tradeoffs.md
```

### Dependency graph (lessons build on each other)

```
01 plan
└── 02 queue + producer   ← Redis Streams, XADD
    └── 03 worker          ← XREADGROUP, PEL, dead-letter
        └── 04 logs        ← structured JSON, telemetry module
            └── 05 metrics ← DogStatsD counts/gauges/distributions
                └── 06 traces ← ddtrace spans, context propagation
                    └── 07 monitors & dashboard (design only)
                        └── 08 terraform (provision monitors)
                            └── 09 failure test (observe monitors fire)
                                └── 10 teardown & trade-offs
```

## 4. Implementation notes

### Why Redis Streams, not a Redis List?

A plain `RPUSH` / `BLPOP` list queue removes the message the moment the worker reads it. If the worker crashes after reading but before finishing, the job is gone — silent data loss. Redis Streams' consumer groups keep every message in a **Pending Entries List (PEL)** until the consumer explicitly acknowledges it with `XACK`. That pending list is inspectable (`XPENDING`), so "how many jobs are stuck?" becomes a query, not a guess.

### Why not RabbitMQ?

RabbitMQ has better protocol-level features for large-scale use, but it adds an extra service, a management UI, and a client library. Redis is already the most common dependency in small stacks. Using it for both caching and queueing reduces the operational surface for a learning project.

### Why is Datadog optional?

The core loop — publish → consume → retry → dead-letter — works without any external monitoring tool. Lessons 02–03 teach the data flow. Lessons 04–06 add instrumentation on top. Keeping Datadog optional means the first four lessons can run on any laptop, with no account required.

### Why one config module and one telemetry module?

This follows two principles the spec names explicitly:

- **DRY (Don't Repeat Yourself):** if `DD_AGENT_HOST` appears in four files, you have to change it in four places when you rename it. One `config.py` means one change.
- **Single-responsibility telemetry:** when something goes wrong with logging or metrics, you have one file to look at. No other module creates a logger or a DogStatsD client.

## 5. Check it

```bash
find worker-observability/ -type f | sort
```

Expected output: a sorted list of every file created so far. At lesson 01, only the docs and scaffolding exist — no `.py` files yet.

### Actual output recorded

```
worker-observability/docs/lessons/01-what-and-why.md
```

(The remaining files are created lesson by lesson.)

## 6. Common mistakes

**"I'll just add a helper module that also reads env vars."**
Every new place that calls `os.getenv()` is another place that can silently use the wrong default. Centralise in `config.py` before the project grows.

**"I'll skip the pending entry check and just re-enqueue on failure."**
Re-enqueueing writes a new message. If the worker crashes between the failed attempt and the re-enqueue, the message is lost. The PEL tracks it without any extra write.

**"Datadog doesn't work, so I'll skip metrics."**
Lessons 04–06 add metrics that print to the console before the agent is started. The habit of instrumenting — even when no backend is listening — is the lesson.

## 7. Say it out loud

Observability is not about dashboards; it is about being able to ask a question about a running system and get an answer from the data it already emits. A Redis Streams consumer group makes unacknowledged jobs visible in the Pending Entries List, which is what turns a silent crash into an inspectable backlog.

---

[← Lesson 00: The Test Suite](00-tests.md) · [→ Lesson 02: Queue and Producer](02-queue-and-producer.md)
