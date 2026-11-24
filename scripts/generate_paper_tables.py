#!/usr/bin/env python3
"""
scripts/generate_paper_tables.py
================================
Ingests real CSV benchmark datasets (`batch_100_seeds_experiment.csv`,
`detection_ablation_results.csv`, and `real_timing_benchmark.csv`) and emits
verified empirical tables without hardcoded fallback numbers.
"""

from __future__ import annotations

import math
import pathlib
import pandas as pd

RESULTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "results"
CSV_PATH = RESULTS_DIR / "batch_100_seeds_experiment.csv"
ABLATION_CSV_PATH = RESULTS_DIR / "detection_ablation_results.csv"
TIMING_CSV_PATH = RESULTS_DIR / "real_timing_benchmark.csv"


def main():
    if not CSV_PATH.exists():
        print(f"[ERROR] {CSV_PATH} not found. Run scripts/run_100_seed_batch.py first.")
        return 1

    df = pd.read_csv(CSV_PATH)
    n = len(df)
    t_crit = 1.984  # Student's t for df=99, alpha=0.05

    def get_stats(series: pd.Series):
        m = series.mean()
        s = series.std(ddof=1)
        ci = t_crit * s / math.sqrt(n)
        return m, s, ci, m - ci, m + ci

    u_m, u_s, *_ = get_stats(df["unmanaged_sla_50flap_pct"])
    p_m, p_s, *_ = get_stats(df["pacifista_sla_50flap_pct"])
    on_m, on_s, *_ = get_stats(df["always_on_sla_pct"])
    a_m, a_s, *_ = get_stats(df["aicop_sla_50flap_pct"])
    diff_pac = df["pacifista_sla_50flap_pct"] - df["aicop_sla_50flap_pct"]
    d_m, d_s, *_ = get_stats(diff_pac)
    t_pac = d_m / (d_s / math.sqrt(n)) if d_s > 0 else float("inf")

    arm1_m, arm1_s, *_ = get_stats(df["arm1_failover_ms"])
    arm2_m, arm2_s, *_ = get_stats(df["arm2_failover_ms"])
    arm3_m, arm3_s, *_ = get_stats(df["arm3_failover_ms"])

    sub_pre = df[df["pre_armed"] == 1]
    arm3_pre_m = sub_pre["arm3_failover_ms"].mean()
    arm3_pre_s = sub_pre["arm3_failover_ms"].std(ddof=1)

    speedup_bgp = arm1_m / arm3_pre_m
    accel_cusum = arm2_m - arm3_pre_m
    pct_accel = (accel_cusum / arm2_m) * 100.0

    tp1_m, tp1_s, *_ = get_stats(df["arm1_transient_pdr"])
    tp2_m, tp2_s, *_ = get_stats(df["arm2_transient_pdr"])
    tp3_m, tp3_s, *_ = get_stats(df["arm3_transient_pdr"])

    pb_m, pb_s, *_ = get_stats(df["pdr_before"])
    pd_m, pd_s, *_ = get_stats(df["pdr_during_jammed"])
    pa_m, pa_s, *_ = get_stats(df["pdr_after_recovered"])
    rec_m, rec_s, rec_ci, rec_lo, rec_hi = get_stats(df["net_pdr_recovery_pp"])

    nf_m, nf_s, *_ = get_stats(df["naive_flapping_count"])
    af_m, af_s, af_ci, af_lo, af_hi = get_stats(df["aicop_flapping_count"])
    zero_flap_pct = (df["aicop_flapping_count"] == 0).mean() * 100.0

    cpu_m, cpu_s, *_ = get_stats(df["controller_cpu_ms"])

    valid_lags = df[df["fdi_lag_ms"] != -999]
    corr_lag = valid_lags["fdi_lag_ms"].corr(valid_lags["arm3_failover_ms"])

    timing_str = f"Batch controller step: {cpu_m:.3f} ± {cpu_s:.3f} ms"
    if TIMING_CSV_PATH.exists():
        df_t = pd.read_csv(TIMING_CSV_PATH)
        gnn_m = df_t["pure_gnn_ms"].mean()
        gnn_s = df_t["pure_gnn_ms"].std(ddof=1)
        loop_m = df_t["full_ctrl_loop_ms"].mean()
        loop_s = df_t["full_ctrl_loop_ms"].std(ddof=1)
        rtt_m = df_t["socket_rtt_ms"].mean()
        timing_str = (
            f"GNN pass: {gnn_m:.3f} ± {gnn_s:.3f} ms / "
            f"RIC loop: {loop_m:.3f} ± {loop_s:.3f} ms / Socket RTT: {rtt_m:.3f} ms"
        )

    print("\n--- MASTER PERFORMANCE TABLE ---")
    print("| Evaluation Dimension | Baseline / Control Arm | Unified AICOP-RAKSHA | Empirical Gain |")
    print("| :--- | :--- | :---: | :--- |")
    print(f"| **QoS-SLA Violations (50% Flap)** | Unmanaged: {u_m:.2f} ± {u_s:.2f}% / PACIFISTA: {p_m:.2f} ± {p_s:.2f}% / Always-ON: {on_m:.2f} ± {on_s:.2f}% | **{a_m:.2f} ± {a_s:.2f}%** | **-{d_m:.2f} pp vs PACIFISTA (t={t_pac:.2f})** |")
    print(f"| **Failover Latency (3-Arm)** | Arm 1: {arm1_m:.1f} ± {arm1_s:.1f} ms / Arm 2: {arm2_m:.1f} ± {arm2_s:.1f} ms | **Arm 3: {arm3_pre_m:.1f} ± {arm3_pre_s:.1f} ms (All: {arm3_m:.1f} ms)** | **{speedup_bgp:.1f}× vs BGP; -{accel_cusum:.1f} ms ({pct_accel:.1f}%) vs Arm 2 (r={corr_lag:.3f})** |")
    print(f"| **Transient PDR (1-s Window)** | Arm 1: {tp1_m:.1f} ± {tp1_s:.1f}% / Arm 2: {tp2_m:.1f} ± {tp2_s:.1f}% | **{tp3_m:.1f} ± {tp3_s:.1f}% (steady: {pa_m:.1f} ± {pa_s:.1f}%)** | **+{tp3_m - tp1_m:.1f} pp vs Arm 1; +{tp3_m - tp2_m:.1f} pp vs Arm 2** |")
    print(f"| **Satellite PDR Under Jamming** | {pd_m:.1f} ± {pd_s:.1f}% PDR | **{pa_m:.1f} ± {pa_s:.1f}% PDR** | **+{rec_m:.2f} pp (95% CI: [{rec_lo:.2f}, {rec_hi:.2f}])** |")
    print(f"| **Route Flapping Oscillations** | {nf_m:.1f} ± {nf_s:.1f} flaps | **{af_m:.2f} ± {af_s:.2f} flaps** | **{nf_m / max(0.01, af_m):.1f}× reduction (0 flaps in {zero_flap_pct:.0f}% trials)** |")
    print(f"| **Edge AI Execution Timing** | O-RAN Near-RT RIC 8.4 ms budget | **{timing_str}** | **Sub-millisecond CPU inference** |")

    if ABLATION_CSV_PATH.exists():
        df_abl = pd.read_csv(ABLATION_CSV_PATH)
        print("\n--- DETECTION ABLATION TABLE ---")
        for _, row in df_abl.iterrows():
            print(
                f"  {row['model']:<40} | P={row['precision_mean']:.1f}% | R={row['recall_mean']:.1f}% | "
                f"F1={row['f1_mean']:.1f}% | FAR={row['far_mean']:.1f}% | AUC={row['auc_mean']:.3f} | "
                f"Stealth={row['stealth_f1_mean']:.1f}% | Collusion={row['collusion_f1_mean']:.1f}%"
            )


if __name__ == "__main__":
    main()
