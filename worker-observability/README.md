# worker-observability

A self-contained local project for learning observability end to end: structured logs, metrics, distributed traces, Datadog monitors, and Terraform. Everything runs locally with no cloud deployment.

---

## Versions

| Component | Image / Library | Version |
|---|---|---|
| Redis | `docker.io/redis` | 7.2.4 |
| Datadog Agent | `docker.io/datadog/agent` | 7.57.1 |
| Python | — | 3.11+ (tested on 3.14) |
| redis-py | `redis` | 5.0.4 |
| Datadog DogStatsD | `datadog` | 0.49.1 |
| Datadog APM | `ddtrace` | 4.17.2 |
| pytest | `pytest` | 8.3.5 |
| Terraform | hashicorp/terraform | ≥ 1.7 |
| Datadog TF provider | DataDog/datadog | ~> 3.37 |

---

## Prerequisites

- Python 3.11+ with pip
- Docker or Podman (see [Container runtime note](#container-runtime-note) below)
- Terraform ≥ 1.7 (only for lessons 08–10)
- A Datadog account with API key and APP key (only for lessons 05–10 with agent)

---

## Install Python dependencies

```bash
cd worker-observability/

pip install redis==5.0.4 datadog==0.49.1 pytest==8.3.5
pip install --no-build-isolation ddtrace==4.17.2
# --no-build-isolation is required on Python 3.12+ because ddtrace's build
# script uses pkg_resources which was removed from the stdlib in Python 3.12.
```

---

## Container runtime note

The project uses `docker compose`. If you have Podman instead of Docker:

```bash
# Start the Podman socket (once per session):
podman system service --time=0 &

# Point docker compose at the Podman socket:
export DOCKER_HOST=unix:///run/user/$(id -u)/podman/podman.sock

# Then all make targets work normally.
```

Add the `export` line to your `.bashrc` or `.zshrc` to make it permanent.

---

## Setup

```bash
cp .env.example .env
# Open .env and fill in DD_API_KEY, DD_APP_KEY, and the TF_VAR_* duplicates.
# Leave everything else as defaults.
```

---

## Lesson index

Work through lessons in order. Each lesson file is in `docs/lessons/` and starts with a Concept section, ends with a Check, and must pass its check before you move on.

| # | File | Topic | Needs Docker | Needs DD account |
|---|---|---|---|---|
| 01 | 01-what-and-why.md | Plan and file tree | — | — |
| 02 | 02-queue-and-producer.md | Redis Streams, XADD, producer | ✓ (Redis) | — |
| 03 | 03-worker-and-retries.md | XREADGROUP, PEL, dead-letter | ✓ (Redis) | — |
| 04 | 04-logs.md | Structured JSON logging | ✓ (Redis) | — |
| 05 | 05-metrics.md | count/gauge/distribution, low-cardinality tags | ✓ (Redis) | optional |
| 06 | 06-traces.md | ddtrace spans, context propagation | ✓ (Redis) | optional |
| 07 | 07-monitors-and-dashboard.md | Monitor design (no code) | — | — |
| 08 | 08-terraform.md | Terraform provider, plan, apply | — | ✓ |
| 09 | 09-failure-test.md | Stop worker, observe monitors fire | ✓ (Redis) | ✓ |
| 10 | 10-teardown-and-tradeoffs.md | Clean teardown, trade-offs | ✓ (Redis) | ✓ |

---

## Run order (quick start for lessons 02–06)

```bash
# Terminal 1 — start Redis:
make up

# Terminal 2 — produce jobs:
make producer
# Output: one JSON line per job every 200 ms

# Terminal 3 — consume jobs:
make worker
# Output: one JSON line per job event (processed / failed / dead_lettered)

# Check queue depths at any time:
make queue-status

# Run unit tests (no Redis needed):
make test
```

---

## Run with Datadog (lessons 05–10)

```bash
source .env

# Start Redis AND Datadog Agent:
make up-dd

# Run with agent enabled:
USE_DATADOG=true make producer
USE_DATADOG=true make worker
```

---

## Makefile targets

| Target | What it does |
|---|---|
| `make up` | Start Redis container |
| `make up-dd` | Start Redis + Datadog Agent |
| `make down` | Stop all containers |
| `make producer` | Run the producer (Ctrl-C to stop) |
| `make worker` | Run the worker (Ctrl-C to stop) |
| `make test` | Run all tests (unit + integration if Redis is up) |
| `make queue-status` | Print queue depths from Redis |
| `make failure-test` | Run the failure test script |
| `make tf-init` | Download Terraform providers |
| `make tf-plan` | Preview Datadog resource changes |
| `make tf-apply` | Create monitors and dashboard in Datadog |
| `make tf-destroy` | Delete monitors and dashboard from Datadog |

---

## File structure

```
worker-observability/
├── README.md
├── Makefile
├── docker-compose.yml     redis (always); datadog-agent (--profile datadog)
├── requirements.txt
├── .env.example
├── .gitignore
│
├── src/
│   ├── config.py          all env vars in one place
│   ├── telemetry.py       only module that creates loggers, metrics clients, tracer
│   ├── queue.py           Redis Streams: publish, read, ack, dead-letter
│   ├── jobs.py            Job dataclass, simulate_work, failure simulation
│   ├── producer.py        entry point: publishes every 200 ms
│   └── worker.py          entry point: reads, processes, retries, dead-letters
│
├── tests/
│   ├── test_jobs.py       unit tests (no Redis)
│   └── test_queue.py      integration tests (requires Redis)
│
├── terraform/
│   ├── main.tf            provider, 3 monitors, 1 dashboard
│   ├── variables.tf
│   ├── outputs.tf
│   └── terraform.tfvars.example
│
├── scripts/
│   └── failure_test.sh
│
└── docs/
    ├── write-up.md        fill in yourself after completing all lessons
    └── lessons/
        ├── 01-what-and-why.md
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

---

## Teardown

```bash
# Destroy Datadog resources (requires credentials):
set -a && source .env && set +a
make tf-destroy

# Stop containers:
make down
```
