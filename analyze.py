"""Reads the span envelopes the SDK sent (teed to envelopes.jsonl) and prints per-version tables.
These are the same spans Sentry ingests (gen_ai.chat / gen_ai.execute_tool / gen_ai.invoke_agent)."""
import json, sys, collections, statistics as st
def load(env="envelopes.jsonl"):
    spans = []
    for line in open(env):
        d = json.loads(line)
        if d["type"] != "span": continue
        for it in d["payload"]["items"]:
            a = {k: v["value"] for k, v in it["attributes"].items()}
            spans.append(dict(trace=it["trace_id"], id=it["span_id"], parent=it.get("parent_span_id"), name=it["name"], status=it["status"],
                              dur=it["end_timestamp"] - it["start_timestamp"], start=it["start_timestamp"], a=a))
    return spans
def per_trace(spans):
    tr = collections.defaultdict(list)
    for s in spans: tr[s["trace"]].append(s)
    rows = {}
    for t, ss in tr.items():
        root = [s for s in ss if s["name"] == "handle_ticket"]
        if not root: continue
        chats = [s for s in ss if s["a"].get("sentry.op") == "gen_ai.chat"]; tools = [s for s in ss if s["a"].get("sentry.op") == "gen_ai.execute_tool"]
        g = lambda k, L=chats: sum(s["a"].get(k, 0) for s in L)
        rows[t] = dict(trace=t, version=root[0]["a"].get("app.version"), latency=root[0]["dur"], chats=len(chats), tools=len(tools),
                       tool_errors=sum(1 for s in tools if s["status"] == "error"), tool_time=sum(s["dur"] for s in tools), llm_time=sum(s["dur"] for s in chats),
                       inp=g("gen_ai.usage.input_tokens"), out=g("gen_ai.usage.output_tokens"), cached=g("gen_ai.usage.cache_read.input_tokens"),
                       reason=g("gen_ai.usage.reasoning.output_tokens"), cost=g("gen_ai.cost.total_tokens"),
                       tool_result_chars=sum(s["a"].get("app.tool.result_chars", 0) for s in tools),
                       tool_names=[s["a"].get("gen_ai.tool.name") for s in sorted(tools, key=lambda s: s["start"])], spans=ss)
    return rows
def main(runs_files):
    rows = per_trace(load())
    runs = {}
    for f in runs_files:
        for line in open(f):
            r = json.loads(line); runs[r["trace_id"]] = r
    by = collections.defaultdict(list)
    for t, r in rows.items():
        run = runs.get(t); r["scenario"] = run["scenario"] if run else "?"; by[r["version"]].append(r)
    for v in sorted(by):
        R = by[v]; n = len(R)
        print(f"\n== {v}: {n} agent runs")
        m = lambda k: sum(r[k] for r in R) / n
        print(f"avg latency {m('latency'):.2f}s | p95 {sorted(r['latency'] for r in R)[int(0.95*(n-1))]:.2f}s | LLM calls {m('chats'):.2f} | tool calls {m('tools'):.2f} | tool errors {sum(r['tool_errors'] for r in R)} total")
        print(f"avg input tok {m('inp'):.0f} (cached {m('cached'):.0f}) | avg output tok {m('out'):.0f} | avg cost ${m('cost'):.5f} | total cost ${sum(r['cost'] for r in R):.4f} | avg tool-result chars {m('tool_result_chars'):.0f}")
        print(f"avg time in LLM {m('llm_time'):.2f}s | avg time in tools {m('tool_time'):.2f}s")
        print("scenario                      n  lat(avg)  llm  tools  err  in_tok  out_tok  cost$")
        sc = collections.defaultdict(list)
        for r in R: sc[r["scenario"]].append(r)
        for k, L in sorted(sc.items()):
            a = lambda key: sum(x[key] for x in L) / len(L)
            print(f"{k:28s} {len(L):2d} {a('latency'):8.2f} {a('chats'):5.1f} {a('tools'):5.1f} {a('tool_errors'):4.1f} {a('inp'):7.0f} {a('out'):7.0f} {a('cost'):.5f}")
        tl = collections.defaultdict(list)
        for r in R:
            for s in r["spans"]:
                if s["a"].get("sentry.op") == "gen_ai.execute_tool": tl[s["a"]["gen_ai.tool.name"]].append(s)
        print("tool            calls  avg_s  max_s  errors  avg_result_chars")
        for k, L in sorted(tl.items()):
            print(f"{k:15s} {len(L):5d} {sum(s['dur'] for s in L)/len(L):6.2f} {max(s['dur'] for s in L):6.2f} {sum(1 for s in L if s['status']=='error'):6d} {sum(s['a'].get('app.tool.result_chars',0) for s in L)/len(L):10.0f}")
if __name__ == "__main__":
    main(sys.argv[1:] or ["runs_v1.jsonl", "runs_v2.jsonl"])

def summary(env="envelopes.jsonl", runs_files=("runs_v1.jsonl", "runs_v2.jsonl", "runs_v3.jsonl"), out="summary.json"):
    rows = per_trace(load(env)); runs = {}
    for f in runs_files:
        for line in open(f):
            r = json.loads(line); runs[r["trace_id"]] = r
    S = {}
    for v in ("v1", "v2", "v3"):
        R = [r for r in rows.values() if r["version"] == v]
        if not R: continue
        n = len(R); ch = [s for r in R for s in r["spans"] if s["a"].get("sentry.op") == "gen_ai.chat"]
        o = sum(s["a"]["gen_ai.usage.output_tokens"] for s in ch); rs = sum(s["a"]["gen_ai.usage.reasoning.output_tokens"] for s in ch)
        d = sorted(r["latency"] for r in R); cd = sorted(s["dur"] for s in ch)
        S[v] = dict(runs=n, avg_latency=sum(d) / n, p95_latency=d[int(0.95 * (n - 1))], avg_llm_calls=sum(r["chats"] for r in R) / n, avg_tool_calls=sum(r["tools"] for r in R) / n,
                    tool_errors=sum(r["tool_errors"] for r in R), avg_input=sum(r["inp"] for r in R) / n, avg_output=sum(r["out"] for r in R) / n, avg_cost=sum(r["cost"] for r in R) / n,
                    total_cost=sum(r["cost"] for r in R), reasoning_share=rs / o, avg_tool_result_chars=sum(r["tool_result_chars"] for r in R) / n,
                    length_truncated=sum(1 for s in ch if s["a"]["gen_ai.response.finish_reasons"] == '["length"]'), max_chat_s=cd[-1], median_chat_s=cd[len(cd) // 2], scen={})
        sc = collections.defaultdict(list)
        for r in R: sc[runs[r["trace"]]["scenario"]].append(r)
        for k, L in sc.items():
            S[v]["scen"][k] = dict(n=len(L), latency=sum(x["latency"] for x in L) / len(L), tools=sum(x["tools"] for x in L) / len(L), errors=sum(x["tool_errors"] for x in L) / len(L), cost=sum(x["cost"] for x in L) / len(L), steps=sum(x["chats"] for x in L) / len(L))
    json.dump(S, open(out, "w"), indent=1); return S
