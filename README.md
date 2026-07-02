# Pulsar

**Spectral detection of C2 beacons — catching the periodic signals that time-domain tools miss.**

![CI](https://github.com/ssmith200544/pulsar-c2/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

CSC-842 Tool 3 · Theme: *Reverse Engineering & Adversary Tradecraft*

Pulsar reads a packet capture, groups it into conversations, and uses the **Lomb-Scargle
periodogram** to recover the hidden period of any host that is "beaconing" to a command-and-control
server — including slow, high-jitter beacons that defeat the dispersion-based scoring used by
existing tools.

---

## The problem

Command-and-control (C2) implants "beacon": they phone home on a schedule to ask for tasking.
That schedule is the tell. If a host contacts the same external address every 60 seconds, hour
after hour, that regularity is deeply unlike human-driven traffic and is one of the most reliable
behavioral indicators of a compromise — it survives encryption, proxying, and domain rotation,
because you don't need to see *what* is being said to notice the *rhythm*.

Modern adversaries know this, so they fight the rhythm with **jitter**: frameworks such as Cobalt
Strike and Sliver randomize each sleep interval (e.g., "60 seconds ± 30%") to blur the pattern.

## Why existing tooling misses jittered beacons

The reference tool in this space, [RITA](https://github.com/activecm/rita), scores beacons in the
**time domain** using dispersion statistics (Median Absolute Deviation about the Median, plus
skewness) on the raw inter-arrival times. When jitter is small the intervals cluster tightly and
the score is high. But as the base sleep grows and jitter increases, the absolute spread of the
intervals grows with it — and the dispersion measure crosses the threshold that marks traffic as
"not a beacon," even though the traffic is still perfectly periodic. The demo
(`examples/madm_blindspot.py`) shows a 600s / 30% beacon whose interval MADM is ~92s, far above the
~30s cutoff: a real beacon, scored as benign.

## The approach

Pulsar attacks the same signal from the **frequency domain**. Instead of asking "how tightly do the
intervals cluster?", it lays a fine time grid over the capture, counts check-ins per bin, and asks
"is there a repeating frequency buried in here?" using the **Lomb-Scargle periodogram** — the
standard technique in astronomy for recovering periodic signals from unevenly sampled, gap-ridden
time series (finding a star's rotation period from scattered brightness measurements is the same
shape of problem as finding a beacon's sleep from scattered check-ins).

Lomb-Scargle recovers the base period regardless of how slow or jittered the signal is, because it
fits candidate frequencies across the whole series rather than measuring the spread of adjacent
gaps. It also yields an analytic **false-alarm probability** (FAP), so the confidence score is
explainable ("a peak this tall would arise from noise less than X% of the time") rather than an
opaque 0-1.

**Novelty.** Lomb-Scargle is ubiquitous in astronomy but, to the author's knowledge, is not
packaged into any mainstream C2 beacon detector — the field relies on time-domain dispersion. The
contribution is (1) transferring that frequency-domain method to beacon detection, and (2)
validating it against a synthetic generator with known ground truth, demonstrating detection of the
slow/high-jitter beacons that dispersion-based scoring misses.

## How it works

```
   .pcap  --->  ingest  --->  flows  --->  Lomb-Scargle  --->  scored beacon
 (capture)    (sessionize    (per src->dst   scorer            candidates + FAP
              packets)        check-in times)  (detect/timing)
```

1. **Ingest** (`pcapio.read_pcap`) — group packets into conversations (`src -> dst:port`) and split
   each into check-in "sessions" wherever there is a quiet gap, yielding a series of check-in times.
2. **Score** (`detect/timing.score_flow`) — bin the check-in times into a count series, run the
   Lomb-Scargle periodogram, recover the dominant period, and compute its false-alarm probability.
3. **Report** (`cli`) — rank conversations by beacon confidence; the score carries the recovered
   period, the FAP, and the time-domain MADM side-by-side so you can see what dispersion scoring
   would have concluded.

The **synthetic generator** (`generate.py`) underpins testing: it produces beacon and non-beacon
flows with configurable period, jitter, and jitter model (symmetric or Cobalt-Strike-style), giving
ground truth to validate and calibrate the detector without ever handling malware.

## Installation

Requires Python 3.10+. From the project root:

```bash
python -m venv .venv
# Windows PowerShell:  .\.venv\Scripts\Activate.ps1
# Linux/macOS:         . .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

(If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`
once in that terminal.)

## Usage

Prove the detector on synthetic ground truth — no capture needed:

```bash
pulsar demo
```

```
[BEACON]  10.0.0.50 -> 203.0.113.10 :443  n=300 period=   60.0s FAP=3.9e-279 score=1.000 (MADM=0.0s)
[BEACON]  10.0.0.50 -> 203.0.113.10 :443  n=300 period=   61.0s FAP=5.5e-04  score=0.999 (MADM=8.6s)
[BEACON]  10.0.0.50 -> 203.0.113.10 :443  n=300 period=  591.6s FAP=8.3e-05  score=1.000 (MADM=91.8s)
[  --  ]  10.0.0.77 -> 198.51.100.20:443  n=300 period=   93.6s FAP=1.0e+00  score=0.000 (MADM=30.3s)
```

The third row is the point: interval MADM (91.8s) is far above RITA's ~30s cutoff, yet Lomb-Scargle
recovers the period with a tiny false-alarm probability.

Scan a real capture:

```bash
pulsar detect capture.pcap                 # ranked table
pulsar detect capture.pcap --json          # machine-readable
pulsar detect capture.pcap --min-events 5 --session-gap 5
```

Generate a synthetic capture to scan (known ground truth, zero downloads):

```bash
pulsar gen-pcap sample.pcap --period 600 --jitter 0.3 --count 300
pulsar detect sample.pcap
```

**Trying it on genuine C2 traffic:** download a capture from
[malware-traffic-analysis.net](https://malware-traffic-analysis.net) (zip password is `infected`)
or the [CTU-13 / Stratosphere IPS](https://www.stratosphereips.org/datasets-ctu13) botnet datasets,
unzip, and run `pulsar detect` on it. Captures must span several beacon cycles to be scorable; tune
`--min-events` and `--session-gap` for short or noisy captures. Never commit captures — they are
git-ignored by default.

## Testing

```bash
pytest -q      # 13 tests: generator ground truth, scorer accuracy, pcap round-trip
```

CI runs the suite on Python 3.10-3.12 on every push.

## Project layout

```
pulsar/
├── src/pulsar/
│   ├── generate.py         # synthetic beacon/background traffic generator
│   ├── pcapio.py           # read_pcap (sessionize) + write_pcap (synthesize)
│   ├── detect/
│   │   └── timing.py       # Lomb-Scargle beacon scorer
│   └── cli.py              # pulsar detect / demo / gen-pcap
├── tests/                  # generator, scorer, and end-to-end pcap tests
├── examples/madm_blindspot.py
├── .github/workflows/ci.yml
├── pyproject.toml
└── README.md
```

## Roadmap

- [x] **Milestone 1a** — synthetic beacon generator + tests + motivating demo
- [x] **Milestone 1b** — Lomb-Scargle scorer, PCAP ingestion, `pulsar detect` CLI
- [ ] **Milestone 2** — multi-signal fusion (size consistency, JA3/TLS, long connections) + DNS-tunneling analyzer
- [ ] **Milestone 3** — Suricata/Splunk detection output, baseline suppression, packaging, evaluation

## References

- RITA — Real Intelligence Threat Analytics (Active Countermeasures)
- VanderPlas, J. — *Understanding the Lomb-Scargle Periodogram* (2018)
- Astropy `timeseries.LombScargle`
- Stratosphere IPS CTU-13 botnet dataset; malware-traffic-analysis.net (Brad Duncan)

## License

MIT — see [LICENSE](LICENSE). *(Confirm the copyright holder name before publishing.)*

---

*Author: Scott Smith · CSC-842, Dakota State University*
