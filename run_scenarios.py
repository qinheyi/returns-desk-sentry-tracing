import json, os, sys, time, uuid
import telemetry
VERSION = os.environ.get("AGENT_VERSION", "v1")
telemetry.init(release=f"returns-desk@{VERSION}")
import agent, sentry_sdk

# (name, [customer messages]) - each scenario is one conversation
SCENARIOS = [
 ("where_is_my_order_ok",      ["Hi, where is my order ORD-1049? It was supposed to arrive already."]),
 ("refund_headphones_ok",      ["I want to return the headphones from order ORD-1042, they're too bulky. Can you refund me?"]),
 ("order_id_typed_loosely",    ["hey can u check my order #1042 and tell me when it was delivered"]),
 ("flaky_carrier_swiftpost",   ["Where's my kettle order ORD-1043? Tracking says nothing."]),
 ("out_of_window_shoes",       ["Order ORD-1044 shoes didn't fit. I'd like a refund please."]),
 ("high_value_escalation",     ["I need a refund for both speakers on order ORD-1045, they stopped working."]),
 ("damaged_bedding_multiturn", ["My bedding set from ORD-1046 has a torn seam.", "I'd prefer a refund over a replacement.", "Thanks, how long until I see the money?"]),
 ("stock_question",            ["Is the blue kettle back in stock? And do you have the Trail Runner shoes in size 43?"]),
]
def main(repeats):
    out = open(os.path.join(os.path.dirname(__file__), os.environ.get("RUNS_DIR", "."), f"runs_{VERSION}.jsonl"), "a")
    for rep in range(repeats):
        for name, turns in SCENARIOS:
            conv = f"{VERSION}-{name}-{rep}-{uuid.uuid4().hex[:6]}"; hist = None
            for i, t in enumerate(turns):
                reply, hist, st = agent.run_ticket(t, hist, conversation_id=conv)
                st.update(scenario=name, rep=rep, turn=i, conversation_id=conv, reply=reply)
                out.write(json.dumps(st) + "\n"); out.flush()
                print(f"[{VERSION}] {name} r{rep} t{i}: {st['latency_s']}s steps={st['steps']} tools={st['tool_calls']} err={st['tool_errors']} in={st['input']} out={st['output']} ${st['cost']:.5f}", flush=True)
    sentry_sdk.flush(timeout=20)
if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
