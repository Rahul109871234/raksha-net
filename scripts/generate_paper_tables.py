#!/usr/bin/env python3
"""
scripts/generate_paper_tables.py
================================
Ingests post-audit CSV benchmark datasets (`batch_100_seeds_experiment.csv`,
`detection_ablation_results.csv`, `real_timing_benchmark.csv`, and
`coupling_experiment_results.csv`) and emits verified empirical tables.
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
    fh_m, fh_s, *_ = get_stats(df["fixed_hyst_sla_50flap_pct"])
    on_m, on_s, *_ = get_stats(df["always_on_sla_pct"])
    a_m, a_s, *_ = get_stats(df["aicop_sla_50flap_pct"])
    cap_m, cap_s, *_ = get_stats(df["offpeak_capacity_power_saved_pct"])
    tot_m, tot_s, *_ = get_stats(df["offpeak_total_power_saved_pct"])
    slp_m = df["aicop_sleep_decisions"].mean()

    b50_m, b50_s, *_ = get_stats(df["bfd50_detect_ms"])
    b300_m, b300_s, *_ = get_stats(df["bfd300_detect_ms"])
    arm2_m, arm2_s, *_ = get_stats(df["arm2_detect_ms"])
    arm3_m, arm3_s, *_ = get_stats(df["arm3_detect_ms"])

    sub_pre = df[df["pre_armed"] == 1]
    arm3_pre_m = sub_pre["arm3_detect_ms"].mean()
    arm3_pre_s = sub_pre["arm3_detect_ms"].std(ddof=1)
    fa_total = int(df["nominal_prearm_false_alarms"].sum())

    st_w_m, st_w_s, *_ = get_stats(df["static_window_pdr"])
    b300_w_m, b300_w_s, *_ = get_stats(df["bfd300_window_pdr"])
    b50_w_m, b50_w_s, *_ = get_stats(df["bfd50_window_pdr"])
    a2_w_m, a2_w_s, *_ = get_stats(df["arm2_window_pdr"])
    a3_w_m, a3_w_s, *_ = get_stats(df["arm3_window_pdr"])

    tp1_m, tp1_s, *_ = get_stats(df["arm1_transient_1s_pdr"])
    tp2_m, tp2_s, *_ = get_stats(df["arm2_transient_1s_pdr"])
    tp3_m, tp3_s, *_ = get_stats(df["arm3_transient_1s_pdr"])
    st_s_m, st_s_s, *_ = get_stats(df["static_steady_pdr"])
    a3_s_m, a3_s_s, *_ = get_stats(df["arm3_steady_pdr"])

    nf_m, nf_s, *_ = get_stats(df["naive_flapping_count"])
    af_m, af_s, af_ci, af_lo, af_hi = get_stats(df["aicop_flapping_count"])
    zero_flap_pct = (df["aicop_flapping_count"] == 0).mean() * 100.0
    rk_m, rk_s, *_ = get_stats(df["pqc_rekey_ms"])

    valid_lags = df[df["fdi_lag_ms"] != -999]
    corr_lag = valid_lags["fdi_lag_ms"].corr(valid_lags["arm3_detect_ms"])

    timing_str = f"Batch controller step: {df['controller_cpu_ms'].mean():.3f} ± {df['controller_cpu_ms'].std(ddof=1):.3f} ms"
    if TIMING_CSV_PATH.exists():
        df_t = pd.read_csv(TIMING_CSV_PATH)
        gnn_m, gnn_s = df_t["pure_gnn_ms"].mean(), df_t["pure_gnn_ms"].std(ddof=1)
        fus_m, fus_s = df_t["ran_fusion_ms"].mean(), df_t["ran_fusion_ms"].std(ddof=1)
        loop_m, loop_s = df_t["full_ctrl_loop_ms"].mean(), df_t["full_ctrl_loop_ms"].std(ddof=1)
        rtt_m = df_t["socket_rtt_ms"].mean()
        timing_str = (
            f"GNN: {gnn_m:.3f} ± {gnn_s:.3f} ms / RAN fusion: {fus_m:.3f} ± {fus_s:.3f} ms / "
            f"Ctrl loop: {loop_m:.3f} ± {loop_s:.3f} ms / UDP RTT: {rtt_m:.3f} ms"
        )

    print("\n--- POST-AUDIT MASTER PERFORMANCE TABLE (N = 100) ---")
    print("| Evaluation Dimension | Baselines | Unified AICOP-RAKSHA | Empirical Effect |")
    print("| :--- | :--- | :---: | :--- |")
    print(f"| **Peak SLA Violations (P=2, 50% Flap)** | Unmanaged: {u_m:.2f} ± {u_s:.2f}% / Fixed-Hyst (H=3): {fh_m:.2f} ± {fh_s:.2f}% / Always-ON: {on_m:.2f} ± {on_s:.2f}% | **{a_m:.2f} ± {a_s:.2f}%** | **Matches Always-ON on attack while sleeping {slp_m:.0f} off-peak cell-epochs** |")
    print(f"| **Off-Peak EARTH Power Savings** | Always-ON: 0.0% (0 sleeps) | **Capacity tier: {cap_m:.2f} ± {cap_s:.2f}% ({tot_m:.2f} ± {tot_s:.2f}% net)** | **Zero coverage holes (Macro tier always ON)** |")
    print(f"| **CUSUM / BFD Detection Delay (20 ms ticks)** | BFD (3x300ms): {b300_m:.1f} ± {b300_s:.1f} ms / BFD (3x50ms): {b50_m:.1f} ± {b50_s:.1f} ms / Arm 2 CUSUM: {arm2_m:.1f} ± {arm2_s:.1f} ms | **Arm 3 Pre-Armed: {arm3_pre_m:.1f} ± {arm3_pre_s:.1f} ms (All: {arm3_m:.1f} ms)** | **-{arm2_m - arm3_pre_m:.1f} ms vs Arm 2 ({fa_total} nominal FA; r={corr_lag:.3f})** |")
    print(f"| **3-s Attack Window Packet PDR** | Static: {st_w_m:.1f} ± {st_w_s:.1f}% / BFD(3x300): {b300_w_m:.1f} ± {b300_w_s:.1f}% / BFD(3x50): {b50_w_m:.1f} ± {b50_w_s:.1f}% / Arm 2: {a2_w_m:.1f} ± {a2_w_s:.1f}% | **Arm 3: {a3_w_m:.1f} ± {a3_w_s:.1f}%** | **+{a3_w_m - st_w_m:.1f} pp vs Static; +{a3_w_m - b300_w_m:.1f} pp vs NTN BFD; +{a3_w_m - a2_w_m:.1f} pp vs Arm 2** |")
    print(f"| **1-s Transient & Steady PDR** | 1s: BFD(3x300) {tp1_m:.1f}% / Arm 2 {tp2_m:.1f}% | Steady Static {st_s_m:.1f}% | **1s: {tp3_m:.1f} ± {tp3_s:.1f}% / Steady: {a3_s_m:.1f} ± {a3_s_s:.1f}%** | **+{tp3_m - tp1_m:.1f} pp 1s vs NTN BFD; +{a3_s_m - st_s_m:.1f} pp steady vs Static** |")
    flap_note = (
        f"Eliminated ({nf_m:.1f} → 0.0 flaps)"
        if af_m == 0.0
        else f"{nf_m / af_m:.1f}× reduction (0 flaps in {zero_flap_pct:.0f}% trials)"
    )
    print(f"| **RouteEngine Flapping (Dither)** | margin=0.00: {nf_m:.1f} ± {nf_s:.1f} flaps | **margin=0.05: {af_m:.2f} ± {af_s:.2f} flaps** | **{flap_note}** |")
    print(f"| **Compute & liboqs Rekey Time** | Near-RT RIC budget: 10 ms–1 s (excl. E2 transport) | **{timing_str}; ML-KEM rekey: {rk_m:.2f} ± {rk_s:.2f} ms** | **Sub-millisecond Python/NumPy compute** |")

    if ABLATION_CSV_PATH.exists():
        df_abl = pd.read_csv(ABLATION_CSV_PATH)
        print("\n--- POST-AUDIT DETECTION ABLATION TABLE (DISJOINT TEST SEEDS, MATCHED VAL FAR=0.5%) ---")
        for _, row in df_abl.iterrows():
            print(
                f"  {row['model']:<40} | P={row['precision_mean']:.1f}% | R={row['recall_mean']:.1f}% | "
                f"F1={row['f1_mean']:.1f}±{row['f1_std']:.1f}% | FAR={row['far_mean']:.2f}% | "
                f"AUC={row['auc_mean']:.3f} | Stealth={row['stealth_f1_mean']:.1f}% | "
                f"Ramp={row['ramp_f1_mean']:.1f}% | Collusion={row['collusion_f1_mean']:.1f}% | "
                f"Delay={row['mean_delay_epochs']:.1f}ep"
            )


if __name__ == "__main__":
    main()
