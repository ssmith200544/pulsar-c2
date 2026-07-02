"""
Synthetic beacon traffic generator.

Why this module exists
----------------------
You can't easily get labeled malicious PCAPs, and you certainly can't get a knob
to dial a beacon's jitter up and down on demand. So before we build the
*detector*, we build a *generator* that produces traffic whose ground truth we
already know. That lets us (a) unit-test the detector, (b) calibrate its
thresholds, and (c) prove it catches the high-jitter beacons that the standard
RITA-style approach misses.

For our purposes a network "conversation" is reduced to just two things:
  - timestamps : when the implant phoned home (a list of clock times)
  - sizes      : how many bytes each check-in carried
That's all the timing/size detectors actually need, so that's all we model here.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Flow:
    """One src -> dst conversation, reduced to what the detector cares about."""

    src: str
    dst: str
    dport: int
    proto: str = "tcp"
    # numpy arrays so the math downstream stays fast and vectorized
    timestamps: np.ndarray = field(default_factory=lambda: np.array([]))
    sizes: np.ndarray = field(default_factory=lambda: np.array([]))
    label: str = "unknown"  # ground-truth tag: "beacon" / "benign-periodic" / "random"

    @property
    def intervals(self) -> np.ndarray:
        """Seconds between consecutive connections (the time-delta series).

        np.diff([t0, t1, t2]) -> [t1-t0, t2-t1]. This is the series every
        time-based beacon detector studies.
        """
        return np.diff(self.timestamps)


def generate_beacon(
    period: float,
    jitter: float = 0.0,
    count: int = 200,
    start: float = 0.0,
    base_size: int = 512,
    size_jitter: int = 0,
    task_prob: float = 0.0,
    task_size: int = 4096,
    jitter_model: str = "symmetric",
    rng: np.random.Generator | None = None,
    src: str = "10.0.0.50",
    dst: str = "203.0.113.10",
    dport: int = 443,
) -> Flow:
    """Build one beaconing flow with known ground truth.

    Parameters
    ----------
    period
        The implant's base sleep, in seconds (60 = check in roughly every minute).
    jitter
        Fraction of the period to randomize, 0.0-1.0. 0.30 means +/-30%.
    count
        How many check-ins to generate.
    jitter_model
        "symmetric" -> each sleep lands in [period*(1-j), period*(1+j)].
        "cobalt"    -> Cobalt Strike style: jitter only ever *shortens* the
                       sleep, so each sleep lands in [period*(1-j), period].
    task_prob
        Probability that any given check-in carries a real task response, which
        shows up as a size spike instead of the usual tiny "any tasks? no" packet.
    """
    rng = rng or np.random.default_rng()

    # --- timing -------------------------------------------------------------
    # We build the *gaps* between check-ins first, then add them up to get
    # absolute clock times. Each gap is the base period nudged by jitter.
    if jitter_model == "symmetric":
        deltas = period * (1.0 + rng.uniform(-jitter, jitter, size=count))
    elif jitter_model == "cobalt":
        deltas = period * (1.0 - rng.uniform(0.0, jitter, size=count))
    else:
        raise ValueError(f"unknown jitter_model: {jitter_model!r}")

    # cumsum turns [g0, g1, g2, ...] into [g0, g0+g1, g0+g1+g2, ...]
    timestamps = start + np.cumsum(deltas)

    # --- sizes --------------------------------------------------------------
    # Most check-ins are about the same small size. A beacon "heartbeat" is
    # boringly consistent; that consistency is itself a detection signal later.
    if size_jitter:
        noise = rng.integers(-size_jitter, size_jitter + 1, size=count)
        sizes = (base_size + noise).astype(float)
    else:
        sizes = np.full(count, float(base_size))

    # Occasionally the server actually hands back a task -> a size spike.
    if task_prob > 0:
        is_task = rng.random(count) < task_prob
        sizes[is_task] = task_size

    return Flow(
        src=src, dst=dst, dport=dport, proto="tcp",
        timestamps=timestamps, sizes=sizes, label="beacon",
    )


def generate_random(
    count: int = 200,
    start: float = 0.0,
    mean_gap: float = 30.0,
    base_size: int = 512,
    size_spread: int = 800,
    rng: np.random.Generator | None = None,
    src: str = "10.0.0.77",
    dst: str = "198.51.100.20",
    dport: int = 443,
) -> Flow:
    """Build a NON-beaconing flow: bursty, human-ish traffic with NO period.

    We draw gaps from an exponential distribution. Exponential inter-arrivals
    are the signature of a Poisson process -- the mathematical model of "events
    that happen at random, independently." This is our negative control: the
    detector should score this LOW. If it lights up on this, it's producing
    false positives.
    """
    rng = rng or np.random.default_rng()
    deltas = rng.exponential(mean_gap, size=count)
    timestamps = start + np.cumsum(deltas)
    sizes = np.clip(
        base_size + rng.integers(-size_spread, size_spread + 1, size=count),
        40, None,
    ).astype(float)
    return Flow(
        src=src, dst=dst, dport=dport, proto="tcp",
        timestamps=timestamps, sizes=sizes, label="random",
    )
