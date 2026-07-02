"""Frequency-domain beacon scoring with the Lomb-Scargle periodogram.

The idea in one paragraph
-------------------------
A beacon's check-ins form a *point process*: events at times roughly n*P + phase.
To ask "is there a hidden period P here?" we turn the event times into a signal we
can run a periodogram on: we lay a fine time grid over the capture and count how
many check-ins land in each bin. A beacon produces a spike-train count series whose
periodogram has a sharp peak at frequency 1/P; random traffic produces a flat,
peakless spectrum. The Lomb-Scargle periodogram gives us that spectrum *and* an
analytic false-alarm probability (FAP) -- the chance a peak this tall could arise
from noise -- which becomes an explainable confidence score.

Why this beats time-domain dispersion (RITA's MADM): the periodogram locates a
repeating frequency no matter how large the absolute intervals are, so a slow,
jittered beacon that inflates MADM past its threshold still shows a clean spectral
peak here.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from astropy.timeseries import LombScargle

from pulsar.generate import Flow


@dataclass
class BeaconScore:
    """The verdict for one flow."""

    src: str
    dst: str
    dport: int
    n_events: int
    period_s: float        # recovered base period (seconds); nan if not scorable
    frequency: float       # peak frequency (1/s)
    power: float           # Lomb-Scargle power at the peak
    fap: float             # false-alarm probability of that peak (lower = more real)
    score: float           # beacon confidence in [0, 1]  (== 1 - fap, clamped)
    is_beacon: bool
    interval_madm_s: float  # time-domain dispersion, for side-by-side with RITA

    def __str__(self) -> str:
        flag = "BEACON" if self.is_beacon else "  --  "
        return (f"[{flag}] {self.src:>15} -> {self.dst:<15}:{self.dport:<5} "
                f"n={self.n_events:<4} period={self.period_s:8.1f}s "
                f"FAP={self.fap:.2e} score={self.score:.3f} "
                f"(MADM={self.interval_madm_s:.1f}s)")


def _madm(x: np.ndarray) -> float:
    """Median Absolute Deviation about the Median -- the RITA-style dispersion."""
    if x.size == 0:
        return float("nan")
    return float(np.median(np.abs(x - np.median(x))))


def score_timestamps(
    timestamps: np.ndarray,
    *,
    min_events: int = 8,
    fap_threshold: float = 1e-3,
    bins_per_period: int = 4,
    min_cycles: int = 3,
) -> tuple[float, float, float, float, bool]:
    """Score a bare series of event times. Returns (period, freq, power, fap, is_beacon).

    Parameters
    ----------
    min_events
        Fewer check-ins than this and there simply isn't enough signal to trust.
    fap_threshold
        A flow is called a beacon only if its peak's false-alarm probability is
        below this (default 1-in-1000 chance of being noise).
    bins_per_period
        How finely to grid time, expressed as bins per (estimated) period. More
        bins = finer frequency resolution, at the cost of a bigger array.
    min_cycles
        We refuse to claim a period longer than duration / min_cycles: you need to
        see a rhythm repeat a few times before calling it one.
    """
    t = np.sort(np.asarray(timestamps, dtype=float))
    n = t.size
    if n < min_events:
        return float("nan"), float("nan"), 0.0, 1.0, False

    t = t - t[0]                      # shift so the capture starts at zero
    duration = t[-1]
    intervals = np.diff(t)
    if duration <= 0 or intervals.min() <= 0:
        return float("nan"), float("nan"), 0.0, 1.0, False

    # --- turn event times into a uniformly-binned count series -------------
    # Bin width is tied to the typical gap so we get ~`bins_per_period` bins per
    # cycle whether the beacon sleeps for 5 seconds or 50 minutes.
    typical_gap = float(np.median(intervals))
    bin_width = max(typical_gap / bins_per_period, 1e-3)
    edges = np.arange(0.0, duration + bin_width, bin_width)
    if edges.size < 4:
        return float("nan"), float("nan"), 0.0, 1.0, False
    counts, _ = np.histogram(t, bins=edges)
    centers = edges[:-1] + bin_width / 2.0

    if counts.std() == 0:             # nothing varies -> no signal for LS
        return float("nan"), float("nan"), 0.0, 1.0, False

    # --- Lomb-Scargle over a sensible period band --------------------------
    min_period = 2.0 * bin_width              # can't resolve faster than the grid
    max_period = duration / min_cycles        # need a few repeats to believe it
    if max_period <= min_period:
        return float("nan"), float("nan"), 0.0, 1.0, False

    ls = LombScargle(centers, counts)
    frequency, power = ls.autopower(
        minimum_frequency=1.0 / max_period,
        maximum_frequency=1.0 / min_period,
        samples_per_peak=8,
    )
    k = int(np.argmax(power))
    freq_peak = float(frequency[k])
    power_peak = float(power[k])
    period = 1.0 / freq_peak

    # Prefer Baluev's analytic FAP (needs scipy); fall back to the dependency-free
    # naive method so a missing optional library can never silently mislabel a beacon.
    fap = 1.0
    for _method in ("baluev", "naive"):
        try:
            fap = float(ls.false_alarm_probability(power_peak, method=_method))
            break
        except Exception:
            continue
    fap = min(max(fap, 0.0), 1.0)

    is_beacon = (fap < fap_threshold) and (min_period <= period <= max_period)
    return period, freq_peak, power_peak, fap, is_beacon


def score_flow(flow: Flow, **kwargs) -> BeaconScore:
    """Score a Flow object and package the result with metadata."""
    period, freq, power, fap, is_beacon = score_timestamps(flow.timestamps, **kwargs)
    return BeaconScore(
        src=flow.src, dst=flow.dst, dport=flow.dport,
        n_events=int(flow.timestamps.size),
        period_s=period, frequency=freq, power=power, fap=fap,
        score=float(min(max(1.0 - fap, 0.0), 1.0)),
        is_beacon=is_beacon,
        interval_madm_s=_madm(np.diff(np.sort(flow.timestamps))),
    )
