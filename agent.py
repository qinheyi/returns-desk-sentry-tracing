"""Returns Desk: an e-commerce support agent (MiniMax via OpenAI-compatible API) traced with Sentry Agent Tracing.
AGENT_VERSION=v1 is the naive first draft; v2 contains the fixes found in the traces."""
import contextvars, json, os, re, time
from concurrent.futures import ThreadPoolExecutor
import sentry_sdk, sentry_sdk.ai
from openai import OpenAI
import store, telemetry

VERSION = os.environ.get("AGENT_VERSION", "v1")
MODEL = os.environ.get("AGENT_MODEL", "MiniMax-M3" if VERSION == "v3" else "MiniMax-M3.1-Flash")
V2UP = VERSION in ("v2", "v3")   # v3 = v2 fixes + non-reasoning model + visible timeout/retry
AGENT_NAME = "Returns Desk"
# Official MiniMax list price for MiniMax-M3.1-Flash (platform.minimax.io/docs/pricing/overview), USD per 1M tokens
# MiniMax-M3 (<=512k input, permanent 50% off price shown on the same page): 0.30 / 1.20 / cache 0.06
PRICE_IN, PRICE_OUT, PRICE_CACHE = {"MiniMax-M3.1-Flash": (0.15, 0.60, 0.015), "MiniMax-M3": (0.30, 1.20, 0.06)}[MODEL]
client = OpenAI(base_url=os.environ.get("MINIMAX_BASE_URL", "https://api.minimaxi.com/v1"), api_key=os.environ["MINIMAX_API_KEY"], timeout=60)

SYSTEM_V1 = """You are Returns Desk, a customer support agent for an online store. You help customers with order status, returns, refunds, and stock questions.
Always be polite, professional, and empathetic. Always greet the customer by name when you know it. Always verify the order before taking any action.
You have tools to look up orders, check carrier tracking, check inventory, read the return policy, and issue refunds. Use the tools to find facts; never guess about orders, policy or stock.
Before issuing a refund you must read the return policy for the item's category and make sure the order is inside the return window, the item category is returnable, and the amount is within your limit.
If a request is outside policy, explain why and offer alternatives. If a case needs a human (fraud, high value, repeated refunds), say you will escalate and do not promise an outcome.
Keep answers short and clear. Today's date is """ + store.TODAY + """."""
SYSTEM_V2 = """You are Returns Desk, a support agent for an online store (orders, returns, refunds, stock). Be brief and polite. Use tools for facts, never guess.
Before a refund: check the policy for the item category, the return window (today is """ + store.TODAY + """), and the 200 USD limit; escalate to a human above that or on repeated refunds without promising an outcome.
Tool errors: if a tool returns retryable=false, do not call it again with the same arguments; use the fallback it gives and tell the customer plainly."""

TOOLS = [
 {"type":"function","function":{"name":"lookup_order","description":"Look up an order by its order id (format ORD-1234) and return its details.","parameters":{"type":"object","properties":{"order_id":{"type":"string"}},"required":["order_id"]}}},
 {"type":"function","function":{"name":"get_tracking","description":"Get live carrier tracking status for a tracking number.","parameters":{"type":"object","properties":{"tracking_number":{"type":"string"}},"required":["tracking_number"]}}},
 {"type":"function","function":{"name":"check_inventory","description":"Check stock for a SKU.","parameters":{"type":"object","properties":{"sku":{"type":"string"}},"required":["sku"]}}},
 {"type":"function","function":{"name":"get_return_policy","description":"Get the return policy.","parameters":{"type":"object","properties":{"category":{"type":"string","description":"general, electronics, apparel, home, beauty, gift_cards, escalation, refund_rules"}},"required":[]}}},
 {"type":"function","function":{"name":"issue_refund","description":"Issue a refund for an order (sandbox: writes to a local ledger).","parameters":{"type":"object","properties":{"order_id":{"type":"string"},"amount":{"type":"number"},"reason":{"type":"string","enum":["defective","wrong_item","not_as_described","changed_mind","late_delivery"]}},"required":["order_id","amount","reason"]}}},
]

