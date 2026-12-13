#!/usr/bin/env bash
# Usage: SENTRY_DSN=... ./run_with_sentry.sh [repeats]   Runs v1, v2, v3 SEQUENTIALLY, sending spans to Sentry (and teeing them to sentry_run/).
set -e
cd "$(dirname "$0")"; mkdir -p sentry_run
: "${SENTRY_DSN:?set SENTRY_DSN}"; export SENTRY_DSN
for v in v1 v2 v3; do
  echo "START $v $(date '+%F %T %Z')"
  AGENT_VERSION=$v ENVELOPE_LOG=sentry_run/envelopes_$v.jsonl RUNS_DIR=sentry_run SENTRY_ENV=hackathon SENTRY_DEBUG=1 SENTRY_AGENT_HINTS=0 python run_scenarios.py "${1:-3}" 2> sentry_run/sdk_debug_$v.log
  echo "END $v $(date '+%F %T %Z')"
done
