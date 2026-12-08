# Lesson 08 — Terraform

## 1. Concept

**Terraform** is an infrastructure-as-code tool. You describe the desired state of your infrastructure in `.tf` files; Terraform figures out the difference between the current state and the desired state, shows you a plan, and applies the changes. Infrastructure managed by Terraform — including SaaS resources like Datadog monitors — is version-controlled, reviewable, and reproducible.

**State** is Terraform's record of what it created. It is stored in `terraform.tfstate`. Terraform reads state to calculate the difference (plan) on subsequent runs. The state file contains API keys and resource IDs — it must never be committed to git.

## 2. Why it matters here

Without Terraform, monitors are created by clicking through the Datadog UI. That is fine for one person. With a team, the UI state drifts: someone changes a threshold without telling anyone, an alert fires for the wrong reason, and nobody knows what the "correct" threshold is. With Terraform, the thresholds are in `main.tf` and every change is a git commit with a diff.

## 3. What we build

| File | Purpose |
|---|---|
| `terraform/main.tf` | Provider configuration, 3 monitors, 1 dashboard |
| `terraform/variables.tf` | Input variable declarations (api_key, app_key, site) |
| `terraform/outputs.tf` | Monitor IDs and dashboard URL |
| `terraform/terraform.tfvars.example` | Template (copy to terraform.tfvars, never commit) |

## 4. Implementation notes

### Provider and authentication

```hcl
provider "datadog" {
  api_key = var.dd_api_key
  app_key = var.dd_app_key
  api_url = "https://api.${var.dd_site}/"
}
```

API keys are passed as Terraform variables, not hardcoded. The variable values come from either:
- `terraform.tfvars` (gitignored)
- `TF_VAR_dd_api_key` and `TF_VAR_dd_app_key` environment variables

We use `TF_VAR_*` env vars in this project because we already have `DD_API_KEY` in `.env`. The user copies the values to `TF_VAR_dd_api_key` once.

### Why not use `DATADOG_API_KEY` env var (the Datadog provider's native env var)?

The Datadog provider reads `DATADOG_API_KEY` automatically. We use `TF_VAR_dd_api_key` instead so the variable is explicitly declared in `variables.tf`, making the dependency visible in the code. If we relied on the implicit env var, a future reader would have to know to look at the provider's documentation.

### `terraform plan` before `terraform apply`

Always review the plan. The output shows:
- `+` resources to create
- `~` resources to update in place
- `-/+` resources to destroy and recreate
- `-` resources to destroy

Destroying a monitor means its alert history is lost. Updating a threshold is an in-place change. Renaming a monitor (the `name` attribute) is an in-place update.

### State management

For a learning project, local state (`terraform.tfstate` in the project directory) is sufficient. For a team, use remote state: Terraform Cloud, S3, or GCS. Never commit `terraform.tfstate` — it contains sensitive resource IDs and potentially secrets.

### The `~> 3.37` version constraint

`~>` means "compatible with 3.37": any version ≥ 3.37 and < 4.0. This allows patch updates (3.37.1, 3.37.2) automatically but requires an explicit constraint change for major version updates. This is the right balance between staying current and avoiding breaking changes.

## 5. Check it

```bash
cd worker-observability/

# Set credentials (from .env):
set -a && source .env && set +a

# Initialize (downloads the Datadog provider, ~10 s):
make tf-init

# Preview what will be created (no Datadog calls):
make tf-plan
```

Expected output from `make tf-plan`:
```
Terraform will perform the following actions:

  # datadog_dashboard.worker_obs will be created
  + resource "datadog_dashboard" "worker_obs" {
      + id          = (known after apply)
      + layout_type = "ordered"
      + title       = "Worker Observability"
      ...
    }

  # datadog_monitor.dlq_non_empty will be created
  + resource "datadog_monitor" "dlq_non_empty" {
      + id    = (known after apply)
      + name  = "[Worker Obs] Dead-letter queue non-empty"
      + type  = "metric alert"
      + query = "avg(last_1m):avg:dlq.depth{*} >= 1"
      ...
    }

  # datadog_monitor.e2e_latency_high will be created
  ...

  # datadog_monitor.queue_lag_high will be created
  ...

Plan: 4 to add, 0 to change, 0 to destroy.
```

Then apply:
```bash
make tf-apply
```

Output includes the dashboard URL:
```
Outputs:
  dashboard_url = "https://app.datadoghq.com/dashboard/abc-123-xyz"
```

### Actual output

`terraform init` and `terraform plan` require a Datadog API key to validate the provider. Without credentials, `terraform plan` outputs:

```
│ Error: Missing required argument
│   The argument "api_key" is required, but no definition was found.
```

This is expected if `TF_VAR_dd_api_key` is not set. The check passes when credentials are set.

## 6. Common mistakes

**"`terraform apply` created the resources but `terraform destroy` can't find them."**
The state file was deleted or is in a different directory. Always run Terraform from the same directory. Keep `terraform.tfstate` local and never move it.

**"I changed a monitor threshold in the UI, but `terraform plan` shows no changes."**
Terraform reads the API to get the current state only on `terraform refresh` (or `plan -refresh-only`). If you change something in the UI, Terraform does not know unless you refresh. Run `terraform plan` and it will detect the drift and propose to overwrite your UI change.

**"I committed `terraform.tfstate` to git."**
Revoke and rotate the API keys in that file immediately. Then remove the file from git history with `git filter-branch` or `git filter-repo`. Add `terraform.tfstate*` to `.gitignore` to prevent future accidents.

## 7. Say it out loud

Terraform tracks infrastructure as a desired state in code and an actual state in a state file; `plan` shows the difference between them before anything changes, which makes infrastructure updates reviewable and reversible. The state file must never be committed to git because it records sensitive resource IDs and can contain API keys from provider configuration.

---

[← Lesson 07: Monitors and Dashboard](07-monitors-and-dashboard.md) · [→ Lesson 09: Failure Test](09-failure-test.md)
