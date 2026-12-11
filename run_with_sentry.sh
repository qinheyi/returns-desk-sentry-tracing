#!/usr/bin/env bash
# Usage: SENTRY_DSN=... ./run_with_sentry.sh [repeats]
set -e
cd "$(dirname "$0")"
: "${SENTRY_DSN:?set SENTRY_DSN}"; export SENTRY_DSN
source .venv/bin/activate
for v in v1 v2 v3; do AGENT_VERSION=$v ENVELOPE_LOG=envelopes_sentry_$v.jsonl SENTRY_ENV=hackathon python run_scenarios.py "${1:-2}" ; done
