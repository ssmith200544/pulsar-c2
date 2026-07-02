"""End-to-end tests for pcap ingestion via a real (synthetic) .pcap file."""

import numpy as np

from pulsar.generate import generate_beacon, generate_random
from pulsar.pcapio import read_pcap, write_pcap
from pulsar.detect.timing import score_flow


def test_pcap_roundtrip_preserves_beacon(tmp_path):
    beacon = generate_beacon(60.0, 0.2, 200, rng=np.random.default_rng(5),
                             src="10.0.0.50", dst="203.0.113.10", dport=443)
    noise = generate_random(200, mean_gap=45, rng=np.random.default_rng(6),
                            src="10.0.0.77", dst="198.51.100.20", dport=443)
    path = tmp_path / "sample.pcap"
    write_pcap([beacon, noise], str(path))

    flows = read_pcap(str(path), session_gap=2.0, min_events=8)
    # We should recover both conversations as distinct flows.
    keys = {(f.src, f.dst, f.dport) for f in flows}
    assert ("10.0.0.50", "203.0.113.10", 443) in keys
    assert ("10.0.0.77", "198.51.100.20", 443) in keys

    by_src = {f.src: f for f in flows}
    # Roughly the right number of check-ins survived the round trip.
    assert abs(by_src["10.0.0.50"].timestamps.size - 200) <= 5

    beacon_score = score_flow(by_src["10.0.0.50"])
    noise_score = score_flow(by_src["10.0.0.77"])
    assert beacon_score.is_beacon
    assert not noise_score.is_beacon


def test_empty_min_events_filter(tmp_path):
    beacon = generate_beacon(60.0, 0.0, 3, rng=np.random.default_rng(0))
    path = tmp_path / "tiny.pcap"
    write_pcap([beacon], str(path))
    flows = read_pcap(str(path), min_events=8)
    assert flows == []
