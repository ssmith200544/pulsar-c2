#!/usr/bin/env python3
"""Benign beacon simulator — a capturable-traffic generator for the Pulsar lab.

WHAT THIS IS
------------
A tiny HTTP client that issues periodic GET requests to a URL you control, on a
jittered timer, so you can capture *real* beacon-like network timing with tcpdump
or Wireshark and feed it to `pulsar detect`.

WHAT THIS IS NOT
----------------
This is NOT command-and-control and NOT malware. It has no command execution, no
persistence, no data collection, and no remote tasking. It is a periodic HTTP
pinger -- functionally identical to a health-check monitor -- whose only purpose is
to put a known, ground-truth beacon rhythm onto the wire so you can test a detector.

Point it only at a listener you run yourself (e.g. `python3 -m http.server 8080`).

Example
-------
    # terminal 1 (the "C2" listener you control):
    python3 -m http.server 8080

    # terminal 2 (the "implant" timing generator):
    python3 beacon_sim.py --url http://127.0.0.1:8080/checkin \
        --period 60 --jitter 0.3 --count 60
"""

from __future__ import annotations

import argparse
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime


def next_sleep(period: float, jitter: float, model: str, rng: random.Random) -> float:
    """One jittered sleep interval, matching Pulsar's generator semantics."""
    if model == "symmetric":       # period +/- jitter%   (e.g. 60s +/-30% -> 42..78s)
        return period * (1.0 + rng.uniform(-jitter, jitter))
    if model == "cobalt":          # jitter only shortens  (e.g. 60s, 30% -> 42..60s)
        return period * (1.0 - rng.uniform(0.0, jitter))
    if model == "additive":        # Sliver style: add up to jitter*period seconds
        return period + rng.uniform(0.0, jitter * period)
    raise ValueError(f"unknown jitter model: {model!r}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Benign HTTP beacon timing generator.")
    p.add_argument("--url", required=True, help="listener URL you control")
    p.add_argument("--period", type=float, default=60.0, help="base sleep seconds")
    p.add_argument("--jitter", type=float, default=0.3, help="jitter fraction 0..1")
    p.add_argument("--model", choices=("symmetric", "cobalt", "additive"),
                   default="symmetric")
    p.add_argument("--count", type=int, default=60, help="number of check-ins")
    p.add_argument("--seed", type=int, default=None, help="seed for reproducible runs")
    p.add_argument("--timeout", type=float, default=5.0, help="per-request timeout")
    args = p.parse_args(argv)

    rng = random.Random(args.seed)
    print(f"# beacon_sim -> {args.url}  period={args.period}s "
          f"jitter={args.jitter:.0%} ({args.model})  count={args.count}", flush=True)

    for i in range(args.count):
        ts = datetime.now().strftime("%H:%M:%S")
        try:
            with urllib.request.urlopen(args.url, timeout=args.timeout) as r:
                status = r.status
        except urllib.error.HTTPError as e:
            status = e.code               # listener reached; 4xx/5xx is still real traffic
        except Exception as e:
            status = f"err:{type(e).__name__}"
        print(f"[{ts}] check-in {i + 1:>4}/{args.count}  status={status}", flush=True)

        if i < args.count - 1:
            sleep_s = next_sleep(args.period, args.jitter, args.model, rng)
            time.sleep(sleep_s)

    return 0


if __name__ == "__main__":
    sys.exit(main())
