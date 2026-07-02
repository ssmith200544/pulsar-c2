"""Tests for the Lomb-Scargle beacon scorer."""

import numpy as np

from pulsar.generate import generate_beacon, generate_random
from pulsar.detect.timing import score_flow, score_timestamps


def test_recovers_clean_period():
    f = generate_beacon(60.0, 0.0, 300, rng=np.random.default_rng(1))
    s = score_flow(f)
    assert s.is_beacon
    assert abs(s.period_s - 60.0) < 3.0          # within a few seconds
    assert s.fap < 1e-6


def test_catches_slow_jittered_beacon_that_madm_misses():
    # This is the headline case: MADM-based scoring would reject it.
    f = generate_beacon(600.0, 0.30, 300, rng=np.random.default_rng(7))
    s = score_flow(f)
    assert s.interval_madm_s > 30.0              # RITA's cutoff -> it would be missed
    assert s.is_beacon                           # ...but Lomb-Scargle catches it
    assert abs(s.period_s - 600.0) < 60.0        # within ~10%


def test_random_traffic_is_not_flagged():
    f = generate_random(300, mean_gap=60, rng=np.random.default_rng(3))
    s = score_flow(f)
    assert not s.is_beacon
    assert s.fap > 1e-2


def test_too_few_events_is_unscorable():
    f = generate_beacon(60.0, 0.1, count=5, rng=np.random.default_rng(0))
    s = score_flow(f, min_events=8)
    assert not s.is_beacon
    assert np.isnan(s.period_s)


def test_score_timestamps_returns_low_fap_for_beacon():
    f = generate_beacon(120.0, 0.15, 200, rng=np.random.default_rng(9))
    period, freq, power, fap, is_beacon = score_timestamps(f.timestamps)
    assert is_beacon
    assert fap < 1e-3
    assert abs(period - 120.0) < 15.0
