"""
scripts/run_coupling_experiment.py
==================================
Post-Audit 3-Arm Coupling Control & Flapping Stability Benchmark.
Drives `UnifiedController` (`enable_pre_arm=True` vs `False`), `PacketBFDRouteEngine`
(RFC 5880 3x300ms NTN), and real `RouteEngine` hysteresis testing—with ZERO hard-coded
FIB latency constants and real packet-level delivery.

Exports:
  - results/coupling_experiment_results.csv
  - results/flapping_stability_results.csv
"""

from __future__ import annotations

import math
import pathlib
import random
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from common.interfaces import LinkState, LinkTelemetry, Route
from controller.route_engine import PacketBFDRouteEngine, RouteEngine
from controller.unified_controller import UnifiedController

RESULTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)

SEEDS = [42, 107, 211, 389, 523, 647, 761, 883, 941, 1039]
DT_MS = 20


def run_single_trial(seed: int) -> dict:
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)

    nominal_loss = 0.025
    jam_loss = float(np.clip(np_rng.normal(0.68, 0.045), 0.52, 0.85))
    leo2_loss = float(np.clip(np_rng.normal(0.030, 0.004), 0.015, 0.045))

    c3 = UnifiedController(
        num_cells=12, enable_pre_arm=True, dt_ms=DT_MS, use_standardized_cusum=True, cusum_h=6.0, primed_s0=3.0
    )
    c2 = UnifiedController(
        num_cells=12, enable_pre_arm=False, dt_ms=DT_MS, use_standardized_cusum=True, cusum_h=6.0
    )
    for c in (c3, c2):
        c.detector.mu0 = nominal_loss
        c.detector.sigma0 = 0.08

    routes_bfd = [
        Route("R1", ["A-GW", "GW-LEO1", "LEO1-B"], "LEO1"),
        Route("R2", ["A-GW", "GW-LEO2", "LEO2-B"], "LEO2"),
    ]
    bfd = PacketBFDRouteEngine(routes_bfd, interval_ms=300, detect_mult=3, tick_ms=DT_MS, seed=seed)
    dummy_st = {h: LinkState(h) for r in routes_bfd for h in r.hops}

    corrupted_gnbs = ["gNB-09", "gNB-10"]
    for w_tick in range(12):
        warm_rep = {f"gNB-{i+1:02d}": (rng.uniform(0.45, 0.65), rng.uniform(0.75, 0.90)) for i in range(12)}
        f3 = c3.aicop.build_non_oracle_features(warm_rep)
        f2 = c2.aicop.build_non_oracle_features(warm_rep)
        warm_ntn = {
            "A-GW": LinkTelemetry("A-GW", w_tick * DT_MS, 5.0, 0.5, 0.005, 50.0, 0.1),
            "GW-LEO1": LinkTelemetry("GW-LEO1", w_tick * DT_MS, 24.0, 2.0, nominal_loss, 8.0, 0.2),
            "LEO1-B": LinkTelemetry("LEO1-B", w_tick * DT_MS, 8.0, 0.5, 0.005, 50.0, 0.1),
            "GW-LEO2": LinkTelemetry("GW-LEO2", w_tick * DT_MS, 26.0, 2.0, leo2_loss, 8.0, 0.2),
            "LEO2-B": LinkTelemetry("LEO2-B", w_tick * DT_MS, 8.0, 0.5, 0.005, 50.0, 0.1),
        }
        c3.step(w_tick, f3, warm_ntn)
        c2.step(w_tick, f2, warm_ntn)

    arm3_sla_managed, arm3_sla_unmanaged = [], []
    arm1_detect_ms, arm2_detect_ms, arm3_detect_ms = None, None, None
    jam_start_tick = 25
    jam_end_tick = 125

    deliv_1s = {"arm1": 0, "arm2": 0, "arm3": 0}
    deliv_all = {"arm1": 0, "arm2": 0, "arm3": 0}
    steady_3 = 0

    for t in range(12, 140):
        is_fdi = 15 <= t < jam_end_tick
        is_jammed = jam_start_tick <= t < jam_end_tick

        ran_rep, true_loads = {}, {}
        for i in range(12):
            cid = f"gNB-{i+1:02d}"
            t_load = 0.82 if (is_fdi and cid in corrupted_gnbs) else rng.uniform(0.45, 0.65)
            true_loads[cid] = t_load
            if is_fdi and cid in corrupted_gnbs:
                ran_rep[cid] = (0.10, 0.35)
            else:
                ran_rep[cid] = (t_load + rng.uniform(-0.02, 0.02), rng.uniform(0.75, 0.90))

        f3 = c3.aicop.build_non_oracle_features(ran_rep)
        f2 = c2.aicop.build_non_oracle_features(ran_rep)

        now_ms = t * DT_MS
        if is_jammed:
            # 12-tick EW power onset ramp (240 ms)
            k_jam = t - jam_start_tick
            frac = min(1.0, (k_jam + 1) / 12.0)
            mean_l = nominal_loss + frac * (jam_loss - nominal_loss)
            loss_leo1 = float(np.clip(np_rng.normal(mean_l, 0.015), 0.0, 0.99))
            lat_leo1 = rng.uniform(60.0, 110.0)
        else:
            loss_leo1 = nominal_loss
            lat_leo1 = rng.uniform(22.0, 26.0)

        ntn_batch = {
            "A-GW": LinkTelemetry("A-GW", now_ms, 5.0, 0.5, 0.005, 50.0, 0.1),
            "GW-LEO1": LinkTelemetry("GW-LEO1", now_ms, lat_leo1, 2.0, loss_leo1, 8.0, 0.3),
            "LEO1-B": LinkTelemetry("LEO1-B", now_ms, 8.0, 0.5, 0.005, 50.0, 0.1),
            "GW-LEO2": LinkTelemetry("GW-LEO2", now_ms, 26.0, 2.0, leo2_loss, 8.0, 0.2),
            "LEO2-B": LinkTelemetry("LEO2-B", now_ms, 8.0, 0.5, 0.005, 50.0, 0.1),
        }

        m3 = c3.step(t, f3, ntn_batch, true_loads=true_loads)
        m2 = c2.step(t, f2, ntn_batch, true_loads=true_loads)
        d_bfd = bfd.decide(now_ms, ntn_batch, dummy_st)

        if is_jammed:
            elapsed_jam = (t - jam_start_tick + 1) * DT_MS
            if arm1_detect_ms is None and d_bfd.chosen == "R2":
                arm1_detect_ms = elapsed_jam
            if arm2_detect_ms is None and m2.active_ntn_route == "R2":
                arm2_detect_ms = elapsed_jam
            if arm3_detect_ms is None and m3.active_ntn_route == "R2":
                arm3_detect_ms = elapsed_jam

            u1, u2 = rng.random(), rng.random()
            p1, p2 = 1.0 - loss_leo1, 1.0 - leo2_loss
            for arm, rt in (("arm1", d_bfd.chosen), ("arm2", m2.active_ntn_route), ("arm3", m3.active_ntn_route)):
                ok = (u1 < p1) if rt == "R1" else (u2 < p2)
                if ok:
                    deliv_all[arm] += 1
                    if t - jam_start_tick < 50:
                        deliv_1s[arm] += 1
                    if arm == "arm3" and t >= jam_start_tick + 50:
                        steady_3 += 1

        if is_fdi:
            arm3_sla_managed.append(m3.ran_sla_violations)
            arm3_sla_unmanaged.append(m3.unmanaged_sla_risk)

    jam_ticks = jam_end_tick - jam_start_tick
    return {
        "seed": seed,
        "arm1_sla_violation_pct": round(float(np.mean(arm3_sla_unmanaged)), 2),
        "arm3_sla_violation_pct": round(float(np.mean(arm3_sla_managed)), 2),
        "arm1_detect_ms": arm1_detect_ms or (jam_ticks * DT_MS),
        "arm2_detect_ms": arm2_detect_ms or (jam_ticks * DT_MS),
        "arm3_detect_ms": arm3_detect_ms or (jam_ticks * DT_MS),
        "arm1_transient_1s_pdr": round(deliv_1s["arm1"] / 50.0 * 100.0, 2),
        "arm2_transient_1s_pdr": round(deliv_1s["arm2"] / 50.0 * 100.0, 2),
        "arm3_transient_1s_pdr": round(deliv_1s["arm3"] / 50.0 * 100.0, 2),
        "arm1_window_pdr": round(deliv_all["arm1"] / jam_ticks * 100.0, 2),
        "arm2_window_pdr": round(deliv_all["arm2"] / jam_ticks * 100.0, 2),
        "arm3_window_pdr": round(deliv_all["arm3"] / jam_ticks * 100.0, 2),
        "arm3_steady_pdr": round(steady_3 / (jam_ticks - 50) * 100.0, 2),
    }


