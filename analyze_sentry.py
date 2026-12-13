"""Analyse the Sentry run (./run_with_sentry.sh) from the envelopes teed to sentry_run/.
Envelopes that Sentry rejected at ingest (non-2xx in sentry_run/sdk_debug_<v>.log) are dropped, so the numbers match what Sentry received.
Usage: python analyze_sentry.py  -> prints tables, writes summary.json and sentry_run/envelopes_delivered.jsonl"""
import json, re, sys, collections
import analyze
VERS = ("v1", "v2", "v3")
def delivered(out="sentry_run/envelopes_delivered.jsonl"):
    with open(out, "w") as f:
        for v in VERS:
            n, failed = 0, set()
            try:
                for line in open(f"sentry_run/sdk_debug_{v}.log"):
                    if "Sending envelope" in line: n += 1
                    elif re.search(r"Unexpected status code: [^2]", line): failed.add(n)
            except FileNotFoundError: pass
            for i, line in enumerate(open(f"sentry_run/envelopes_{v}.jsonl"), 1):
                if i not in failed: f.write(line)
            if failed: print(f"{v}: dropped envelope(s) #{sorted(failed)} (rejected at ingest)", file=sys.stderr)
    return out
if __name__ == "__main__":
    env = delivered(); runs = [f"sentry_run/runs_{v}.jsonl" for v in VERS]
    analyze.load.__defaults__ = (env,)
    analyze.main(runs)
    analyze.summary(env=env, runs_files=runs, out="summary.json")
    R = [json.loads(l) for f in runs for l in open(f)]
    for v in VERS:
        X = [r for r in R if r["version"] == v]
        print(f"{v}: empty replies {sum(1 for r in X if not r['reply'].strip())}/{len(X)}, step-limit {sum(1 for r in X if 'step limit' in r['reply'])}, replies quoting street address {sum(1 for r in X if 'Harbor Street' in r['reply'])}")
