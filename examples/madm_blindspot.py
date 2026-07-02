import numpy as np
from pulsar.generate import generate_beacon, generate_random

def madm(x):
    """Median Absolute Deviation about the Median -- RITA's dispersion measure."""
    return np.median(np.abs(x - np.median(x)))

rng = np.random.default_rng(7)

cases = [
    ("clean beacon  (60s, jitter 0%)",  generate_beacon(60, 0.00, 300, rng=rng)),
    ("jittery beacon(60s, jitter 30%)", generate_beacon(60, 0.30, 300, rng=rng)),
    ("SLOW+jittery  (600s, jitter 30%)",generate_beacon(600,0.30, 300, rng=rng)),
    ("random traffic (no period)",      generate_random(300, mean_gap=60, rng=rng)),
]

print(f"{'flow':<34}{'mean gap':>10}{'std':>9}{'MADM':>9}   RITA verdict")
print("-"*84)
for name, f in cases:
    iv = f.intervals
    m = madm(iv)
    # RITA zeroes the timing score once interval MADM exceeds ~30 seconds.
    verdict = "MISSED (MADM>30s)" if m > 30 else "caught"
    if f.label == "random":
        verdict = "correctly ignored" if m > 30 else "(low MADM)"
    print(f"{name:<34}{iv.mean():>10.1f}{iv.std():>9.1f}{m:>9.1f}   {verdict}")
