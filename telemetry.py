"""Sentry init. Sends to SENTRY_DSN if set; always tees every envelope to a local JSONL file so runs can be audited offline."""
import json, os, time
import sentry_sdk
from sentry_sdk.transport import HttpTransport
from sentry_sdk.integrations.openai import OpenAIIntegration

ENVELOPE_LOG = os.environ.get("ENVELOPE_LOG", os.path.join(os.path.dirname(__file__), "envelopes.jsonl"))

def _tee(envelope):
    try:
        with open(ENVELOPE_LOG, "a") as f:
            for item in envelope.items:
                f.write(json.dumps({"t": time.time(), "type": item.type, "payload": item.payload.json if hasattr(item.payload, "json") else None}, default=str) + "\n")
    except Exception as e:  # never break the agent because of telemetry
        print("tee failed", e)

class TeeTransport(HttpTransport):
    def capture_envelope(self, envelope):
        _tee(envelope)
        if os.environ.get("SENTRY_DSN"):
            super().capture_envelope(envelope)

def init(release):
    dsn = os.environ.get("SENTRY_DSN") or "https://public@localhost/1"
    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=1.0, trace_propagation_targets=[],  # do not leak trace headers to the model provider
        release=release,
        environment=os.environ.get("SENTRY_ENV", "demo"),
        transport=TeeTransport, debug=bool(os.environ.get("SENTRY_DEBUG")),
        disabled_integrations=[OpenAIIntegration()],  # we create gen_ai.chat spans ourselves (custom MiniMax cost + message parts)
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
    )
