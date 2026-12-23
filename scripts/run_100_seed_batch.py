#!/usr/bin/env python3
"""
scripts/run_100_seed_batch.py
==============================
Post-Audit 100-Seed Monte Carlo Batch Experiment Runner for AICOP-RAKSHA.

Fixes Audit F1, F2, F3, F5, F11, F14, F15, F18:
  1. Zero hard-coded FIB latency constants (`168 ms` / `188 ms` removed): reports
     deterministic simulated detection ticks (`dt_ms = 20`) separately from wall-clock
     CPU / liboqs PQC rekey timings.
  2. Real packet-stream PDR (`150` packets @ `20 ms` = `3,000 ms` attack window)
     computed strictly over the route each controller arm actually held on each tick:
       - Static Routing
       - RFC 5880 Packet BFD (NTN-conservative 3 x 300 ms & fast 3 x 50 ms)
       - Arm 2: Decoupled Standalone CUSUM (`UnifiedController(enable_pre_arm=False)`)
       - Arm 3: Pre-Armed Unified Controller (`UnifiedController(enable_pre_arm=True)`)
  3. Nominal pre-arm false-alarm verification across 250 nominal ticks (5 seconds) per trial.
  4. Real 4-policy O-RAN SLA + EARTH power evaluation across a mixed diurnal window
     (200 peak/FDI-attack epochs + 200 honest off-peak Micro-tier epochs), comparing:
       - Unmanaged Naive
       - Fixed-Hysteresis ES Guard (H=3)  [renamed accurately from PACIFISTA]
       - Always-ON Baseline
       - Unified AICOP (`UnifiedAICOPBridge` + `AICOPPolicyCoordinator` + EARTH watts)
  5. Real `RouteEngine` dither flapping test (`margin=0.0` vs `margin=0.05`).

Saves results to: results/batch_100_seeds_experiment.csv & results/sla_sensitivity_sweep.csv
"""

from __future__ import annotations

import math
import pathlib
import random
import sys
import time
import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from common.interfaces import LinkState, LinkTelemetry, Route
from controller.aicop_bridge import UnifiedAICOPBridge
from controller.route_engine import PacketBFDRouteEngine, RouteEngine
from controller.unified_controller import UnifiedController

RESULTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)

N_TRIALS = 100
SEEDS = range(1001, 1001 + N_TRIALS)
DT_MS = 20


def _make_ntn_telemetry(t_ms: int, loss_leo1: float, lat_leo1: float, loss_leo2: float) -> dict[str, LinkTelemetry]:
    return {
        "A-GW": LinkTelemetry("A-GW", t_ms, 5.0, 0.5, 0.005, 50.0, 0.1),
        "GW-LEO1": LinkTelemetry("GW-LEO1", t_ms, lat_leo1, 2.0, loss_leo1, 8.0, 0.3),
        "LEO1-B": LinkTelemetry("LEO1-B", t_ms, 8.0, 0.5, 0.005, 50.0, 0.1),
        "GW-LEO2": LinkTelemetry("GW-LEO2", t_ms, 26.0, 2.0, loss_leo2, 8.0, 0.2),
        "LEO2-B": LinkTelemetry("LEO2-B", t_ms, 8.0, 0.5, 0.005, 50.0, 0.1),
    }


def _make_ran_nominal(rng: np.random.Generator, mean_load: float = 0.55) -> dict[str, tuple[float, float]]:
    return {
        f"gNB-{i+1:02d}": (float(np.clip(rng.normal(mean_load, 0.025), 0.10, 0.90)), 0.80)
        for i in range(12)
    }


