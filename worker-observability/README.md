# worker-observability

A self-contained local project for learning observability end to end.
No HTTP server. No Kubernetes. No cloud deployment.

One producer publishes synthetic jobs to a **Redis Stream** every 200 ms.
One worker reads them with a **consumer group**, processes each in ~50 ms
(5% fail at random), retries failures up to 3 times via the **Pending Entries
List**, and dead-letters anything that exhausts retries. Every event is emitted
as a **structured JSON log line**. When the Datadog Agent is running, counts,
gauges, and distributions flow to **DogStatsD** and spans flow to **APM**.
Three **Terraform-managed monitors** watch queue lag, dead-letter depth, and
end-to-end latency p95.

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

| Tool | Required for |
|---|---|
| Python 3.11+ | everything |
| Docker **or** Podman | lessons 02–10 (Redis container) |
| Terraform ≥ 1.7 | lessons 08–10 |
| Datadog account (API key + APP key) | lessons 05–10 with agent |

---

## Install

```bash
cd worker-observability/

pip install redis==5.0.4 datadog==0.49.1 pytest==8.3.5
pip install --no-build-isolation ddtrace==4.17.2
```

> **Why `--no-build-isolation`?** ddtrace's build script uses `pkg_resources`,
> which was removed from the Python standard library in 3.12. The flag tells pip
> to build the wheel in the current environment (where `setuptools` is present)
> rather than a clean isolated one. This is safe and only affects the build step.

---

## Container runtime

The project uses `docker compose`. If your machine has **Podman** instead of
Docker, start the Podman socket once per session and point Compose at it:

```bash
podman system service --time=0 &
export DOCKER_HOST=unix:///run/user/$(id -u)/podman/podman.sock
```

Add the `export` line to `~/.bashrc` or `~/.zshrc` to avoid repeating it.
After that, all `make` targets work without change.

If you are using **system Docker** but are not in the `docker` group:
```bash
sudo usermod -aG docker $USER   # then log out and back in
```

---

## First run (lessons 02–06, no Datadog account needed)

```bash
# 1. Copy and review credentials file (defaults work for local Redis):
cp .env.example .env

# 2. Start Redis:
make up

# 3. Terminal A — publish jobs:
make producer
# → one JSON line per job every 200 ms, e.g.:
# {"event":"job_published","job_id":"a3f9...","job_type":"stock_entry","msg_id":"1718...-0",...}

# 4. Terminal B — consume jobs:
make worker
# → one JSON line per event, e.g.:
# {"event":"job_processed","job_id":"a3f9...","status":"success","duration_ms":51.2,...}
# {"event":"job_failed","job_id":"d4e5...","status":"failed","attempt":1,"will_retry":true,...}
# {"event":"job_dead_lettered","job_id":"f6a7...","deliveries":4,...}
# {"event":"metric","metric_type":"gauge","metric_name":"queue.lag","metric_value":0,...}

# 5. Inspect queue depths:
make queue-status

# 6. Unit tests (no Redis needed — run any time):
python -m pytest tests/test_jobs.py -v     # 15 tests, ~20 s

# 7. Integration tests (Redis must be up):
python -m pytest tests/test_queue.py -v    # 11 tests, ~2 s
```

---

## Run with the Datadog Agent (lessons 05–10)

Requires `DD_API_KEY` and `DD_APP_KEY` in `.env`.

```bash
# Load credentials into the shell:
set -a && source .env && set +a

# Start Redis + Datadog Agent:
make up-dd

# Run with DogStatsD + APM enabled:
USE_DATADOG=true make producer
USE_DATADOG=true make worker
```

With `USE_DATADOG=true`, metrics are sent to DogStatsD **and** logged as JSON
(so you see them in both places). Without it, metrics appear only in the JSON
log stream — no agent required.

---

## Terraform (lessons 08–10)

Creates 3 monitors and 1 dashboard in your Datadog account.

```bash
# Credentials must be in the shell (see above):
set -a && source .env && set +a

make tf-init     # download the Datadog provider (~10 s, once)
make tf-plan     # preview what will be created (safe, no changes)
make tf-apply    # create monitors + dashboard

# Outputs include the dashboard URL:
# dashboard_url = "https://app.datadoghq.com/dashboard/abc-123-xyz"
```