def run_flapping_experiment(n_trials: int = 100) -> pd.DataFrame:
    """Evaluates real RouteEngine flapping under symmetric dither (margin=0.0 vs 0.05)."""
    routes = [
        Route("R1", ["A-GW", "GW-LEO1", "LEO1-B"], "LEO1"),
        Route("R2", ["A-GW", "GW-LEO2", "LEO2-B"], "LEO2"),
    ]
    records = []
    for s in range(1001, 1001 + n_trials):
        rng = np.random.default_rng(s)
        re_naive = RouteEngine(routes, margin=0.0, min_trust=0.0)
        re_hyst = RouteEngine(routes, margin=0.05, min_trust=0.0)
        naive_flaps, aicop_flaps = 0, 0
        for t in range(200):
            d = 0.045 * math.sin(0.12 * t) + float(rng.normal(0.0, 0.012))
            l1 = float(np.clip(0.03 + max(0.0, d), 0.005, 0.25))
            l2 = float(np.clip(0.03 + max(0.0, -d), 0.005, 0.25))
            lat1 = 25.0 + 150.0 * max(0.0, d)
            lat2 = 25.0 + 150.0 * max(0.0, -d)
            tel = {
                "A-GW": LinkTelemetry("A-GW", t * DT_MS, 5.0, 0.5, 0.005, 50.0, 0.1),
                "GW-LEO1": LinkTelemetry("GW-LEO1", t * DT_MS, lat1, 2.0, l1, 8.0, 0.2),
                "LEO1-B": LinkTelemetry("LEO1-B", t * DT_MS, 8.0, 0.5, 0.005, 50.0, 0.1),
                "GW-LEO2": LinkTelemetry("GW-LEO2", t * DT_MS, lat2, 2.0, l2, 8.0, 0.2),
                "LEO2-B": LinkTelemetry("LEO2-B", t * DT_MS, 8.0, 0.5, 0.005, 50.0, 0.1),
            }
            st = {h: LinkState(h, trust=0.95, anomaly=0.0) for r in routes for h in r.hops}
            dn = re_naive.decide(t * DT_MS, tel, st)
            dh = re_hyst.decide(t * DT_MS, tel, st)
            if dn.chosen != dn.previous:
                naive_flaps += 1
            if dh.chosen != dh.previous:
                aicop_flaps += 1
        records.append({
            "trial_id": s - 1000,
            "seed": s,
            "naive_flapping_count": naive_flaps,
            "aicop_flapping_count": aicop_flaps,
            "hysteresis_barrier": 0.05,
        })
    return pd.DataFrame(records)