class ToolError(Exception):
    def __init__(self, msg, retryable=True, fallback=None):
        super().__init__(msg); self.retryable=retryable; self.fallback=fallback

# ---------------- tools ----------------
def _norm_order_id(raw):
    m = re.search(r"(\d{3,5})", str(raw)); return f"ORD-{m.group(1)}" if m else str(raw)

def lookup_order(order_id):
    oid = _norm_order_id(order_id) if V2UP else order_id
    o = store.ORDERS.get(oid)
    if not o: raise ToolError(f"order '{order_id}' not found (expected format ORD-1234)", retryable=(VERSION=="v1"))
    if VERSION == "v1": return o  # everything the order API returns
    last = o["events"][-1] if o["delivered"] else None
    return dict(order_id=oid, customer=o["customer"], status=o["status"], placed=o["placed"], delivered=o["delivered"], carrier=o["carrier"], tracking=o["tracking"],
                total=o["total"], lines=o["lines"], notes=o["notes"])

def get_tracking(tracking_number):
    timeout = 8.0 if VERSION == "v1" else 2.5
    try:
        return store.carrier_api(tracking_number, timeout)
    except TimeoutError as e:
        if VERSION == "v1": raise ToolError(str(e), retryable=True)
        fb = store.LAST_SCAN.get(tracking_number, "none")
        raise ToolError(str(e), retryable=False, fallback=f"Carrier API is down. Last known scan from our own records: {fb}. Tell the customer the live status is unavailable.")

def check_inventory(sku):
    i = store.INVENTORY.get(sku)
    if i: return dict(sku=sku, **i)
    if V2UP:   # fix: accept product names; on a miss return real candidates instead of a bare error
        q = set(re.findall(r"[a-z0-9]+", str(sku).lower())) - {"the", "in", "size", "a"}
        hits = [dict(sku=k, **v) for k, v in store.INVENTORY.items() if q and q <= set(re.findall(r"[a-z0-9]+", (v["name"] + " " + k).lower()))]
        if hits: return dict(matches=hits)
        raise ToolError(f"no product matches '{sku}'", retryable=False, fallback="Known SKUs: " + ", ".join(f"{k} ({v['name']})" for k, v in store.INVENTORY.items()))
    raise ToolError(f"unknown sku {sku}", retryable=False)

def get_return_policy(category="general"):
    if VERSION == "v1": return store.POLICY  # whole policy portal dump
    parts = {k: store.POLICY[k] for k in {category or "general", "general", "refund_rules"} if k in store.POLICY}
    return parts

def issue_refund(order_id, amount, reason):
    oid = _norm_order_id(order_id) if V2UP else order_id
    o = store.ORDERS.get(oid)
    if not o: raise ToolError(f"order '{order_id}' not found", retryable=(VERSION=="v1"))
    if amount > o["total"]: raise ToolError("amount exceeds order total", retryable=False)
    if amount > 200: raise ToolError("amount above 200 USD limit: escalate to a human", retryable=False)
    rec = dict(refund_id=f"RF-{int(time.time()*1000)%10**8}", order_id=oid, amount=amount, reason=reason, sandbox=True)
    store.write_refund(rec); return rec

IMPL = dict(lookup_order=lookup_order, get_tracking=get_tracking, check_inventory=check_inventory, get_return_policy=get_return_policy, issue_refund=issue_refund)