Copy `terraform/terraform.tfvars.example` to `terraform/terraform.tfvars`
(gitignored) if you prefer that over environment variables.

---

## Failure test (lesson 09)

```bash
# With producer and worker running in background:
USE_DATADOG=true python -m src.producer &
USE_DATADOG=true python -m src.worker &
WORKER_PID=$!

# Run the test — stops the worker, waits 2 min, restarts it, records timestamps:
bash scripts/failure_test.sh $WORKER_PID
```

Expected behaviour:
- Queue lag crosses 50 within ~10 s of worker stopping
- "Queue lag high" monitor fires ~5 min after that
- Lag drains in ~30 s once the worker restarts
- Monitor recovers ~5 min after recovery

---

## Makefile targets

| Target | What it does |
|---|---|
| `make up` | Start Redis only |
| `make up-dd` | Start Redis + Datadog Agent (`--profile datadog`) |
| `make down` | Stop all containers |
| `make producer` | Run the producer (Ctrl-C to stop) |
| `make worker` | Run the worker (Ctrl-C to stop) |
| `make test` | Run unit tests; also runs integration tests if Redis is up |
| `make queue-status` | Show stream lengths and consumer group info from Redis |
| `make failure-test` | Run `scripts/failure_test.sh` |
| `make tf-init` | Download Terraform providers |
| `make tf-plan` | Preview Datadog resource changes (dry run) |
| `make tf-apply` | Create monitors and dashboard in Datadog |
| `make tf-destroy` | Delete monitors and dashboard from Datadog |

---

## Lesson index

Each lesson file is in `docs/lessons/`. Read the **Concept** and **Why it
matters** sections before writing any code. Run the **Check** before moving on.

| # | File | Topic | Redis | DD account |
|---|---|---|---|---|
| 01 | `01-what-and-why.md` | Plan, file tree, design decisions | — | — |
| 02 | `02-queue-and-producer.md` | Redis Streams, XADD, consumer groups | ✓ | — |
| 03 | `03-worker-and-retries.md` | XREADGROUP, PEL, delivery_count, dead-letter | ✓ | — |
| 04 | `04-logs.md` | Structured JSON logs, `telemetry.py` | ✓ | — |
| 05 | `05-metrics.md` | count/gauge/distribution, low-cardinality tags | ✓ | optional |
| 06 | `06-traces.md` | ddtrace spans, HTTPPropagator, context in stream | ✓ | optional |
| 07 | `07-monitors-and-dashboard.md` | Monitor design and thresholds (no code) | — | — |
| 08 | `08-terraform.md` | Provider, resources, state, plan before apply | — | ✓ |
| 09 | `09-failure-test.md` | Stop worker, observe monitors fire and recover | ✓ | ✓ |
| 10 | `10-teardown-and-tradeoffs.md` | Teardown, five trade-offs recorded | ✓ | ✓ |

---

## File structure

```
worker-observability/
├── README.md
├── Makefile
├── docker-compose.yml          redis (always); datadog-agent (profile: datadog)
├── requirements.txt
├── .env.example
├── .gitignore
│
├── src/
│   ├── config.py               ALL env vars — no other file calls os.getenv()
│   ├── telemetry.py            ONLY module that creates loggers, metrics, tracer
│   ├── queue.py                Redis Streams wrapper (publish/read/ack/dead-letter)
│   ├── jobs.py                 Job dataclass, simulate_work, failure simulation
│   ├── producer.py             entry point: publishes every 200 ms
│   └── worker.py               entry point: reads, retries, dead-letters
│
├── tests/
│   ├── test_jobs.py            15 unit tests — no Redis, no Datadog
│   └── test_queue.py           11 integration tests — requires Redis
│
├── terraform/
│   ├── main.tf                 provider + 3 monitors + 1 dashboard
│   ├── variables.tf
│   ├── outputs.tf
│   └── terraform.tfvars.example
│
├── scripts/
│   └── failure_test.sh
│
└── docs/
    ├── write-up.md             fill in yourself after all lessons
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
# 1. Stop producer and worker (Ctrl-C, or kill by PID).

# 2. Destroy Datadog resources (monitors + dashboard):
set -a && source .env && set +a
make tf-destroy

# 3. Stop containers:
make down
```
