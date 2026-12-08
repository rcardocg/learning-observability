# Learning Observability

2026-12-04 · Ricardo · updated 2026-12-07

---

## What's in this repo

| Directory | Status | Description |
|---|---|---|
| [`worker-observability/`](worker-observability/README.md) | **Built — start here** | Background worker with Redis Streams, structured logs, DogStatsD metrics, ddtrace APM, and Terraform-managed monitors. 10 guided lessons. |

The planning material below (HTTP service track, event-driven track, AWS deployment) is the original spec. `worker-observability/` is the implemented version of the event-driven track, rebuilt from scratch with a full lesson structure.

---

## Quick start

```bash
cd worker-observability/

# Install dependencies:
pip install redis==5.0.4 datadog==0.49.1 pytest==8.3.5
pip install --no-build-isolation ddtrace==4.17.2

# Start Redis (Docker or Podman):
make up                         # docker compose up -d

# Two terminals:
make producer                   # publishes jobs every 200 ms
make worker                     # consumes, retries, dead-letters

# Unit tests (no Redis needed):
python -m pytest tests/test_jobs.py -v
```

See [`worker-observability/README.md`](worker-observability/README.md) for the full run guide, lesson index, Terraform setup, and teardown steps.

---

## Original plan

The sections below are the original weekend project spec. They describe the HTTP service track (steps 1–10) and the event-driven extension. The `worker-observability/` directory implements the event-driven track with a more structured approach.

---

## Index