def execute_tool(call, step):
    name = call.function.name
    try: args = json.loads(call.function.arguments or "{}")
    except Exception: args = {}
    desc = next(t["function"]["description"] for t in TOOLS if t["function"]["name"] == name)
    with sentry_sdk.start_span(name=f"execute_tool {name}", attributes={
        "sentry.op": "gen_ai.execute_tool", "gen_ai.operation.name": "execute_tool", "gen_ai.agent.name": AGENT_NAME,
        "gen_ai.tool.name": name, "gen_ai.tool.description": desc, "gen_ai.tool.call.arguments": json.dumps(args)}) as span:
        try:
            result = IMPL[name](**args)
            out = json.dumps(result)
        except ToolError as e:
            span.status = "error"; span.set_attribute("error.type", "ToolError"); span.set_attribute("sentry.status.message", str(e))
            out = json.dumps(dict(error=str(e), retryable=e.retryable, **({"fallback": e.fallback} if e.fallback else {})))
        except Exception as e:  # bad arguments etc.
            span.status = "error"; span.set_attribute("error.type", type(e).__name__); span.set_attribute("sentry.status.message", repr(e))
            out = json.dumps(dict(error=repr(e), retryable=False))
        span.set_attribute("gen_ai.tool.call.result", out)
        span.set_attribute("app.tool.result_chars", len(out))
        return dict(role="tool", tool_call_id=call.id, content=out)

# ---------------- model call ----------------
def _parts(m):
    role = m["role"]
    if role == "tool": return dict(role="tool", parts=[dict(type="tool_call_response", id=m["tool_call_id"], result=m["content"])])
    parts = []
    if m.get("content"): parts.append(dict(type="text", content=m["content"]))
    for tc in m.get("tool_calls") or []:
        parts.append(dict(type="tool_call", id=tc["id"], name=tc["function"]["name"], arguments=tc["function"]["arguments"]))
    return dict(role=role, parts=parts)

def chat(messages, step, attempt=0):
    import openai
    failed = None
    sysmsg = messages[0]["content"]
    with sentry_sdk.start_span(name=f"chat {MODEL}", attributes={
        "sentry.op": "gen_ai.chat", "gen_ai.operation.name": "chat", "gen_ai.provider.name": "minimax", "gen_ai.request.model": MODEL,
        "gen_ai.agent.name": AGENT_NAME, "gen_ai.system_instructions": sysmsg,
        "gen_ai.tool.definitions": json.dumps([t["function"] for t in TOOLS]),
        "gen_ai.input.messages": json.dumps([_parts(m) for m in messages[1:]]), "app.step": step}) as span:
        try:
            r = client.with_options(max_retries=0 if VERSION == "v3" else 2).chat.completions.create(model=MODEL, messages=messages, tools=TOOLS, max_tokens=1500, temperature=0.2,
                                               **({"timeout": 20} if VERSION == "v3" else {}))
        except Exception as e:
            span.status = "error"; span.set_attribute("error.type", type(e).__name__); span.set_attribute("sentry.status.message", str(e)[:300]); span.set_attribute("app.attempt", attempt)
            if VERSION == "v3" and attempt == 0 and isinstance(e, (openai.APITimeoutError, openai.APIConnectionError)): failed = e   # visible retry: its own span
            else: raise
        if failed is None:
            msg = r.choices[0].message; u = r.usage
            cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
            reasoning = getattr(getattr(u, "completion_tokens_details", None), "reasoning_tokens", 0) or 0
            cost_in = ((u.prompt_tokens - cached) * PRICE_IN + cached * PRICE_CACHE) / 1e6
            cost_out = u.completion_tokens * PRICE_OUT / 1e6
            span.set_attribute("gen_ai.response.model", r.model); span.set_attribute("gen_ai.response.id", r.id)
            span.set_attribute("gen_ai.response.finish_reasons", json.dumps([r.choices[0].finish_reason]))
            span.set_attribute("gen_ai.usage.input_tokens", u.prompt_tokens); span.set_attribute("gen_ai.usage.output_tokens", u.completion_tokens)
            span.set_attribute("gen_ai.usage.total_tokens", u.total_tokens); span.set_attribute("gen_ai.usage.cache_read.input_tokens", cached)
            span.set_attribute("gen_ai.usage.reasoning.output_tokens", reasoning)
            span.set_attribute("gen_ai.cost.input_tokens", cost_in); span.set_attribute("gen_ai.cost.output_tokens", cost_out); span.set_attribute("gen_ai.cost.total_tokens", cost_in + cost_out)
            mdict = dict(role="assistant", content=msg.content or "", tool_calls=[dict(id=t.id, type="function", function=dict(name=t.function.name, arguments=t.function.arguments)) for t in (msg.tool_calls or [])])
            span.set_attribute("gen_ai.output.messages", json.dumps([_parts(mdict)]))
            return msg, mdict, dict(input=u.prompt_tokens, output=u.completion_tokens, cached=cached, reasoning=reasoning, cost=cost_in + cost_out)
    return chat(messages, step, attempt + 1)   # v3: the retry gets its own gen_ai.chat span

