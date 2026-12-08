variable "dd_api_key" {
  description = "Datadog API key. Set via TF_VAR_dd_api_key environment variable."
  type        = string
  sensitive   = true
}

variable "dd_app_key" {
  description = "Datadog APP key. Set via TF_VAR_dd_app_key environment variable."
  type        = string
  sensitive   = true
}

variable "dd_site" {
  description = "Datadog site (datadoghq.com, datadoghq.eu, us3.datadoghq.com, …)."
  type        = string
  default     = "datadoghq.com"
}