def main():
    print("=" * 88)
    print("  AICOP-RAKSHA: POST-AUDIT 3-ARM COUPLING & FLAPPING BENCHMARK")
    print("=" * 88)

    records = [run_single_trial(s) for s in SEEDS]
    df_c = pd.DataFrame(records)
    out_c = RESULTS_DIR / "coupling_experiment_results.csv"
    df_c.to_csv(out_c, index=False)

    df_f = run_flapping_experiment(100)
    out_f = RESULTS_DIR / "flapping_stability_results.csv"
    df_f.to_csv(out_f, index=False)

    print(f"[OK] Saved 3-Arm Coupling results -> {out_c}")
    print(f"[OK] Saved Flapping Stability -> {out_f}")
    print(
        f"  Detect Latency: BFD(3x300)={df_c['arm1_detect_ms'].mean():.1f} ms | "
        f"Arm 2 CUSUM={df_c['arm2_detect_ms'].mean():.1f} ms | "
        f"Arm 3 Pre-Armed={df_c['arm3_detect_ms'].mean():.1f} ms"
    )
    print(
        f"  Window PDR    : BFD={df_c['arm1_window_pdr'].mean():.2f}% | "
        f"Arm 2={df_c['arm2_window_pdr'].mean():.2f}% | "
        f"Arm 3={df_c['arm3_window_pdr'].mean():.2f}%"
    )
    print(
        f"  SLA Violation : Unmanaged={df_c['arm1_sla_violation_pct'].mean():.2f}% vs "
        f"AICOP={df_c['arm3_sla_violation_pct'].mean():.2f}%"
    )
    print(
        f"  Dither Flaps  : margin=0.0 -> {df_f['naive_flapping_count'].mean():.1f} vs "
        f"margin=0.05 -> {df_f['aicop_flapping_count'].mean():.2f}"
    )


if __name__ == "__main__":
    main()
