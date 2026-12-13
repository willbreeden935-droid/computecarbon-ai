"""Command line:  python -m computecarbon route email --priority carbon"""
import argparse
import json
from .router import recommend, Constraints, compare_strategies
from .estimator import estimate_call
from . import monitor

p = argparse.ArgumentParser(prog="computecarbon")
sub = p.add_subparsers(dest="cmd", required=True)
r = sub.add_parser("route"); r.add_argument("task"); r.add_argument("--quality", default="standard")
r.add_argument("--priority", default="balanced"); r.add_argument("--local-only", action="store_true")
e = sub.add_parser("estimate"); e.add_argument("model"); e.add_argument("--out", type=int, default=500)
e.add_argument("--zone")
sub.add_parser("strategies")
sub.add_parser("monitor")
a = p.parse_args()
if a.cmd == "route":
    print(recommend(a.task, Constraints(quality=a.quality, priority=a.priority, local_only=a.local_only))["explanation"])
elif a.cmd == "estimate":
    print(json.dumps(estimate_call(a.model, 0, a.out, a.zone).to_dict(), indent=2))
elif a.cmd == "strategies":
    for s in compare_strategies({t: 100 for t in ["email", "summarize", "spreadsheet", "research", "finance", "coding", "math"]}):
        print(json.dumps(s))
else:
    for ev in monitor.run_all():
        print(json.dumps(ev))
