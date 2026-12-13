"""Draws a span waterfall from the envelopes the SDK produced (local rendering, NOT a Sentry screenshot)."""
import json, sys
from PIL import Image, ImageDraw, ImageFont
import analyze
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"; FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
COL = {"gen_ai.chat": (129, 140, 248), "gen_ai.execute_tool": (79, 209, 197), "gen_ai.invoke_agent": (232, 168, 124), "ticket": (120, 130, 150)}
def render(trace_id, rows, title, out, W=1600):
    ss = sorted([s for s in rows[trace_id]["spans"] if s["a"].get("sentry.op") in COL], key=lambda s: (s["start"], s["parent"] is not None))
    t0 = min(s["start"] for s in ss); T = max(s["start"] + s["dur"] for s in ss) - t0
    rowh = 30; H = 120 + rowh * len(ss) + 40; img = Image.new("RGB", (W, H), (11, 16, 32)); d = ImageDraw.Draw(img)
    f = ImageFont.truetype(F, 17); fb = ImageFont.truetype(FB, 30); fs = ImageFont.truetype(F, 20)
    d.text((30, 20), title, font=fb, fill=(240, 244, 255))
    d.text((30, 66), f"total {T:.1f}s  |  {sum(1 for s in ss if s['a']['sentry.op']=='gen_ai.chat')} model calls  |  {sum(1 for s in ss if s['a']['sentry.op']=='gen_ai.execute_tool')} tool calls  |  red = span status error", font=fs, fill=(170, 180, 200))
    x0, x1 = 520, W - 40
    for i, s in enumerate(ss):
        y = 110 + i * rowh; op = s["a"]["sentry.op"]
        lab = s["name"][:48]; d.text((30, y + 4), lab, font=f, fill=(210, 216, 235))
        xa = x0 + (s["start"] - t0) / T * (x1 - x0); xb = max(xa + 3, x0 + (s["start"] + s["dur"] - t0) / T * (x1 - x0))
        c = (240, 90, 90) if s["status"] == "error" else COL[op]
        d.rectangle([xa, y + 3, xb, y + rowh - 5], fill=c)
        d.text((min(xb + 6, W - 90), y + 4), f"{s['dur']:.1f}s", font=f, fill=(255, 255, 255))
    img.save(out)
if __name__ == "__main__":
    import glob
    rows = analyze.per_trace(analyze.load("envelopes.jsonl"))
    runs = {}
    for f_ in glob.glob("runs_v*.jsonl"):
        for l in open(f_):
            r = json.loads(l); runs[r["trace_id"]] = r
    for scen, ver, out in [("flaky_carrier_swiftpost", "v1", "flaky_v1"), ("flaky_carrier_swiftpost", "v2", "flaky_v2"), ("stock_question", "v1", "stock_v1"), ("stock_question", "v2", "stock_v2")]:
        t = [r for r in runs.values() if r["scenario"] == scen and r["version"] == ver and r["rep"] == 0 and r["turn"] == 0][0]["trace_id"]
        render(t, rows, f"{scen} ({ver}) - {rows[t]['latency']:.1f}s, ${rows[t]['cost']:.5f}", f"../local_figures/{out}.png")
        print(out, t)
