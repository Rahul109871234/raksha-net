"""Security-aware vs performance-only UPF selection, driven by REAL handshake verification.

Three UPFs, each behind its own LinkServer + FaultProxy (real X25519+ML-KEM-768, Ed25519+ML-DSA-65).
Every UPF is re-keyed every REKEY ticks; the verifier outcome feeds CryptoTrust. Telemetry is
emulated (latency / loss with noise). One tick = 100 ms emulated time.

Timeline (ticks)
  160-400  UPF-1 (fastest) suffers an on-path downgrade attack. Telemetry stays perfect.
  300-450  UPF-2 is behaviourally compromised (anomalous traffic pattern, e.g. mirroring /
           selective drop; PDR dips only to ~0.97) while its crypto stays valid.
  500      UPF-3 has one benign rekey timeout (must NOT cause a flap).

Modes compared
  latency       pick lowest latency (performance-only baseline)
  telemetry_ai  multi-criteria score with behavioural trust (RAKSHA-NET before this work)
  crypto_gate   only verified-PQ nodes eligible, no behavioural trust (PQC-migration-only tools)
  raksha        crypto gate + min(behavioural, crypto) trust (this work)

Ground truth
  crypto-exposed tick   : active UPF's most recent rekey failed verification
  behaviour-compromised : active UPF is UPF-2 inside its loss window

    python scripts/run_security_routing.py --seeds 10
"""
import argparse
import contextlib
import csv
import io
import os
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from migration.crypto_trust import CryptoTrust, Selector  # noqa: E402
from migration.link import HandshakeError, LinkServer, client_connect  # noqa: E402
from migration.policy import CLASSICAL, HYBRID, Policy  # noqa: E402
from migration.proxy import BLACKHOLE, DOWNGRADE, PASS, FaultProxy  # noqa: E402

T, REKEY = 600, 25
NODES = {"UPF-1": 35.0, "UPF-2": 48.0, "UPF-3": 60.0}
MODES = ["latency", "telemetry_ai", "crypto_gate", "raksha"]


def rekey(upf, proxy):
    try:
        s = client_connect(proxy.addr, Policy(min_profile=HYBRID), upf.pub, offer=[HYBRID, CLASSICAL], timeout=0.3)
        s.close()
        return True, None
    except HandshakeError as e:
        return False, e.code
    except (OSError, TimeoutError, ConnectionError):
        return False, "TIMEOUT"


def run_seed(seed):
    rng = random.Random(seed)
    servers = {n: LinkServer(Policy(min_profile=CLASSICAL)) for n in NODES}  # lenient server: client must defend
    proxies = {n: FaultProxy(servers[n].addr) for n in NODES}
    ct = CryptoTrust()
    sels = {m: Selector(NODES, m) for m in MODES}
    last_ok = {n: True for n in NODES}
    beh = {n: 1.0 for n in NODES}
    acc = {m: {"exposed": 0, "beh_bad": 0, "lat": [], "pdr": []} for m in MODES}
    detect_tick = None
    offsets = {n: i * 8 for i, n in enumerate(NODES)}
    for n in NODES:  # initial verified sessions
        ok, code = rekey(servers[n], proxies[n]); ct.observe(n, ok, code); last_ok[n] = ok
    for t in range(T):
        proxies["UPF-1"].mode = DOWNGRADE if 160 <= t < 400 else PASS
        for n in NODES:
            if (t + offsets[n]) % REKEY == 0:
                if n == "UPF-3" and t == 500 - (500 + offsets[n]) % REKEY:
                    proxies[n].mode = BLACKHOLE
                ok, code = rekey(servers[n], proxies[n])
                if n == "UPF-3":
                    proxies[n].mode = PASS
                ct.observe(n, ok, code)
                if code != "TIMEOUT":
                    last_ok[n] = ok
                if n == "UPF-1" and not ok and detect_tick is None and t >= 160:
                    detect_tick = t
        ct.tick()
        tel = {}
        for n, base in NODES.items():
            bad = n == "UPF-2" and 300 <= t < 450
            loss = max(0.0, rng.gauss(0.03 if bad else 0.005, 0.004))
            anom = min(1.0, max(0.0, rng.gauss(0.75 if bad else 0.10, 0.10)))  # anomaly-engine output
            tel[n] = {"lat": base + rng.gauss(0, 2.0), "pdr": 1 - loss}
            beh[n] = 0.85 * beh[n] + 0.15 * (1.0 - anom)  # behavioural trust (EWMA of 1 - anomaly)
        for m in MODES:
            a = sels[m].decide(tel, beh, ct)
            acc[m]["exposed"] += 0 if last_ok[a] else 1
            acc[m]["beh_bad"] += 1 if (a == "UPF-2" and 300 <= t < 450) else 0
            acc[m]["lat"].append(tel[a]["lat"]); acc[m]["pdr"].append(tel[a]["pdr"])
    for p in proxies.values(): p.stop()
    for s in servers.values(): s.stop()
    rows = []
    for m in MODES:
        rows.append({"seed": seed, "mode": m, "crypto_exposed_ticks": acc[m]["exposed"],
                     "behaviour_compromised_ticks": acc[m]["beh_bad"],
                     "mean_latency_ms": round(statistics.mean(acc[m]["lat"]), 2),
                     "mean_pdr": round(statistics.mean(acc[m]["pdr"]), 4), "switches": sels[m].switches,
                     "upf1_attack_detect_delay_ticks": None if detect_tick is None else detect_tick - 160})
    return rows


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--out", default="results/security_routing.csv"); a = ap.parse_args()
    rows = []
    for s in range(a.seeds):
        with contextlib.redirect_stdout(io.StringIO()):
            rows += run_seed(s)
        print(f"seed {s} done")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
    print(f"\n{'mode':14s} {'crypto-exposed':>15s} {'behav-compromised':>18s} {'latency ms':>11s} {'PDR':>7s} {'switches':>9s}")
    for m in MODES:
        r = [x for x in rows if x["mode"] == m]
        f = lambda k: statistics.mean(x[k] for x in r)  # noqa: E731
        print(f"{m:14s} {f('crypto_exposed_ticks'):15.1f} {f('behaviour_compromised_ticks'):18.1f} "
              f"{f('mean_latency_ms'):11.2f} {f('mean_pdr'):7.4f} {f('switches'):9.1f}")
    d = [x["upf1_attack_detect_delay_ticks"] for x in rows if x["mode"] == "raksha" and x["upf1_attack_detect_delay_ticks"] is not None]
    if d:
        print(f"UPF-1 downgrade detection delay: median {statistics.median(d)} ticks (bounded by rekey interval {REKEY})")
    print(f"(ticks out of {T}; 1 tick = 100 ms emulated)")


if __name__ == "__main__":
    main()