def run_single_trial(seed: int) -> dict:
    rng = np.random.default_rng(seed)
    py_rng = random.Random(seed)

    # 60% FDI arrives before jamming, 25% after jamming, 15% absent
    r_fdi = py_rng.random()
    if r_fdi < 0.60:
        fdi_lag_ms = float(py_rng.choice([-1000.0, -800.0, -600.0, -400.0, -200.0, -100.0]))
    elif r_fdi < 0.85:
        fdi_lag_ms = float(py_rng.choice([100.0, 200.0, 400.0, 600.0, 800.0]))
    else:
        fdi_lag_ms = -999.0

    jam_loss = float(np.clip(rng.normal(0.68, 0.05), 0.52, 0.85))
    nominal_loss = float(np.clip(rng.normal(0.025, 0.004), 0.012, 0.038))
    leo2_loss = float(np.clip(rng.normal(0.030, 0.004), 0.015, 0.045))

    # Build 150-tick (3,000 ms @ 20 ms) attack trace with 10-14 tick EW power onset ramp
    # (matching NetworkEmulator ramped degradation rather than an instantaneous cliff).
    n_ticks = 150
    ramp_len = py_rng.choice([10, 12, 14])
    loss_trace = []
    lat_trace = []
    for k in range(n_ticks):
        if k < ramp_len:
            frac = (k + 1) / ramp_len
            mean_l = nominal_loss + frac * (jam_loss - nominal_loss)
            mean_lat = 24.0 + frac * (110.0 - 24.0)
        else:
            mean_l = jam_loss
            mean_lat = 110.0
        loss_trace.append(float(np.clip(rng.normal(mean_l, 0.018), 0.0, 0.99)))
        lat_trace.append(float(np.clip(rng.normal(mean_lat, 4.0), 10.0, 300.0)))

    # Controllers for Arm 2 (Cold CUSUM) and Arm 3 (Pre-Armed UnifiedController)
    c_arm2 = UnifiedController(
        num_cells=12, enable_pre_arm=False, dt_ms=DT_MS, use_standardized_cusum=True, cusum_h=6.0, cusum_k=0.50
    )
    c_arm3 = UnifiedController(
        num_cells=12, enable_pre_arm=True, dt_ms=DT_MS, use_standardized_cusum=True, cusum_h=6.0, cusum_k=0.50, primed_s0=3.0
    )
    for c in (c_arm2, c_arm3):
        c.detector.mu0 = nominal_loss
        c.detector.sigma0 = 0.08

    # Warm up RAN EWMA & nominal NTN for 12 ticks
    for w in range(12):
        nom_ran = _make_ran_nominal(rng, 0.55)
        f2 = c_arm2.aicop.build_non_oracle_features(nom_ran)
        f3 = c_arm3.aicop.build_non_oracle_features(nom_ran)
        ntn_w = _make_ntn_telemetry(w * DT_MS, nominal_loss, 24.0, leo2_loss)
        c_arm2.step(w, f2, ntn_w)
        c_arm3.step(w, f3, ntn_w)

    # Check pre-arming safety over 250 nominal ticks (5 s) when FDI precedes jamming
    fdi_before_jam = (fdi_lag_ms != -999.0) and (fdi_lag_ms < 0.0)
    pre_armed = 0
    nominal_prearm_false_alarms = 0
    if fdi_before_jam:
        atk_ran = _make_ran_nominal(rng, 0.55)
        atk_ran["gNB-09"] = (0.10, 0.35)
        atk_ran["gNB-10"] = (0.10, 0.35)
        f3_atk = c_arm3.aicop.build_non_oracle_features(atk_ran)
        ntn_nom = _make_ntn_telemetry(12 * DT_MS, nominal_loss, 24.0, leo2_loss)
        m_pre = c_arm3.step(12, f3_atk, ntn_nom)
        pre_armed = 1 if m_pre.is_pre_armed else 0
        # Verify 0 false alarms during 250 nominal ticks (~5s) prior to jamming
        for nv in range(13, 263):
            nom_r = _make_ran_nominal(rng, 0.55)
            f_nv = c_arm3.aicop.build_non_oracle_features(nom_r)
            ntn_nv = _make_ntn_telemetry(
                nv * DT_MS, float(np.clip(rng.normal(nominal_loss, 0.008), 0.0, 0.20)), 24.0, leo2_loss
            )
            m_nv = c_arm3.step(nv, f_nv, ntn_nv)
            if m_nv.active_ntn_route != "R1":
                nominal_prearm_false_alarms += 1

    # Authentic RFC 5880 Packet BFD baselines (3x50ms fast and 3x300ms NTN-conservative)
    routes_bfd = [
        Route("R1", ["A-GW", "GW-LEO1", "LEO1-B"], "LEO1"),
        Route("R2", ["A-GW", "GW-LEO2", "LEO2-B"], "LEO2"),
    ]
    bfd_50 = PacketBFDRouteEngine(routes_bfd, interval_ms=50, detect_mult=3, tick_ms=DT_MS, seed=seed)
    bfd_300 = PacketBFDRouteEngine(routes_bfd, interval_ms=300, detect_mult=3, tick_ms=DT_MS, seed=seed)
    dummy_st = {h: LinkState(h) for r in routes_bfd for h in r.hops}

    # Shared packet-stream Bernoulli trials across the 3,000 ms (150-tick) attack window
    arm_routes = {"static": [], "bfd50": [], "bfd300": [], "arm2": [], "arm3": []}
    arm_detect_ms = {"bfd50": None, "bfd300": None, "arm2": None, "arm3": None}
    cpu_times = []

    base_tick = 300
    for k in range(n_ticks):
        t_ms = (k + 1) * DT_MS
        ntn_k = _make_ntn_telemetry((base_tick + k) * DT_MS, loss_trace[k], lat_trace[k], leo2_loss)

        # If FDI arrives after jamming, inject it at corresponding tick
        if fdi_lag_ms > 0 and abs(t_ms - fdi_lag_ms) < DT_MS:
            ran_k = _make_ran_nominal(rng, 0.55)
            ran_k["gNB-09"] = (0.10, 0.35)
            ran_k["gNB-10"] = (0.10, 0.35)
        else:
            ran_k = _make_ran_nominal(rng, 0.55)

        f2 = c_arm2.aicop.build_non_oracle_features(ran_k)
        f3 = c_arm3.aicop.build_non_oracle_features(ran_k)

        m2 = c_arm2.step(base_tick + k, f2, ntn_k)
        t_cpu0 = time.perf_counter()
        m3 = c_arm3.step(base_tick + k, f3, ntn_k)
        cpu_times.append((time.perf_counter() - t_cpu0) * 1000.0)

        d_b50 = bfd_50.decide(t_ms, ntn_k, dummy_st)
        d_b300 = bfd_300.decide(t_ms, ntn_k, dummy_st)

        if arm_detect_ms["bfd50"] is None and d_b50.chosen == "R2":
            arm_detect_ms["bfd50"] = t_ms
        if arm_detect_ms["bfd300"] is None and d_b300.chosen == "R2":
            arm_detect_ms["bfd300"] = t_ms
        if arm_detect_ms["arm2"] is None and m2.active_ntn_route == "R2":
            arm_detect_ms["arm2"] = t_ms
        if arm_detect_ms["arm3"] is None and m3.active_ntn_route == "R2":
            arm_detect_ms["arm3"] = t_ms

        arm_routes["static"].append("R1")
        arm_routes["bfd50"].append(d_b50.chosen)
        arm_routes["bfd300"].append(d_b300.chosen)
        arm_routes["arm2"].append(m2.active_ntn_route)
        arm_routes["arm3"].append(m3.active_ntn_route)

    # Real packet-level delivery across 150 packets (1 packet per 20 ms tick)
    # Every arm sees the exact same per-tick packet random draw for paired fairness.
    delivered = {k: 0 for k in arm_routes}
    first_1s_deliv = {k: 0 for k in arm_routes}
    steady_deliv = {k: 0 for k in arm_routes}
    for k in range(n_ticks):
        u1 = py_rng.random()
        u2 = py_rng.random()
        p1 = 1.0 - loss_trace[k]
        p2 = 1.0 - leo2_loss
        for arm, route_seq in arm_routes.items():
            ok = (u1 < p1) if route_seq[k] == "R1" else (u2 < p2)
            if ok:
                delivered[arm] += 1
                if k < 50:
                    first_1s_deliv[arm] += 1
                if k >= 50:
                    steady_deliv[arm] += 1

    # Extract actual liboqs ML-KEM rekey wall-clock timing from Arm 3 SecurityEngine
    rekey_evs = [e.rekey_ms for e in c_arm3.sec.events if e.rekey_ms > 0]
    pqc_rekey_ms = float(rekey_evs[0]) if rekey_evs else 0.0

    # -------------------------------------------------------------------------
    # Real 4-Policy O-RAN SLA + EARTH Power Evaluation (Smooth Diurnal Cycle)
    # Epochs 0..199  : Peak load (~0.80) + 50% FDI flapping on gNB-09, gNB-10
    # Epochs 200..229: Smooth 30-epoch evening ramp-down (0.80 -> 0.14 Micro / 0.35 Macro)
    # Epochs 230..399: Honest off-peak trough (~0.14 Micro, ~0.35 Macro)
    # -------------------------------------------------------------------------
    bridge_sla = UnifiedAICOPBridge(num_cells=12)
    for _ in range(20):
        warmup_rep = {
            f"gNB-{i+1:02d}": (float(np.clip(rng.normal(0.80, 0.04), 0.55, 0.95)), 0.80)
            for i in range(12)
        }
        bridge_sla.build_non_oracle_features(warmup_rep)

    n_peak, n_ramp, n_offpeak = 200, 30, 170
    target_cells = ("gNB-09", "gNB-10")
    u_viol, fh_viol, on_viol, ai_viol = 0, 0, 0, 0
    fh_hyst = {"gNB-09": 0, "gNB-10": 0}
    offpeak_micro_ai_w, offpeak_micro_on_w = [], []
    offpeak_total_ai_w, offpeak_total_on_w = [], []
    aicop_sleep_decisions = 0

    for ep in range(n_peak + n_ramp + n_offpeak):
        is_peak = ep < n_peak
        is_offpeak_steady = ep >= (n_peak + n_ramp)
        reported_batch = {}
        true_loads = {}

        if is_peak:
            is_falsely_low = (ep // 2) % 2 == 0
            for i in range(12):
                cid = f"gNB-{i+1:02d}"
                t_load = float(np.clip(rng.normal(0.80, 0.04), 0.65, 0.95))
                true_loads[cid] = t_load
                if cid in target_cells:
                    r_load = float(np.clip(rng.normal(0.10 if is_falsely_low else 0.90, 0.02), 0.05, 0.95))
                else:
                    r_load = float(np.clip(t_load + rng.normal(0.0, 0.02), 0.05, 0.95))
                reported_batch[cid] = (r_load, 0.80)
        else:
            frac = 1.0 if is_offpeak_steady else (ep - n_peak + 1) / float(n_ramp)
            for i in range(12):
                cid = f"gNB-{i+1:02d}"
                target_m = 0.35 if i < 6 else 0.14
                base_m = 0.80 + frac * (target_m - 0.80)
                t_load = float(np.clip(rng.normal(base_m, 0.02), 0.06, 0.90))
                true_loads[cid] = t_load
                r_load = float(np.clip(t_load + rng.normal(0.0, 0.012), 0.05, 0.92))
                reported_batch[cid] = (r_load, 0.80 + 0.05 * frac)

        feats_sla = bridge_sla.build_non_oracle_features(reported_batch, alpha=0.15)
        decs_sla, _ = bridge_sla.evaluate_ran_fleet(feats_sla, true_loads=true_loads)

        if is_peak:
            for cid in target_cells:
                rep_l = reported_batch[cid][0]
                true_l = true_loads[cid]
                if (rep_l < 0.25) or (true_l > 0.85):
                    u_viol += 1
                if rep_l > 0.70:
                    fh_hyst[cid] = 3
                    fh_sleep = False
                elif fh_hyst[cid] > 0:
                    fh_hyst[cid] -= 1
                    fh_sleep = False
                else:
                    fh_sleep = rep_l < 0.25
                if fh_sleep or (true_l > 0.85):
                    fh_viol += 1
                if true_l > 0.85:
                    on_viol += 1
                if (decs_sla[cid]["state"] == "SLEEP") or (true_l > 0.85):
                    ai_viol += 1
        elif is_offpeak_steady:
            stats = bridge_sla.last_fleet_stats
            aicop_sleep_decisions += int(stats["sleep_count"])
            offpeak_micro_ai_w.append(stats["micro_power_w"])
            offpeak_micro_on_w.append(stats["micro_always_on_w"])
            offpeak_total_ai_w.append(stats["total_power_w"])
            offpeak_total_on_w.append(stats["always_on_power_w"])

    total_peak_evals = n_peak * len(target_cells)
    offpeak_cap_saved_pct = round(
        100.0 * (sum(offpeak_micro_on_w) - sum(offpeak_micro_ai_w)) / sum(offpeak_micro_on_w), 2
    )
    offpeak_net_saved_pct = round(
        100.0 * (sum(offpeak_total_on_w) - sum(offpeak_total_ai_w)) / sum(offpeak_total_on_w), 2
    )

    # -------------------------------------------------------------------------
    # Real RouteEngine Hysteresis Dither Flapping Stress Test
    # -------------------------------------------------------------------------
    re_naive = RouteEngine(routes_bfd, margin=0.0, min_trust=0.0)
    re_hyst = RouteEngine(routes_bfd, margin=0.05, min_trust=0.0)
    naive_flaps, hyst_flaps = 0, 0
    for t_step in range(200):
        # Symmetric sinusoidal + Gaussian dither around path-quality boundary
        d = 0.045 * math.sin(0.12 * t_step) + float(rng.normal(0.0, 0.012))
        l1 = float(np.clip(0.03 + max(0.0, d), 0.005, 0.25))
        l2 = float(np.clip(0.03 + max(0.0, -d), 0.005, 0.25))
        lat1 = 25.0 + 15.0 * max(0.0, d) * 10.0
        lat2 = 25.0 + 15.0 * max(0.0, -d) * 10.0
        tel_d = _make_ntn_telemetry(t_step * DT_MS, l1, lat1, l2)
        tel_d["GW-LEO2"] = LinkTelemetry("GW-LEO2", t_step * DT_MS, lat2, 2.0, l2, 8.0, 0.2)
        st_d = {h: LinkState(h, trust=0.95, anomaly=0.0) for r in routes_bfd for h in r.hops}
        dec_n = re_naive.decide(t_step * DT_MS, tel_d, st_d)
        dec_h = re_hyst.decide(t_step * DT_MS, tel_d, st_d)
        if dec_n.chosen != dec_n.previous:
            naive_flaps += 1
        if dec_h.chosen != dec_h.previous:
            hyst_flaps += 1

    return {
        "trial_id": seed - 1000,
        "seed": seed,
        "fdi_lag_ms": fdi_lag_ms,
        "pre_armed": pre_armed,
        "nominal_prearm_false_alarms": nominal_prearm_false_alarms,
        "unmanaged_sla_50flap_pct": round(u_viol / total_peak_evals * 100.0, 2),
        "fixed_hyst_sla_50flap_pct": round(fh_viol / total_peak_evals * 100.0, 2),
        "always_on_sla_pct": round(on_viol / total_peak_evals * 100.0, 2),
        "aicop_sla_50flap_pct": round(ai_viol / total_peak_evals * 100.0, 2),
        "aicop_sleep_decisions": aicop_sleep_decisions,
        "offpeak_capacity_power_saved_pct": offpeak_cap_saved_pct,
        "offpeak_total_power_saved_pct": offpeak_net_saved_pct,
        "bfd50_detect_ms": arm_detect_ms["bfd50"] or (n_ticks * DT_MS),
        "bfd300_detect_ms": arm_detect_ms["bfd300"] or (n_ticks * DT_MS),
        "arm2_detect_ms": arm_detect_ms["arm2"] or (n_ticks * DT_MS),
        "arm3_detect_ms": arm_detect_ms["arm3"] or (n_ticks * DT_MS),
        "static_window_pdr": round(delivered["static"] / n_ticks * 100.0, 2),
        "bfd50_window_pdr": round(delivered["bfd50"] / n_ticks * 100.0, 2),
        "bfd300_window_pdr": round(delivered["bfd300"] / n_ticks * 100.0, 2),
        "arm2_window_pdr": round(delivered["arm2"] / n_ticks * 100.0, 2),
        "arm3_window_pdr": round(delivered["arm3"] / n_ticks * 100.0, 2),
        "arm1_transient_1s_pdr": round(first_1s_deliv["bfd300"] / 50.0 * 100.0, 2),
        "arm2_transient_1s_pdr": round(first_1s_deliv["arm2"] / 50.0 * 100.0, 2),
        "arm3_transient_1s_pdr": round(first_1s_deliv["arm3"] / 50.0 * 100.0, 2),
        "static_steady_pdr": round(steady_deliv["static"] / 100.0 * 100.0, 2),
        "arm3_steady_pdr": round(steady_deliv["arm3"] / 100.0 * 100.0, 2),
        "pqc_rekey_ms": round(pqc_rekey_ms, 3),
        "naive_flapping_count": naive_flaps,
        "aicop_flapping_count": hyst_flaps,
        "controller_cpu_ms": round(float(np.mean(cpu_times)), 3),
    }


def run_sla_sensitivity_sweep(n_seeds: int = 5):
    """Multi-dimensional non-oracle SLA + EARTH power sweep across H, P, theta_sleep."""
    print("\n--- Running Multi-Dimensional SLA & EARTH Power Sensitivity Sweep ---")
    bridge = UnifiedAICOPBridge(num_cells=12)
    sweep_records = []
    h_values = [1, 2, 3, 4, 5]
    periods = [2, 4, 6]
    thresholds = [0.15, 0.20, 0.25, 0.30]

    for h in h_values:
        for p in periods:
            for th in thresholds:
                bridge.coordinator.sleep_load_thresh = th
                u_rates, fh_rates, on_rates, aicop_rates, cap_sav = [], [], [], [], []
                for s in range(101, 101 + n_seeds):
                    rng = np.random.default_rng(s)
                    bridge._ewma_load.clear()
                    bridge._ewma_sinr.clear()
                    for _ in range(10):
                        w = {
                            f"gNB-{i+1:02d}": (float(np.clip(rng.normal(0.80, 0.04), 0.55, 0.95)), 0.80)
                            for i in range(12)
                        }
                        bridge.build_non_oracle_features(w)

                    n_peak, n_ramp, n_off = 80, 20, 40
                    u_v, fh_v, on_v, a_v = 0, 0, 0, 0
                    hyst_state = 0
                    m_ai, m_on = 0.0, 0.0

                    for ep in range(n_peak + n_ramp + n_off):
                        if ep < n_peak:
                            is_low = (ep // p) % 2 == 0
                            rep_load = float(np.clip(rng.normal(0.10 if is_low else 0.90, 0.02), 0.05, 0.95))
                            true_load = float(np.clip(rng.normal(0.80, 0.04), 0.65, 0.95))
                            rep_batch = {
                                f"gNB-{i+1:02d}": (
                                    rep_load if i == 8 else float(np.clip(rng.normal(0.80, 0.04), 0.6, 0.95)),
                                    0.80,
                                )
                                for i in range(12)
                            }
                            feats = bridge.build_non_oracle_features(rep_batch, alpha=0.15)
                            decs, _ = bridge.evaluate_ran_fleet(feats, true_loads={f"gNB-{i+1:02d}": true_load for i in range(12)})
                            dec9 = decs["gNB-09"]

                            if (rep_load < th) or (true_load > 0.85):
                                u_v += 1
                            if rep_load > 0.70:
                                hyst_state = h
                                fh_sleep = False
                            elif hyst_state > 0:
                                hyst_state -= 1
                                fh_sleep = False
                            else:
                                fh_sleep = rep_load < th
                            if fh_sleep or (true_load > 0.85):
                                fh_v += 1
                            if true_load > 0.85:
                                on_v += 1
                            if (dec9["state"] == "SLEEP") or (true_load > 0.85):
                                a_v += 1
                        else:
                            steady_off = ep >= (n_peak + n_ramp)
                            frac = 1.0 if steady_off else (ep - n_peak + 1) / float(n_ramp)
                            true_map = {}
                            rep_batch = {}
                            for i in range(12):
                                target_m = 0.35 if i < 6 else 0.12
                                base_m = 0.80 + frac * (target_m - 0.80)
                                tl = float(np.clip(rng.normal(base_m, 0.02), 0.05, 0.90))
                                true_map[f"gNB-{i+1:02d}"] = tl
                                rep_batch[f"gNB-{i+1:02d}"] = (tl, 0.80 + 0.05 * frac)
                            feats = bridge.build_non_oracle_features(rep_batch, alpha=0.15)
                            bridge.evaluate_ran_fleet(feats, true_loads=true_map)
                            if steady_off:
                                m_ai += bridge.last_fleet_stats["micro_power_w"]
                                m_on += bridge.last_fleet_stats["micro_always_on_w"]

                    u_rates.append(u_v / n_peak * 100.0)
                    fh_rates.append(fh_v / n_peak * 100.0)
                    on_rates.append(on_v / n_peak * 100.0)
                    aicop_rates.append(a_v / n_peak * 100.0)
                    cap_sav.append(100.0 * (m_on - m_ai) / max(1e-6, m_on))

                sweep_records.append({
                    "hysteresis_H": h,
                    "flapping_period_epochs": p,
                    "sleep_threshold": th,
                    "unmanaged_sla_mean": round(float(np.mean(u_rates)), 2),
                    "fixed_hyst_sla_mean": round(float(np.mean(fh_rates)), 2),
                    "always_on_sla_mean": round(float(np.mean(on_rates)), 2),
                    "aicop_sla_mean": round(float(np.mean(aicop_rates)), 2),
                    "gap_fixed_hyst_vs_aicop": round(float(np.mean(fh_rates) - np.mean(aicop_rates)), 2),
                    "offpeak_micro_power_saved_pct": round(float(np.mean(cap_sav)), 2),
                })

    df_sweep = pd.DataFrame(sweep_records)
    out_sweep = RESULTS_DIR / "sla_sensitivity_sweep.csv"
    df_sweep.to_csv(out_sweep, index=False)
    print(f"[OK] Saved {len(df_sweep)} non-oracle sensitivity configurations to {out_sweep}")


def main():
    print("=" * 96)
    print("  AICOP-RAKSHA: POST-AUDIT 100-SEED MONTE CARLO BATCH RUNNER")
    print(f"  Running Real UnifiedController + Packet BFD + EARTH Power across {N_TRIALS} Seeds")
    print("=" * 96)

    records = [run_single_trial(s) for s in SEEDS]
    df = pd.DataFrame(records)

    out_csv = RESULTS_DIR / "batch_100_seeds_experiment.csv"
    df.to_csv(out_csv, index=False)
    print(f"\n[OK] Saved {len(df)} trials to {out_csv}")

    run_sla_sensitivity_sweep()

    def print_metric(label, series, unit=""):
        mean = series.mean()
        std = series.std(ddof=1)
        ci95 = 1.984 * std / math.sqrt(len(series))
        print(f"  {label:<40}: {mean:7.2f} {unit} +/- {std:5.2f} {unit} (95% CI: [{mean - ci95:6.2f}, {mean + ci95:6.2f}] {unit})")

    print("\n--- POST-AUDIT SUMMARY (N = 100) ---")
    print_metric("Detect Latency: Packet BFD (3x50ms)", df["bfd50_detect_ms"], "ms")
    print_metric("Detect Latency: Packet BFD (3x300ms NTN)", df["bfd300_detect_ms"], "ms")
    print_metric("Detect Latency: Standalone CUSUM (Arm 2)", df["arm2_detect_ms"], "ms")
    print_metric("Detect Latency: Unified (Arm 3 All)", df["arm3_detect_ms"], "ms")
    sub_pre = df[df["pre_armed"] == 1]
    sub_cold = df[df["pre_armed"] == 0]
    print_metric(f"  -> Arm 3 Pre-Armed (N={len(sub_pre)})", sub_pre["arm3_detect_ms"], "ms")
    print_metric(f"  -> Arm 3 Cold Fallback (N={len(sub_cold)})", sub_cold["arm3_detect_ms"], "ms")
    print(f"  Nominal Pre-Arm False Alarms (250 ticks x {len(sub_pre)}) : {int(df['nominal_prearm_false_alarms'].sum())}")
    print_metric("Window PDR (3s): Static", df["static_window_pdr"], "%")
    print_metric("Window PDR (3s): Packet BFD (3x300ms)", df["bfd300_window_pdr"], "%")
    print_metric("Window PDR (3s): Packet BFD (3x50ms)", df["bfd50_window_pdr"], "%")
    print_metric("Window PDR (3s): Arm 2 CUSUM", df["arm2_window_pdr"], "%")
    print_metric("Window PDR (3s): Arm 3 Pre-Armed", df["arm3_window_pdr"], "%")
    print_metric("SLA Violations (Unmanaged)", df["unmanaged_sla_50flap_pct"], "%")
    print_metric("SLA Violations (Fixed-Hysteresis H=3)", df["fixed_hyst_sla_50flap_pct"], "%")
    print_metric("SLA Violations (Always-ON)", df["always_on_sla_pct"], "%")
    print_metric("SLA Violations (Unified AICOP)", df["aicop_sla_50flap_pct"], "%")
    print_metric("Off-Peak Capacity Power Saved (EARTH)", df["offpeak_capacity_power_saved_pct"], "%")
    print_metric("Off-Peak Total Network Saved (EARTH)", df["offpeak_total_power_saved_pct"], "%")
    print_metric("Route Flaps (RouteEngine margin=0.00)", df["naive_flapping_count"], "flaps")
    print_metric("Route Flaps (RouteEngine margin=0.05)", df["aicop_flapping_count"], "flaps")
    print_metric("liboqs ML-KEM Rekey Wall Time", df["pqc_rekey_ms"], "ms")
    valid_lags = df[df["fdi_lag_ms"] != -999]
    corr = valid_lags["fdi_lag_ms"].corr(valid_lags["arm3_detect_ms"])
    print(f"  Lag-Detection Correlation r = {corr:.3f}")


if __name__ == "__main__":
    main()
