terraform {
  required_version = ">= 1.7"
  required_providers {
    datadog = {
      source  = "DataDog/datadog"
      version = "~> 3.37"
    }
  }
}

provider "datadog" {
  api_key = var.dd_api_key
  app_key = var.dd_app_key
  api_url = "https://api.${var.dd_site}/"
}

# ── Monitor 1: Dead-letter queue non-empty ─────────────────────────────────────
# See docs/lessons/07-monitors-and-dashboard.md for the full rationale.
#
# Query:  avg(last_1m):avg:dlq.depth{*} >= 1
# Why gauge not count: a gauge is reported every loop, so the monitor
# always has fresh data even when no jobs are dead-lettered.
resource "datadog_monitor" "dlq_non_empty" {
  name    = "[Worker Obs] Dead-letter queue non-empty"
  type    = "metric alert"
  message = <<-EOT
    Dead-letter queue depth is {{value}}. At least one job has been
    permanently discarded after ${MAX_RETRIES} failed attempts.
    Investigate: check worker logs for job_dead_lettered events.
    @slack-worker-obs
  EOT

  query = "avg(last_1m):avg:dlq.depth{*} >= 1"

  thresholds {
    critical = 1
  }

  notify_no_data    = false
  renotify_interval = 60

  tags = ["team:worker-obs", "env:local", "monitor:dlq"]
}

# ── Monitor 2: Queue lag sustained above threshold ─────────────────────────────
# Query:  avg(last_5m):avg:queue.lag{queue:jobs} > 50
# 5-minute window: separates momentary disruption from sustained degradation.
# At the nominal produce rate (5 jobs/s), the queue crosses 50 after ~10 s of
# worker downtime, so the monitor fires ~5 min 10 s after the worker stops.
resource "datadog_monitor" "queue_lag_high" {
  name    = "[Worker Obs] Queue lag sustained above threshold"
  type    = "metric alert"
  message = <<-EOT
    Queue lag is {{value}} (threshold: 50) and has been elevated for 5 minutes.
    The worker may be stopped or processing too slowly.
    Check: `make queue-status` or `XPENDING jobs workers - + 10`
    @slack-worker-obs
  EOT

  query = "avg(last_5m):avg:queue.lag{queue:jobs} > 50"

  thresholds {
    warning  = 25
    critical = 50
  }

  notify_no_data    = false
  renotify_interval = 60

  tags = ["team:worker-obs", "env:local", "monitor:queue_lag"]
}

# ── Monitor 3: End-to-end latency p95 too high ────────────────────────────────
# Query:  avg(last_5m):p95:jobs.e2e_latency_ms{*} > 500
# p95 not avg: captures the slowest 5% (retried jobs + queued jobs).
# Threshold 500 ms: at this point jobs are waiting ~440 ms in the queue,
# corresponding to a lag of ~2 jobs — an early warning before lag explodes.
resource "datadog_monitor" "e2e_latency_high" {
  name    = "[Worker Obs] End-to-end latency p95 too high"
  type    = "metric alert"
  message = <<-EOT
    P95 end-to-end latency is {{value}} ms (threshold: 500 ms).
    Jobs are waiting longer than expected from publish to completion.
    Check queue lag and worker processing duration.
    @slack-worker-obs
  EOT

  query = "avg(last_5m):p95:jobs.e2e_latency_ms{*} > 500"

  thresholds {
    warning  = 300
    critical = 500
  }

  notify_no_data    = false
  renotify_interval = 60

  tags = ["team:worker-obs", "env:local", "monitor:latency"]
}

# ── Dashboard ──────────────────────────────────────────────────────────────────
resource "datadog_dashboard" "worker_obs" {
  title       = "Worker Observability"
  description = "End-to-end visibility: throughput, latency, queue health, dead-letter depth."
  layout_type = "ordered"

  widget {
    timeseries_definition {
      title       = "Job Throughput — published vs processed (jobs/s)"
      show_legend = true
      request {
        q            = "sum:jobs.published{*}.as_rate()"
        display_type = "line"
      }
      request {
        q            = "sum:jobs.processed{*}.as_rate()"
        display_type = "line"
      }
      yaxis { min = "0" }
    }
  }

  widget {
    timeseries_definition {
      title       = "Queue Health — lag and pending"
      show_legend = true
      request {
        q            = "avg:queue.lag{queue:jobs}"
        display_type = "line"
      }
      request {
        q            = "avg:queue.pending{queue:jobs}"
        display_type = "line"
      }
      yaxis { min = "0" }
    }
  }

  widget {
    timeseries_definition {
      title       = "Dead-Letter Queue Depth"
      show_legend = false
      request {
        q            = "avg:dlq.depth{*}"
        display_type = "bars"
      }
      yaxis { min = "0" }
    }
  }

  widget {
    timeseries_definition {
      title       = "End-to-End Latency (ms) — avg and p95"
      show_legend = true
      request {
        q            = "avg:jobs.e2e_latency_ms.avg{*}"
        display_type = "line"
      }
      request {
        q            = "p95:jobs.e2e_latency_ms{*}"
        display_type = "line"
      }
      yaxis { min = "0" }
    }
  }

  widget {
    timeseries_definition {
      title       = "Processing Duration (ms) — avg and p95"
      show_legend = true
      request {
        q            = "avg:jobs.duration_ms.avg{*}"
        display_type = "line"
      }
      request {
        q            = "p95:jobs.duration_ms{*}"
        display_type = "line"
      }
      yaxis { min = "0" }
    }
  }

  widget {
    timeseries_definition {
      title       = "Failure Rate — failed and dead-lettered (jobs/s)"
      show_legend = true
      request {
        q            = "sum:jobs.failed{*}.as_rate()"
        display_type = "bars"
      }
      request {
        q            = "sum:jobs.dead_lettered{*}.as_rate()"
        display_type = "bars"
      }
      yaxis { min = "0" }
    }
  }
}