# ---------------- agent loop ----------------
def run_ticket(text, history=None, conversation_id=None, user_id="demo-customer"):
    """One customer message -> agent run. Returns (reply, history, stats)."""
    max_steps = 10 if VERSION == "v1" else 6
    history = history or [dict(role="system", content=SYSTEM_V1 if VERSION == "v1" else SYSTEM_V2)]
    messages = history + [dict(role="user", content=text)]
    stats = dict(steps=0, tool_calls=0, tool_errors=0, input=0, output=0, cached=0, reasoning=0, cost=0.0, version=VERSION)
    t0 = time.time()
    if conversation_id: sentry_sdk.ai.set_conversation_id(conversation_id)
    sentry_sdk.set_user({"id": user_id})
    sentry_sdk.new_trace()  # one trace per customer message
    with sentry_sdk.start_span(name="handle_ticket", attributes={"sentry.op": "ticket", "app.version": VERSION}) as root:
        stats["trace_id"] = root.trace_id if hasattr(root, "trace_id") else None
        with sentry_sdk.start_span(name=f"invoke_agent {AGENT_NAME}", attributes={
            "sentry.op": "gen_ai.invoke_agent", "gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": AGENT_NAME,
            "gen_ai.request.model": MODEL, "gen_ai.input.messages": json.dumps([dict(role="user", parts=[dict(type="text", content=text)])])}) as agent_span:
            reply = None
            for step in range(max_steps):
                msg, mdict, u = chat(messages, step)
                stats["steps"] += 1
                for k in ("input", "output", "cached", "reasoning", "cost"): stats[k] += u[k]
                messages.append(mdict)
                if not msg.tool_calls:
                    reply = re.sub(r"<think>.*?</think>", "", msg.content or "", flags=re.S).strip(); break
                calls = msg.tool_calls; stats["tool_calls"] += len(calls)
                if V2UP and len(calls) > 1:   # fix: run independent tool calls in parallel
                    with ThreadPoolExecutor(len(calls)) as ex:
                        outs = list(ex.map(lambda c: contextvars.copy_context().run(execute_tool, c, step), calls))
                else:
                    outs = [execute_tool(c, step) for c in calls]
                for o in outs:
                    if '"error"' in o["content"][:12]: stats["tool_errors"] += 1
                messages.extend(outs)
            if reply is None:
                reply = "(agent stopped: step limit reached without a final answer)"; agent_span.status = "error"; agent_span.set_attribute("error.type", "StepLimit")
            agent_span.set_attribute("gen_ai.output.messages", json.dumps([dict(role="assistant", parts=[dict(type="text", content=reply)])]))
            agent_span.set_attribute("gen_ai.usage.input_tokens", stats["input"]); agent_span.set_attribute("gen_ai.usage.output_tokens", stats["output"])
            agent_span.set_attribute("gen_ai.usage.total_tokens", stats["input"] + stats["output"])
        root.set_attribute("app.steps", stats["steps"]); root.set_attribute("app.tool_calls", stats["tool_calls"]); root.set_attribute("app.tool_errors", stats["tool_errors"])
    stats["latency_s"] = round(time.time() - t0, 2)
    return reply, messages, stats
