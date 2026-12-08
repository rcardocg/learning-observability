#!/usr/bin/env bash
# failure_test.sh — stop the worker, wait 2 minutes, restart it.
#
# Records timestamps for:
#   T0: worker stopped
#   T1: queue lag observed above 50
#   T2: worker restarted
#   T3: queue lag observed back below 10
#
# Usage:
#   # Terminal 1: make sure producer and worker are running:
#   #   python -m src.producer &
#   #   WORKER_PID=$!; python -m src.worker &  # note the PID
#   #
#   # Terminal 2:
#   bash scripts/failure_test.sh <worker_pid>
#
# If you are using docker compose for the worker, replace kill/wait with:
#   docker compose stop worker / docker compose start worker

set -euo pipefail

WORKER_PID="${1:-}"
WAIT_SECS=120     # 2 minutes
POLL_SECS=5       # check queue every 5 seconds

RED='\033[0;31m'
GRN='\033[0;32m'
YLW='\033[0;33m'
NC='\033[0m'

log() { echo -e "${YLW}[$(date '+%H:%M:%S')]${NC} $*"; }
ok()  { echo -e "${GRN}[$(date '+%H:%M:%S')] ✓${NC} $*"; }
err() { echo -e "${RED}[$(date '+%H:%M:%S')] ✗${NC} $*"; }

queue_lag() {
  # Query Redis XINFO GROUPS and extract the lag for the "workers" group.
  # Requires redis-cli to be on PATH or available via `podman exec redis-obs`.
  if command -v redis-cli &>/dev/null; then
    redis-cli XINFO GROUPS jobs 2>/dev/null \
      | grep -A1 "^lag$" | tail -1 || echo "0"
  else
    # Fallback: use podman/docker exec
    CONTAINER="${REDIS_CONTAINER:-redis-obs}"
    podman exec "$CONTAINER" redis-cli XINFO GROUPS jobs 2>/dev/null \
      | grep -A1 "^lag$" | tail -1 || echo "0"
  fi
}

# ── Main ──────────────────────────────────────────────────────────────────────

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Worker Observability — Failure Test"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# T0: Stop the worker
T0=$(date '+%H:%M:%S')
log "T0=${T0} — stopping worker"

if [[ -n "$WORKER_PID" ]]; then
  if kill -0 "$WORKER_PID" 2>/dev/null; then
    kill "$WORKER_PID"
    log "Sent SIGTERM to PID ${WORKER_PID}"
  else
    err "PID ${WORKER_PID} not found. Is the worker running?"
    exit 1
  fi
else
  log "No PID supplied. Assuming you will stop the worker manually."
  log "Press Enter when the worker is stopped..."
  read -r
fi

# Poll until lag > 50 or timeout
log "Polling queue lag every ${POLL_SECS}s for up to ${WAIT_SECS}s..."
T1=""
ELAPSED=0
while [[ $ELAPSED -lt $WAIT_SECS ]]; do
  sleep "$POLL_SECS"
  ELAPSED=$((ELAPSED + POLL_SECS))
  LAG=$(queue_lag)
  log "  queue.lag=${LAG}  (elapsed=${ELAPSED}s)"
  if [[ "${LAG}" -gt 50 ]] 2>/dev/null; then
    T1=$(date '+%H:%M:%S')
    ok "T1=${T1} — queue lag crossed 50 (lag=${LAG}) after ${ELAPSED}s"
    break
  fi
done

if [[ -z "$T1" ]]; then
  err "Queue lag never exceeded 50 within ${WAIT_SECS}s."
  err "Check that the producer is running and publishing to the 'jobs' stream."
fi

# Wait the remainder of 2 minutes from T0
REMAINING=$((WAIT_SECS - ELAPSED))
if [[ $REMAINING -gt 0 ]]; then
  log "Waiting ${REMAINING}s more (total pause = 2 min from T0)..."
  sleep "$REMAINING"
fi

# T2: Restart the worker
T2=$(date '+%H:%M:%S')
log "T2=${T2} — restarting worker"
log "  Run in another terminal:  python -m src.worker"
log "  Then press Enter here to continue monitoring."
read -r

# Poll until lag < 10
T3=""
for _ in $(seq 1 60); do
  sleep "$POLL_SECS"
  LAG=$(queue_lag)
  log "  queue.lag=${LAG}"
  if [[ "${LAG}" -lt 10 ]] 2>/dev/null; then
    T3=$(date '+%H:%M:%S')
    ok "T3=${T3} — queue lag recovered below 10 (lag=${LAG})"
    break
  fi
done

# Summary
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Failure Test Summary"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  T0 (worker stopped):          ${T0}"
echo "  T1 (lag > 50):                ${T1:-not observed}"
echo "  T2 (worker restarted):        ${T2}"
echo "  T3 (lag recovered < 10):      ${T3:-not observed}"
echo ""
echo "  Expected monitor behaviour:"
echo "  - 'queue lag high' fires ~5 min after T1 (sustained > 50 for 5 min)"
echo "  - 'queue lag high' recovers ~5 min after T3"
echo "  - 'dlq non-empty' may fire if retried jobs exhaust MAX_RETRIES during drain"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
