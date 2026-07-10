#!/usr/bin/env python3
"""Convert a lightspan trace to Chrome Trace Event Format (Perfetto / chrome://tracing).

Usage:
    python3 to_perfetto.py fixtures/eth_call.json                 # -> stdout
    python3 to_perfetto.py fixtures/eth_call.json out.json        # -> file
    python3 to_perfetto.py fixtures/eth_call.json | ...           # pipe

Then open the result at https://ui.perfetto.dev or chrome://tracing.

No dependencies. lightspan v0.1.
"""
import json
import sys

# Map lightspan `kind` -> a Perfetto category (colors group by category).
KIND_CAT = {"root": "root", "net": "net", "cpu": "cpu", "wait": "wait"}


def convert(trace: dict) -> dict:
    if trace.get("lightspan_version") != "0.1":
        sys.stderr.write(
            f"warning: expected lightspan_version 0.1, got "
            f"{trace.get('lightspan_version')!r}\n"
        )

    # Each track becomes a Perfetto "thread" (tid). Preserve declared order.
    tracks = trace.get("tracks") or []
    track_ids = [t["id"] for t in tracks]
    # Include any track referenced by a span but not declared.
    for s in trace.get("spans", []):
        if s["track"] not in track_ids:
            track_ids.append(s["track"])
    tid_of = {tid: i + 1 for i, tid in enumerate(track_ids)}
    label_of = {t["id"]: t.get("label", t["id"]) for t in tracks}

    events = []
    pid = 1

    # Process + thread naming metadata.
    events.append({"ph": "M", "name": "process_name", "pid": pid, "tid": 0,
                   "args": {"name": f"lightspan · {trace.get('client', {}).get('name', 'client')}"}})
    for tid_name, tid in tid_of.items():
        events.append({"ph": "M", "name": "thread_name", "pid": pid, "tid": tid,
                       "args": {"name": label_of.get(tid_name, tid_name)}})

    # One complete ("X") event per span. ns -> microseconds.
    for s in trace.get("spans", []):
        events.append({
            "name": s["name"],
            "cat": KIND_CAT.get(s["kind"], s["kind"]),
            "ph": "X",
            "ts": s["start_ns"] / 1000.0,
            "dur": s["dur_ns"] / 1000.0,
            "pid": pid,
            "tid": tid_of[s["track"]],
            "args": {"kind": s["kind"], "id": s["id"], "parent": s.get("parent"),
                     **(s.get("attrs") or {})},
        })

    return {"traceEvents": events, "displayTimeUnit": "ms"}


def main(argv):
    if len(argv) < 2:
        sys.stderr.write(__doc__)
        return 2
    with open(argv[1]) as f:
        trace = json.load(f)
    out = convert(trace)
    text = json.dumps(out, indent=2)
    if len(argv) >= 3:
        with open(argv[2], "w") as f:
            f.write(text)
        sys.stderr.write(f"wrote {argv[2]}\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
