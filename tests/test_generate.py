"""Tests for the synthetic generator.

These guard the *ground truth*: if the generator lies, every downstream
evaluation of the detector is meaningless. So we pin its behavior precisely.
"""

import numpy as np

from pulsar.generate import generate_beacon, generate_random


def test_zero_jitter_is_perfectly_periodic():
    flow = generate_beacon(period=60.0, jitter=0.0, count=50)
    intervals = flow.intervals
    # With no jitter, every gap should equal the period (within float noise).
    assert np.allclose(intervals, 60.0)
    assert flow.label == "beacon"


def test_count_is_respected():
    flow = generate_beacon(period=30.0, count=123)
    assert len(flow.timestamps) == 123
    assert len(flow.sizes) == 123


def test_symmetric_jitter_stays_in_bounds():
    rng = np.random.default_rng(0)
    flow = generate_beacon(period=100.0, jitter=0.2, count=500,
                           jitter_model="symmetric", rng=rng)
    # +/-20% of 100s => every gap must fall in [80, 120].
    assert flow.intervals.min() >= 80.0
    assert flow.intervals.max() <= 120.0


def test_cobalt_jitter_only_shortens():
    rng = np.random.default_rng(0)
    flow = generate_beacon(period=100.0, jitter=0.3, count=500,
                           jitter_model="cobalt", rng=rng)
    # Cobalt-style jitter never *exceeds* the base period.
    assert flow.intervals.max() <= 100.0 + 1e-9
    assert flow.intervals.min() >= 70.0


def test_random_flow_is_not_periodic():
    rng = np.random.default_rng(0)
    flow = generate_random(count=500, mean_gap=30.0, rng=rng)
    # A Poisson process has high relative spread; std should be on the order
    # of the mean, unlike a tight beacon.
    assert flow.intervals.std() > 0.5 * flow.intervals.mean()
    assert flow.label == "random"


def test_reproducible_with_seed():
    a = generate_beacon(period=60, jitter=0.3, count=100,
                        rng=np.random.default_rng(42))
    b = generate_beacon(period=60, jitter=0.3, count=100,
                        rng=np.random.default_rng(42))
    assert np.array_equal(a.timestamps, b.timestamps)