- [Goal](#goal)
- [Event-driven version](#event-driven-version)
  - [Architecture](#architecture)
  - [Event build steps](#event-build-steps)
  - [Event checkpoints](#event-checkpoints)
  - [Verify before you start](#verify-before-you-start)
- [Teardown](#teardown-required)
- [Setup](#setup)
- [Primer: the parts you will use](#primer-the-parts-you-will-use)
  - [Datadog](#datadog)
  - [Terraform](#terraform)
- [Build steps](#build-steps)
- [Step-by-step detail](#step-by-step-detail)
- [AWS deployment track](#aws-deployment-track-optional-after-local-checkpoints)
- [Checkpoints and success metrics](#checkpoints-and-success-metrics)
- [Concepts you will apply](#concepts-you-will-apply)
- [Resources](#resources)
- [Weekend schedule and interview talking points](#weekend-schedule-and-interview-talking-points)
- [Challenge yourself](#challenge-yourself-optional)

## Goal

Build a small HTTP service, instrument it with metrics, logs, and traces, build a dashboard, and create an alert. Then manage that alert in Terraform. By Monday night you should be able to explain every step and why you made each choice.

Deliverables:

1. A running service that emits metrics, structured logs, and traces.
2. A dashboard showing request rate, error rate, and p95 and p99 latency.
3. A monitor that alerts when error rate or p95 latency crosses a threshold.
4. The monitor defined in Terraform, applied successfully.
5. A one-page write-up of what you built and why you chose those thresholds.

## Event-driven version

This is an event-driven project. Add an event flow next to the HTTP service. Keep the HTTP service from steps 1 to 10 as a control, and compare its latency with the event path in your write-up.

### Architecture

- A **producer** publishes a `checkout.requested` event to a topic such as `shop/orders/checkout/v1`.
- The **broker** routes the event to a queue.
- A **consumer** reads from the queue, processes the event, and acknowledges it.
- Messages that keep failing go to a **dead-letter queue (DLQ)** after a set number of redeliveries.

### Event build steps

1. **Start a broker (about 30 minutes).** Run a message broker locally in Docker, or use a hosted trial. Check its connection, storage, and throughput limits before you build anything.
2. **Write the event contract (about 30 minutes).** Write an AsyncAPI spec for `checkout.requested`. Include the fields `order_id`, `amount`, `published_at`, and `trace_id`. Put the version in the topic name.
3. **Build the producer (about 45 minutes).** Publish one event every 200 ms. Set `published_at` in the payload and the trace context in the message headers.
4. **Build the consumer (about 45 minutes).** Read from the queue. Make 10% of messages fail at random. Acknowledge successful messages, and let failed messages be redelivered.
5. **Configure the DLQ (about 20 minutes).** Move a message to the DLQ after 3 failed deliveries.
6. **Add event metrics (about 45 minutes).** Track publish rate, consume rate, queue depth, consumer lag, redelivery count, DLQ depth, and end-to-end latency. Calculate end-to-end latency as consume time minus `published_at`.
7. **Send metrics to Datadog (about 30 minutes).** Use DogStatsD from the consumer and producer. Check first whether Datadog has an integration for the broker. If not, read the broker's management API and forward the values yourself.
8. **Propagate trace context (about 45 minutes).** Put the trace ID in the message headers, so one trace covers the producer, the broker, and the consumer.
9. **Build the event dashboard (about 30 minutes).** Show queue depth, throughput, end-to-end latency p95, and DLQ count.
10. **Create event monitors and define them in Terraform (about 60 minutes).** Alert when queue depth grows above a threshold for 5 minutes, when any message reaches the DLQ, and when end-to-end latency p95 goes above a threshold.
11. **Test the failure (about 20 minutes).** Stop the consumer for 2 minutes. Watch queue depth grow, then restart it and watch it recover. Record both times in your write-up.

### Event checkpoints

- [ ] The producer publishes and the consumer receives and acknowledges
- [ ] Forced failures reach the DLQ after 3 redeliveries
- [ ] Queue depth and consumer lag appear on the dashboard
- [ ] One trace covers the producer, the broker, and the consumer
- [ ] The monitor fires when the consumer is stopped and recovers after restart

### Verify before you start

- Which broker you will run, and its connection and storage limits.
- Whether Datadog has an integration for that broker, or whether you must export its metrics yourself.
- Which client library fits your language.

## Teardown (required)

AWS bills for every running resource, even when nothing is receiving traffic. Stopping the app is not enough. Finish this section before your credits expire, and before you consider the project done.

1. Stop the load generator and any local app.
2. From the `terraform` folder, run `terraform plan -destroy` and read the list. Then run `terraform destroy` and type `yes`.
3. In the AWS console, check ECS (clusters and services), ECR (repositories), and CloudWatch (log groups). Delete anything tagged for this project that Terraform did not remove. If Terraform did not remove the image repository, run `aws ecr delete-repository --repository-name obs-checkout --force`.
4. Check the AWS Billing dashboard the next day. Confirm that no new charges appear for ECS, ECR, or data transfer.
5. Rotate your Datadog API key and AWS access keys if you pasted them into a shared machine, a chat, or a screenshot.

Do not leave the project running overnight unless your $5 budget alert is set and you have checked it.

- [ ] Load generator stopped
- [ ] `terraform destroy` finished with no errors
- [ ] ECS, ECR, and CloudWatch checked in the console
- [ ] Billing checked the next day
- [ ] Keys rotated if they were exposed

## Setup

Install these before you start. Each item takes a few minutes.

- [ ] Python 3.11+ or Go 1.21+, whichever you know best
- [ ] Docker Desktop or Docker Engine, to run the service and a load generator
- [ ] Git, with a new empty repository for this project
- [ ] Terraform CLI 1.5+ (the install page is linked in Resources)
- [ ] A free Datadog trial account, at datadoghq.com. Create it on Saturday morning, because trial setup takes time
- [ ] An AWS, Azure, or GCP free account, only if you want Terraform to create real cloud resources. You can skip this and use the Datadog provider alone, which only needs your API key and app key
- [ ] A Datadog API key and application key, stored in environment variables, never in the repository

Suggested repository layout:

```
obs-project/
  app/          the service and its instrumentation
  loadgen/      a script that sends traffic
  terraform/    monitors and dashboards as code
  docs/         your write-up
```

## Primer: the parts you will use

Read this before the build steps. Every term here appears in a step.

### Datadog

- **Agent.** A program that runs on your machine or in a container. It collects host and container data, reads logs, and forwards everything to Datadog. Your app sends data to the Agent, not directly to the Datadog website.
- **DogStatsD.** The part of the Agent that listens for custom metrics your app sends over UDP on port 8125. Your app uses a client library to send them.
- **APM (tracing).** The Agent also listens for traces on TCP port 8126. A library in your app creates spans. A **span** is one timed operation, such as one HTTP request or one database call. A **trace** is a group of spans that share an ID, so you can see the full path of one request.
- **Metric types.** A **count** adds up events, such as requests. A **gauge** is the latest value, such as memory in use. A **histogram** is calculated on each host, so it cannot give a correct p95 across several instances. A **distribution** is calculated across all hosts, so use it for latency.
- **Tags.** Key-value labels such as `route:/checkout` or `status:500`. Datadog groups and filters data by tags.
- **Cardinality.** Each unique combination of tag values creates a separate time series, and each series has a cost. Never tag metrics with user IDs or request IDs. Put those in logs or traces.
- **Logs.** Lines your app writes. JSON logs are parsed automatically, so each field becomes searchable.
- **Monitor.** A query, a threshold, and a notification. Datadog evaluates the query over a window, such as the last 5 minutes, and enters the Alert state when the threshold is crossed.
- **Dashboard.** A page of widgets. Each widget runs one or more queries. A timeseries widget shows values over time, and a query value widget shows one number.
- **Query syntax.** Example: `sum:app.request.count{route:/checkout,status:500}.as_count()`. Read it as: sum the `app.request.count` metric, keep only points tagged `route:/checkout` and `status:500`, and count them. Build queries in the UI's query editor first, then copy them.

### Terraform

- **HCL.** HashiCorp Configuration Language. Files end in `.tf`. Each block describes something you want to exist.
- **Provider.** A plugin that talks to one API, such as AWS or Datadog. You declare it in a `required_providers` block, and `terraform init` downloads it.
- **Resource.** One object you manage, such as a monitor. The syntax is `resource "<type>" "<local name>" { ... }`. The local name is only used inside your Terraform code.
- **State.** A file, `terraform.tfstate`, that maps each resource in your code to the real object in Datadog. Never commit it to git, because it can contain sensitive values.
- **Plan.** `terraform plan` shows what would be created, changed, or destroyed, without changing anything. Always read the plan before you apply.
- **Apply.** `terraform apply` makes the changes. It asks for confirmation first.
- **Drift.** A difference between state and reality, usually caused by someone editing a monitor in the UI. The next plan shows it as a change to undo.

The Datadog provider reads your keys from the environment: `DD_API_KEY` for the API key and `DD_APP_KEY` for the application key. Set both in your terminal before you run Terraform.

## Build steps

Do these in order. Stop after each step and make sure it works before continuing.

1. **Build the service (about 45 minutes).** Create two endpoints: `/fast`, which returns immediately, and `/checkout`, which sleeps for a random 0 to 2 seconds and returns HTTP 500 about 10% of the time. Run it locally and call both with `curl`.
2. **Add structured logs (about 20 minutes).** Log one JSON line per request with method, path, status, duration in milliseconds, and a request ID. Check that you can filter by status in the output.
3. **Add metrics (about 45 minutes).** Expose a request counter and a latency distribution, labeled by route and status code. Use the Datadog DogStatsD client, or OpenTelemetry with an exporter to the Datadog Agent. Pick one and note why in your write-up.
4. **Add tracing (about 45 minutes).** Turn on tracing so each request produces a span. Confirm that a request shows its duration and any error in the trace view.
5. **Run the Datadog Agent (about 30 minutes).** Start the Agent in Docker with your API key. Confirm that host and container data appear in the Datadog UI.
6. **Generate traffic (about 20 minutes).** Write a loop that sends about 5 requests per second to both endpoints for 15 minutes. Watch the error rate and latency change.
7. **Build a dashboard (about 45 minutes).** Add panels for request rate, error rate, p95 and p99 latency, and a breakdown by route. Keep the dashboard to one screen.
8. **Create a monitor (about 30 minutes).** Alert when the error rate on `/checkout` stays above 5% for 5 minutes, and separately when p95 latency is above 1.5 seconds. Pick the thresholds from what you saw in step 6, and write down why.
9. **Define the monitor in Terraform (about 60 minutes).** Use the Datadog provider to create the same monitor as code. Run `terraform init`, `terraform plan`, and `terraform apply`. Then change the threshold in code, run `plan` again, and read what it proposes before applying.
10. **Test the alert (about 20 minutes).** Raise the failure rate, wait for the alert to fire, then lower it and confirm it recovers. Record the times in your write-up.

## Step-by-step detail

Use this section with the build steps above. Each part gives the command or code, and what you should see when it works.

### Step 1: build the service

Install Flask with `pip install flask`. Create `app/main.py`. This is a starting version; step 3 replaces it.

```python
import random
import time

from flask import Flask

app = Flask(__name__)


@app.get('/fast')
def fast():
    return {'ok': True}


@app.get('/checkout')
def checkout():
    time.sleep(random.uniform(0, 2))
    if random.random() < 0.10:
        return {'error': 'payment failed'}, 500
    return {'ok': True}
```

Run it from the `app` folder with `flask --app main run --port 8080`. Then test it in a second terminal:

- `curl localhost:8080/fast` should print `{"ok":true}` right away.
- Run `curl localhost:8080/checkout` 20 times. Some calls should take up to 2 seconds, and about 2 of them should return a 500.

### Step 2: structured logs

The final `app/main.py` in step 3 includes the logging. Each request writes one JSON line with the request ID, route, status, and duration. Run one request, then check the terminal: you should see one line that starts with `{`.

### Step 3: metrics

Install the client with `pip install datadog`. Replace `app/main.py` with this version. It adds logs, metrics, and a configurable failure rate. The `FAIL_RATE` variable lets you raise failures in step 10 without editing code.

```python
import json
import logging
import os
import random
import time
import uuid

from datadog import initialize, statsd
from flask import Flask, g, request

initialize(statsd_host=os.getenv('DD_AGENT_HOST', '127.0.0.1'), statsd_port=8125)

app = Flask(__name__)
FAIL_RATE = float(os.getenv('FAIL_RATE', '0.10'))
log = logging.getLogger('app')
logging.basicConfig(level=logging.INFO, format='%(message)s')


@app.before_request
def start_timer():
    g.request_id = str(uuid.uuid4())
    g.start = time.time()


@app.after_request
def record(response):
    duration_ms = (time.time() - g.start) * 1000
    route = request.path
    status = response.status_code
    log.info(json.dumps({
        'request_id': g.request_id,
        'method': request.method,
        'route': route,
        'status': status,
        'duration_ms': round(duration_ms, 1),
    }))
    statsd.increment('app.request.count', tags=[f'route:{route}', f'status:{status}'])
    statsd.distribution('app.request.duration', duration_ms, tags=[f'route:{route}'])
    return response


@app.get('/fast')
def fast():
    return {'ok': True}


@app.get('/checkout')
def checkout():
    time.sleep(random.uniform(0, 2))
    if random.random() < FAIL_RATE:
        return {'error': 'payment failed'}, 500
    return {'ok': True}
```

Why a distribution for latency: the Agent can only calculate p95 correctly across all instances if it receives raw values, and distributions do that.

Check it: run `FAIL_RATE=0.10 flask --app main run --port 8080`, send a few requests, then search for `app.request.count` in Metrics Explorer. It can take a minute or two to appear.

### Step 4: tracing

Install with `pip install ddtrace`. Stop the app and start it through `ddtrace-run`, which adds tracing without code changes:

```bash
DD_SERVICE=checkout-service DD_ENV=dev DD_AGENT_HOST=127.0.0.1 \
  ddtrace-run flask --app main run --port 8080
```

Send a few requests, then open APM and filter by `service:checkout-service`. Open a failed `/checkout` trace and find the error span and its duration.

### Step 5: run the Agent

Set your key with `export DD_API_KEY=your-key`, then start the Agent:

```bash
docker run -d --name dd-agent \
  -e DD_API_KEY=$DD_API_KEY \
  -e DD_SITE=datadoghq.com \
  -e DD_APM_ENABLED=true \
  -e DD_DOGSTATSD_NON_LOCAL_TRAFFIC=true \
  -e DD_LOGS_ENABLED=true \
  -p 8126:8126/tcp -p 8125:8125/udp \
  gcr.io/datadoghq/agent:7
```

For container and host metrics, the Agent needs extra volume mounts. Copy the complete command from the Agent install page in your trial account, because the exact mounts change over time. Check that `DD_SITE` matches your account's site. Within 5 minutes, your host should appear in Infrastructure.

### Step 6: generate traffic

Create `loadgen/loadgen.sh`:

```bash
#!/usr/bin/env bash
# Sends requests to both endpoints until stopped.
while true; do
  curl -s -o /dev/null localhost:8080/fast
  curl -s -o /dev/null localhost:8080/checkout
  sleep 0.2
done
```

Run it for 15 minutes with `timeout 900 bash loadgen/loadgen.sh`. The request rate depends on your machine, so check it in the dashboard rather than assuming a number.

### Step 7: dashboard

In Datadog, go to Dashboards, then New Dashboard. Add these widgets:

- **Request rate:** timeseries with `sum:app.request.count{route:/checkout}.as_count()`.
- **Error rate:** timeseries with two queries and a formula. Query `a` is `sum:app.request.count{route:/checkout,status:500}.as_count()`. Query `b` is `sum:app.request.count{route:/checkout}.as_count()`. The formula is `a / b`.
- **Latency:** timeseries with `p95:app.request.duration{route:/checkout}` and a second query for `p99`.

Keep it to one screen, with a title on each widget.

### Step 8: monitors

In Datadog, go to Monitors, then New Monitor, then Metric.

- **Error rate monitor:** use the same two queries and formula as the error rate widget. Set the alert threshold above `0.05`, with an evaluation window of the last 5 minutes.
- **Latency monitor:** use `p95:app.request.duration{route:/checkout}` and set the alert threshold above `1500`, which is 1.5 seconds in milliseconds.

In the message box, write what the on-call person should do first. For example: check the dashboard, then open the traces for `/checkout`.

### Step 9: define the monitor in Terraform

Create `terraform/main.tf`. This version uses a simpler query, an error count instead of a ratio, to keep the example short. Match it to your UI monitor if you prefer.

```hcl
terraform {
  required_providers {
    datadog = {
      source = "DataDog/datadog"
      # Pin the version shown as current in the Terraform Registry.
    }
  }
}

provider "datadog" {}

resource "datadog_monitor" "checkout_errors" {
  name    = "Checkout errors high"
  type    = "metric alert"
  message = "Checkout is returning many 500s. Check the dashboard and the /checkout traces."
  query   = "sum(last_5m):sum:app.request.count{route:/checkout,status:500}.as_count() > 10"

  monitor_thresholds {
    critical = 10
  }
}
```

From the `terraform` folder, run `terraform init`, then `terraform plan`. You should see `Plan: 1 to add, 0 to change, 0 to destroy.` Run `terraform apply` and approve it. Then change `critical` to `20`, run `plan` again, and you should see `1 to change`. Read the plan before every apply.

### Step 10: test the alert

Stop the app, then restart it with a high failure rate: `FAIL_RATE=1.0 flask --app main run --port 8080`. Keep the load generator running. Wait for the monitor to enter the Alert state, then restart the app with the default rate and wait for it to recover. Write both times in your write-up.

## AWS deployment track (optional, after local checkpoints)

Use this track after checkpoints 1 to 4 pass on your machine. Keep the local version as a fallback in case the deployment takes too long.

### Setup additions

- [ ] AWS CLI v2 installed, and configured with `aws configure` using the access keys from your AWS credit account
- [ ] AWS Budgets alert set to $5 per month, with an email notification
- [ ] Keys stored in an environment variable or in AWS Secrets Manager, never in the repository

### Cost rules

- Do not create a NAT gateway. Use a public subnet and a public IP.
- Do not create an Application Load Balancer. Call the task's public IP directly.
- Set the ECS service's desired count to 0 when you are not testing. A running service keeps billing.

### Deployment steps

1. **Create the image repository (about 15 minutes).** Run `aws ecr create-repository --repository-name obs-checkout`. Log in with `aws ecr get-login-password`, then build and push the image from the `app` folder. Check that the image appears in the ECR console.
2. **Define the task (about 45 minutes).** Create an ECS cluster and a Fargate task definition with 0.5 vCPU and 1 GB of memory. The task has two containers. The first is `app`, which runs your Flask image on port 8080. The second is `datadog-agent`, which uses the image `gcr.io/datadoghq/agent:7`. Both containers share the task's network, so set `DD_AGENT_HOST=127.0.0.1` in the app container.
3. **Set the Agent's configuration.** In the Agent container, set `DD_SITE`, `DD_APM_ENABLED=true`, `DD_DOGSTATSD_NON_LOCAL_TRAFFIC=true`, and `DD_API_KEY`. Pass the API key from your environment at deploy time, never write it into the task file you commit.
4. **Run the service (about 20 minutes).** Create an ECS service with desired count 1, in a public subnet, with a public IP assigned. Find the public IP in the ECS task details.
5. **Test the public endpoint.** Run `curl http://<public-ip>:8080/fast`. Then change the load generator to use a `BASE` variable, and run `BASE=http://<public-ip>:8080 timeout 900 bash loadgen/loadgen.sh`.
6. **Move the monitor and dashboard into Terraform (about 60 minutes).** Add the `aws` provider and the ECR and ECS resources to `terraform/main.tf`. Keep the Datadog monitor from step 9. Run `plan` before every `apply`.
7. **Test the alert on AWS.** Update the task's `FAIL_RATE` environment variable to `1.0`, deploy the new task revision, and wait for the monitor to fire. Set it back to `0.10` and confirm recovery.
8. **Tear down.** Follow the Teardown section above.

### AWS checkpoints

- [ ] The public IP returns a 200 from `/fast`
- [ ] Datadog shows the Fargate task's host and container data
- [ ] Traces from `/checkout` appear in APM under the service name
- [ ] The monitor fires after you raise `FAIL_RATE`, and recovers after you lower it
- [ ] `terraform destroy` has run, and the console shows no running resources

## Checkpoints and success metrics

Each checkpoint has a pass test you can run. Do not move on until the test passes.

| Checkpoint | Done when | After step |
| --- | --- | --- |
| 1. Service runs | `curl` to `/fast` returns 200, and 20 calls to `/checkout` return a mix of 200 and 500 | 1 |
| 2. Logs are queryable | Every log line is valid JSON with request ID, route, status, and duration, and you can count 500s with one command | 2 |
| 3. Metrics exist | The request counter and latency distribution appear in Datadog, tagged by route and status | 3 |
| 4. Traces exist | A failed `/checkout` request shows an error span with a duration | 4 |
| 5. Agent reports | Host or container data is visible in Datadog within 5 minutes of starting the Agent | 5 |
| 6. Traffic shows a pattern | After 15 minutes, `/checkout` error rate is about 10% and p95 is above 1 second | 6 |
| 7. Dashboard reads fast | Someone who has not seen it can say which route is failing within 30 seconds | 7 |
| 8. Alert fires correctly | The monitor enters the alert state when you raise failures, and stays quiet during normal traffic | 8 |
| 9. Terraform matches reality | `terraform plan` shows no changes right after `apply` | 9 |
| 10. Recovery is recorded | Your write-up has the alert trigger time and the recovery time | 10 |

Whole-project success metrics:

- **Coverage:** both endpoints emit all three pillars: metrics, logs, and traces.
- **Alert quality:** the alert fires within 5 minutes of a sustained error increase, and stays quiet through 15 minutes of normal traffic.
- **Reproducibility:** your README lists the exact commands, and someone else could run them and get the same dashboard and monitor.
- **Explanation:** you can justify each threshold and time window in two sentences.

## Concepts you will apply

Each concept below is learned by doing the build step listed next to it.

| Concept | What it means | Where you apply it |
| --- | --- | --- |
| Three pillars | Metrics show trends, logs show events, traces show one request's path | Steps 2, 3, 4 |
| Structured logs | Logs as JSON fields so they can be filtered and counted | Step 2 |
| Metric types | Counters only go up, gauges go up and down, histograms record distributions | Step 3 |
| Tags and cardinality | Labels like route and status; too many unique values make metrics expensive | Steps 3, 7 |
| Percentiles | p95 and p99 show the slow experience that averages hide | Steps 6, 7 |
| Golden signals | Latency, traffic, errors, saturation | Step 7 |
| Distributed tracing | Spans and parent-child relationships across services | Step 4 |
| Agents | Software on a host that ships telemetry to the backend | Step 5 |
| Monitors and thresholds | Turning a condition into an alert, and choosing its window and threshold | Steps 8, 10 |
| SLOs and error budgets | A target like 99.5% good requests over 30 days, and how much failure is allowed | Write-up |
| Infrastructure as code | Declared resources, state, plan before apply, drift | Step 9 |
| Sampling and retention | Keeping only some traces or logs to control cost and storage | Write-up (discuss, do not build) |
| Pub/sub and queues | Topics fan out to subscribers; queues hold messages until they are acknowledged | Event steps 3, 4 |
| At-least-once delivery | Messages can be redelivered, so consumers must handle duplicates | Event step 4 |
| Dead-letter queue | Holds messages that keep failing after several redeliveries | Event step 5 |
| Consumer lag | Messages waiting in a queue because processing is slower than publishing | Events steps 6, 10 |
| AsyncAPI | A specification format for event-driven APIs, similar to OpenAPI for HTTP | Event step 2 |
| Trace context propagation | Passing a trace ID in message headers so the trace crosses the broker | Event step 8 |

## Resources

Read or watch only what each build step needs.

**Datadog**

- [Datadog Learning Center](https://learn.datadoghq.com/): free hands-on courses. Start with the Core Skills path, which covers metrics, monitors, and dashboards.
- [Introduction to Observability](https://learn.datadoghq.com/): a short course on the three pillars. Use it before step 2.
- [Service Level Objectives course](https://learn.datadoghq.com/collections/service-management): use it before the write-up.
- Datadog's Terraform provider: find the datadog provider in the Terraform Registry, then read its monitor resource docs before step 9.

**OpenTelemetry**

- [Understanding OpenTelemetry](https://learn.datadoghq.com/collections/opentelemetry): a course on the vendor-neutral standard for telemetry.
- [OpenTelemetry documentation](https://opentelemetry.io/docs/): reference for instrumenting services in the language you chose.

**Terraform**

- [HashiCorp Terraform tutorials](https://developer.hashicorp.com/terraform/tutorials): Get started with the command-line tutorials, which walk you through the basics for the first time. Start with the AWS track or the CLI track.
- [Terraform installation](https://developer.hashicorp.com/terraform/tutorials/cli): install the CLI and verify the binary.

**Event-driven systems**

- [AsyncAPI documentation](https://www.asyncapi.com/docs): the specification format for event contracts.

**Reliability**

- [Google SRE Book](https://sre.google/sre-book/table-of-contents/) (free online): read the chapters on monitoring distributed systems and on SLOs. The golden signals come from here.

**Data structures and algorithms**

- [NeetCode roadmap](https://neetcode.io/roadmap): problems ordered by topic. Do two or three a day.
- [LeetCode](https://leetcode.com/): filter by Easy and Medium, with focus on hash maps, heaps, sliding windows, and intervals.

Sources: checked on 2026-12-04. The Datadog and Terraform links were opened from search results that day. The SRE book and NeetCode links are from memory and may have moved.

## Weekend schedule and interview talking points

The interview is Tuesday. Steps 1 to 8 are the core. Steps 9 and 10 are the stretch goals if time runs short.

| Day | Build steps | Also do |
| --- | --- | --- |
| Saturday | Setup, then steps 1 to 4 | Datadog Introduction to Observability course, 1 hour |
| Sunday | Steps 5 to 8 | Terraform tutorial to first `apply`, 1 to 2 hours. DSA, 1 hour |
| Monday | Steps 9 and 10, then the write-up | DSA, 1 hour. Read the golden signals and SLO chapters of the SRE book |
| Tuesday, before the interview | Re-read the write-up and your notes | DSA warm-up of 1 easy problem. Do not start new material |

Talking points to prepare, in your own words:

- How you would monitor a service you had never seen before, starting from the golden signals
- Why you chose p95 over average latency, and what that choice would hide if you used the average
- The threshold and time window you picked for the alert, and what would make you change them
- What you would do if the alert fired at 3 a.m.: the first three checks you would make
- How you would keep Datadog costs under control, through tag discipline, sampling, and log retention
- What you would change in the design if the service handled ten times the traffic
- The difference between at-least-once and at-most-once delivery, and why consumers must be idempotent
- Why end-to-end latency is measured from the publish timestamp, and what clock skew does to that number
- How you would detect a poison message that keeps failing, and what you would do with it
- When you would scale consumers, and when the real bottleneck is the broker

If you get stuck on a step, write down the exact error and what you already tried. That is also a good interview answer about debugging.

## Challenge yourself (optional)

Attempt these only after checkpoints 1 to 10 pass.

1. **Two services, one trace (about 90 minutes).** Add a third endpoint that calls `/checkout` over HTTP. Confirm that one trace spans both services.
2. **Set an SLO (about 45 minutes).** Create an SLO of 99% of `/checkout` requests returning without error over 7 days. Calculate how much error budget you have left after your load test.
3. **Find a hidden problem (about 60 minutes).** Add a slow dependency or a small memory leak to the service, without telling yourself where it is. Find it using only the dashboard and traces. Time how long it takes.
4. **Compare two alerts (about 45 minutes).** Build a log-based alert that counts 500 lines in 5 minutes, and compare it with your metric-based monitor. Which is cheaper to run, and which is more accurate? Write down the answer.
5. **Sample traces (about 30 minutes).** Keep 100% of error traces and 10% of successful ones. Explain in your write-up what that saves and what it might hide.
6. **Detect anomalies by hand (about 60 minutes).** In a short script, compute a moving average and standard deviation of request rate, then flag points more than 3 standard deviations from the mean. Compare it with a static threshold on the same data.
7. **One-command stack (about 60 minutes).** Use Docker Compose to start the service, the load generator, and the Agent together with one command.
8. **Interview stretch.** Explain how you would reduce p99 latency on `/checkout` without changing its code. Name the first three data points you would collect.
