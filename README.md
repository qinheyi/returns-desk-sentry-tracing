# Returns Desk: a MiniMax support agent traced with Sentry Agent Tracing

Small tool-using e-commerce support agent (order lookup, carrier tracking, inventory, return policy, sandbox refunds) built for the
[DEV x Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02). Plain Python, MiniMax via the OpenAI-compatible API,
manual Sentry `gen_ai.*` spans (agent / model call / tool call / token usage / custom cost / conversation id).

Three versions of the same agent, to show what traces reveal:

| version | what it is |
|---|---|
| `v1` | naive first draft: full order + policy dumps, strict ids, retries on any error |
| `v2` | fixes found in the traces: trimmed tool output, name-aware inventory lookup, id normalisation, carrier timeout + fallback, parallel tool calls |
| `v3` | v2 + `MiniMax-M3` + 20 s model timeout with a visible retry span (an experiment) |

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export MINIMAX_API_KEY=...        # https://platform.minimaxi.com (or set MINIMAX_BASE_URL)
export SENTRY_DSN=...             # optional; without it spans are only written to envelopes.jsonl
AGENT_VERSION=v1 python run_scenarios.py 3     # 8 scenarios x 3 repetitions, writes runs_v1.jsonl
AGENT_VERSION=v2 python run_scenarios.py 3
python analyze.py runs_v1.jsonl runs_v2.jsonl  # tables from the span envelopes
```

* `store.py` - deterministic mock back office; the carrier API is simulated (injected latency, a flaky carrier). Refunds go to a local sandbox ledger only.
* `telemetry.py` - Sentry init; tees every envelope to a local JSONL file for offline analysis.
* `agent.py` - tools, agent loop and the span instrumentation.
* `run_with_sentry.sh` + `analyze_sentry.py` - the run the article quotes: v1, v2, v3 sent to Sentry one after another (8 scenarios x 3), then analysed from the teed envelopes (envelopes rejected at ingest are dropped so numbers match Sentry).
* `results/sentry_run/` - outputs of that Sentry run (2026-12-11, releases `returns-desk@v1/v2/v3`, environment `hackathon`): per-ticket stats, analysis tables, `summary.json`.
* `results/` (top level) - an earlier local dry run without Sentry, kept for reference.

* `docs/screenshots/` - Sentry screenshots of that run (Explore > Agents with Conversations, trace waterfalls, span detail, Conversations view).
* Demo video: `returns-desk-sentry-demo.mp4` attached to the [v1.0.0 release](https://github.com/qinheyi/returns-desk-sentry-tracing/releases/tag/v1.0.0).

License: MIT.
