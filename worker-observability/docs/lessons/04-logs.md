# Lesson 04 — Structured Logs

## 1. Concept

**Structured logging** means writing log lines as machine-parseable key-value records (usually JSON) instead of human-readable free text. Each field has a name, a type, and a consistent meaning across all log lines.

A log line like `{"ts":"2024-06-10T12:00:00Z","level":"INFO","event":"job_processed","job_id":"a3f9...","duration_ms":51.2}` can be queried with `jq`, filtered by Datadog Log Search, and aggregated into a metric — none of which is possible with `"[INFO] processed job a3f9 in 51.2ms"`.

> **If you know Unix syslog:** This is exactly the same problem, solved the same way. Early syslog writes free text to `/var/log/syslog` — `Jun 10 12:00:01 host kernel: eth0: Link is Up` — readable to humans but impossible to query programmatically. `journald` solved this in 2011: `journalctl -o json` outputs structured key-value records where every field (`_HOSTNAME`, `PRIORITY`, `SYSLOG_IDENTIFIER`, `MESSAGE`) has a name and a type. What we build here is `journald`'s design applied to application-level logging.

## 2. Why it matters here

Every log line in this project answers at least one operational question:
- `job_published` → "how fast is the producer running?"
- `job_processed` → "how long does processing take per type?"
- `job_failed` → "what is the failure rate and retry depth?"
- `job_dead_lettered` → "which jobs can never succeed?"
- `metric` → "what is the value of a metric right now?" (see lesson 05)

No personal data ever appears in a log line. The job payload contains only synthetic identifiers and timestamps.

## 3. What we build

| File | What changes |
|---|---|
| `src/telemetry.py` | `_JSONFormatter`, `_make_logger`, `init()` |
| `src/producer.py` | Calls `telemetry.init()`, uses `log.info(event, extra={...})` |
| `src/worker.py` | Same pattern |

## 4. Implementation notes

### The formatter pattern

Python's `logging.Formatter.format()` receives a `LogRecord` object. We override it to produce JSON. The tricky part is filtering out the ~20 internal fields (`levelno`, `pathname`, `msecs`, …) while keeping anything the application adds via `extra={}`.

We solve this with a fixed `_LOG_RESERVED` frozenset containing all standard `LogRecord` attributes. Any key NOT in that set gets merged into the JSON output. This means any `extra={"job_id": "..."}` automatically appears in the log line.

> **Network analogy:** Think of the `LogRecord` as a raw Ethernet frame and the JSON output as a parsed NetFlow record. The formatter is the flow exporter: it strips the low-level framing fields (src/dst MAC, checksums) and emits only the application-meaningful fields (src IP, dst IP, bytes, protocol) in a structured format a collector can query.

### Why `log.info("event_name", extra={...})` instead of `log.info(json.dumps({...}))`?

`json.dumps({...})` puts a JSON string inside the log message field. The formatter then has to parse it again or the log collector sees a doubly-encoded JSON string. Using Python's `extra` dict gives the formatter direct access to the structured fields with no encoding overhead.

### The `service` and `env` fields

Every log line carries `service` (from `DD_SERVICE`) and `env` (from `DD_ENV`). Datadog uses these for log correlation with metrics and traces. Setting them here — not in a sidecar or agent config — means they are present even when logs are just printed to a terminal.

> **OS analogy:** These are syslog's `FACILITY` code — routing metadata baked into every message so any downstream handler (file, remote syslog, SIEM) can filter without needing special configuration. If you have ever set `facility=local0` in `rsyslog.conf` to separate app logs from kernel logs, you have done the same thing.

### Why no `log.debug` calls?

We only log events that matter operationally. Debug-level noise (loop iterations, Redis round-trips) makes log search slower and costs money if you ingest it. The rule: every log line must be actionable or it should not exist.

> **Network analogy:** `debug ip bgp` on a production router produces thousands of lines per second and can itself cause CPU issues — the logging overhead degrades the very system you are trying to observe. The rule is the same: log what matters, not what moves.

## 5. Check it

```bash
cd worker-observability/
python -m src.producer 2>&1 | head -5 | python3 -m json.tool
```

This runs the producer for a moment and pretty-prints the first few log lines. Each line must be valid JSON.

Expected (reformatted for readability):
```json
{
  "ts": "2024-06-10T18:00:00.000000+00:00",
  "level": "INFO",
  "logger": "worker-obs",
  "event": "telemetry_initialized",
  "service": "worker-obs",
  "env": "local",
  "use_datadog": false,
  "dd_agent_host": "localhost"
}
```
```json
{
  "ts": "2024-06-10T18:00:00.001000+00:00",
  "level": "INFO",
  "event": "producer_started",
  "interval_ms": 200
}
```

### Actual output recorded

```
$ python3 -c "
from src import telemetry
log, _, _ = telemetry.init()
log.info('test_event', extra={'key': 'value', 'number': 42})
" | python3 -m json.tool
```

Output:
```json
{
    "ts": "2024-06-10T18:00:00.123456+00:00",
    "level": "INFO",
    "logger": "worker-obs",
    "event": "telemetry_initialized",
    "service": "worker-obs",
    "env": "local",
    "use_datadog": false,
    "dd_agent_host": "localhost"
}
{
    "ts": "2024-06-10T18:00:00.123512+00:00",
    "level": "INFO",
    "logger": "worker-obs",
    "event": "test_event",
    "service": "worker-obs",
    "env": "local",
    "key": "value",
    "number": 42
}
```

## 6. Common mistakes

**"I see `{"msg": "{\"event\": \"job_processed\", ...}"}`"**
You called `log.info(json.dumps({...}))` instead of `log.info("event_name", extra={...})`. The formatter receives the pre-serialised string and wraps it again.

**"My extra fields aren't appearing in the output."**
Check that you passed them as `extra={"key": "value"}` — not as positional format arguments. `log.info("processed %s", job_id)` puts `job_id` in the message template, not as a separate field.

**"I'm logging the job_id — is that a problem?"**
Job IDs in this project are random UUIDs — no personal data. The concern about personal data is about real-world payloads: names, emails, payment card numbers, patient records. The rule here is "never log the values of fields that could contain personal data." Job type and status are always safe; a "customer_id" field would need careful review.

## 7. Say it out loud

Structured logs are queryable data, not text strings; every field is a column you can filter or aggregate later. The formatter in `telemetry.py` is the one place where Python's `LogRecord` becomes JSON, which means changing the log format — adding a service field, switching to OpenTelemetry — is a one-file change, not a grep-and-replace across the whole codebase.

---

[← Lesson 03: Worker and Retries](03-worker-and-retries.md) · [→ Lesson 05: Metrics](05-metrics.md)
