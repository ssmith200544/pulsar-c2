"""PCAP input/output.

read_pcap  : real capture  -> list[Flow]  (group packets into check-in events)
write_pcap : generated flows -> a real .pcap file (for tests and offline demos)

Turning a raw capture into "check-in events"
--------------------------------------------
A single beacon check-in is usually several packets (SYN, data, ACKs...). For
period detection we care about *when each check-in started*, not every packet. So
we group packets of the same conversation (src -> dst:port) and start a new
"session" whenever there's a quiet gap larger than `session_gap` seconds. Each
session's start time becomes one event in the flow's timestamp series.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
from scapy.all import IP, TCP, UDP, Ether, PcapReader, Raw, wrpcap

from pulsar.generate import Flow

_ETHER_IP_TCP_OVERHEAD = 54  # bytes of Ether+IP+TCP headers (approx)


def read_pcap(
    path: str,
    *,
    session_gap: float = 2.0,
    min_events: int = 2,
) -> list[Flow]:
    """Parse a capture into per-conversation flows of check-in events."""
    # key = (src, dst, proto, dport) -> list of (timestamp, frame_size)
    buckets: dict[tuple, list[tuple[float, int]]] = defaultdict(list)

    with PcapReader(path) as reader:
        for pkt in reader:
            if IP not in pkt:
                continue
            ip = pkt[IP]
            if TCP in pkt:
                proto, dport = "tcp", int(pkt[TCP].dport)
            elif UDP in pkt:
                proto, dport = "udp", int(pkt[UDP].dport)
            else:
                continue
            buckets[(ip.src, ip.dst, proto, dport)].append((float(pkt.time), len(pkt)))

    flows: list[Flow] = []
    for (src, dst, proto, dport), rows in buckets.items():
        rows.sort(key=lambda r: r[0])
        times = np.array([r[0] for r in rows])
        sizes = np.array([r[1] for r in rows], dtype=float)

        # --- sessionize: split where the inter-packet gap exceeds session_gap ---
        gaps = np.diff(times)
        breaks = np.where(gaps > session_gap)[0]  # index i means new session at i+1
        starts = np.concatenate(([0], breaks + 1))
        ends = np.concatenate((breaks + 1, [len(times)]))

        sess_start_times = times[starts]
        sess_sizes = np.array([sizes[s:e].sum() for s, e in zip(starts, ends)])

        if sess_start_times.size < min_events:
            continue
        flows.append(Flow(
            src=src, dst=dst, dport=dport, proto=proto,
            timestamps=sess_start_times, sizes=sess_sizes, label="observed",
        ))
    return flows


def write_pcap(flows: list[Flow], path: str) -> None:
    """Serialize generated flows into a real .pcap (one SYN packet per event).

    This lets us test the full ingest->score pipeline against an actual file, and
    lets you produce a demo capture with zero downloads and known ground truth.
    """
    packets = []
    for i, flow in enumerate(flows):
        base_sport = 40000 + i * 137
        for j, (ts, size) in enumerate(zip(flow.timestamps, flow.sizes)):
            pkt = (Ether()
                   / IP(src=flow.src, dst=flow.dst)
                   / TCP(sport=(base_sport + j) % 65535 or 1024,
                         dport=flow.dport, flags="S"))
            pad = int(size) - _ETHER_IP_TCP_OVERHEAD
            if pad > 0:
                pkt = pkt / Raw(b"\x00" * pad)
            pkt.time = float(ts)
            packets.append(pkt)
    packets.sort(key=lambda p: p.time)
    wrpcap(path, packets)
