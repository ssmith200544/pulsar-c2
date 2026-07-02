"""Pulsar command-line interface.

    pulsar detect capture.pcap     scan a real capture for beacons
    pulsar demo                    prove the detector on synthetic ground truth
    pulsar gen-pcap out.pcap       write a synthetic capture you can scan
"""

from __future__ import annotations

import argparse
import json
import sys

import numpy as np

from pulsar.detect.timing import score_flow
from pulsar.generate import generate_beacon, generate_random
from pulsar.pcapio import read_pcap, write_pcap


def _cmd_detect(args: argparse.Namespace) -> int:
    flows = read_pcap(args.pcap, session_gap=args.session_gap,
                      min_events=args.min_events)
    if not flows:
        print(f"No scorable conversations in {args.pcap} "
              f"(need >= {args.min_events} check-ins per flow).", file=sys.stderr)
        return 1

    scores = [score_flow(f, min_events=args.min_events,
                         fap_threshold=args.fap_threshold) for f in flows]
    scores.sort(key=lambda s: s.score, reverse=True)

    if args.json:
        print(json.dumps([s.__dict__ for s in scores], default=float, indent=2))
        return 0

    beacons = [s for s in scores if s.is_beacon]
    print(f"Scanned {len(flows)} conversations from {args.pcap}\n"
          f"Flagged {len(beacons)} beacon(s) (FAP < {args.fap_threshold:g}):\n")
    for s in scores[: args.top]:
        print(s)
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    rng = np.random.default_rng(args.seed)
    flows = [
        generate_beacon(60,  0.00, 300, rng=rng),
        generate_beacon(60,  0.30, 300, rng=rng),
        generate_beacon(600, 0.30, 300, rng=rng),   # the slow/jittered one RITA misses
        generate_random(300, mean_gap=60, rng=rng),
    ]
    print("Scoring synthetic flows with known ground truth:\n")
    for f in flows:
        print(score_flow(f))
    print("\nNote the 600s/30% beacon: interval MADM is far above RITA's ~30s cutoff,")
    print("yet Lomb-Scargle recovers its period with a tiny false-alarm probability.")
    return 0


def _cmd_gen_pcap(args: argparse.Namespace) -> int:
    rng = np.random.default_rng(args.seed)
    flows = [
        generate_beacon(args.period, args.jitter, args.count, rng=rng,
                        src="10.0.0.50", dst="203.0.113.10", dport=443),
        generate_random(args.count, mean_gap=args.period, rng=rng,
                        src="10.0.0.77", dst="198.51.100.20", dport=443),
    ]
    write_pcap(flows, args.out)
    print(f"Wrote {args.out}: one {args.period}s/{args.jitter:.0%} beacon + one random flow.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pulsar", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("detect", help="scan a pcap for beacons")
    d.add_argument("pcap")
    d.add_argument("--session-gap", type=float, default=2.0,
                   help="seconds of silence that separate two check-ins (default 2)")
    d.add_argument("--min-events", type=int, default=8,
                   help="minimum check-ins before a flow is scorable (default 8)")
    d.add_argument("--fap-threshold", type=float, default=1e-3,
                   help="max false-alarm probability to call a flow a beacon")
    d.add_argument("--top", type=int, default=25, help="rows to print (default 25)")
    d.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    d.set_defaults(func=_cmd_detect)

    m = sub.add_parser("demo", help="prove the detector on synthetic ground truth")
    m.add_argument("--seed", type=int, default=7)
    m.set_defaults(func=_cmd_demo)

    g = sub.add_parser("gen-pcap", help="write a synthetic capture to scan")
    g.add_argument("out")
    g.add_argument("--period", type=float, default=60.0)
    g.add_argument("--jitter", type=float, default=0.3)
    g.add_argument("--count", type=int, default=300)
    g.add_argument("--seed", type=int, default=7)
    g.set_defaults(func=_cmd_gen_pcap)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
