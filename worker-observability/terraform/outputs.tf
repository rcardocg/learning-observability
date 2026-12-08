output "dlq_monitor_id" {
  description = "Datadog monitor ID — dead-letter queue non-empty"
  value       = datadog_monitor.dlq_non_empty.id
}

output "queue_lag_monitor_id" {
  description = "Datadog monitor ID — queue lag sustained high"
  value       = datadog_monitor.queue_lag_high.id
}

output "e2e_latency_monitor_id" {
  description = "Datadog monitor ID — e2e latency p95 too high"
  value       = datadog_monitor.e2e_latency_high.id
}

output "dashboard_url" {
  description = "URL to the Worker Observability dashboard in Datadog"
  value       = "https://app.${var.dd_site}/dashboard/${datadog_dashboard.worker_obs.id}"
}
