#!/usr/bin/env python3
"""
scripts/benchmark_real_timing.py
================================
Wall-Clock Compute & Socket Timing Benchmark (Post-Audit).

Fixes Audit F10:
  - Uses exact 3x4 planar grid adjacency from UnifiedAICOPBridge (no row-wrap bug).
  - Benchmarks both L1-GNN inference (`infer_cell_trust`), the full sequential
    innovation + GNN path (`UnifiedAICOPBridge.evaluate_ran_fleet`), and
    `UnifiedController.step()`.
  - Saves ALL 500 iterations to `results/real_timing_benchmark.csv` so printed
    mean/std and CSV match 1-to-1.
  - Compares strictly against the O-RAN Near-RT RIC 10 ms - 1 s loop budget
    (removing the unsourced 8.4 ms figure) and notes that E2AP/RMR/KPM transport
    is excluded.
"""

from __future__ import annotations

import os
import pathlib
import socket
import statistics as st
import sys
import time
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from common.interfaces import LinkTelemetry
from controller.aicop_bridge import GraphSAGETrustEngine, UnifiedAICOPBridge
from controller.unified_controller import UnifiedController

RESULTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)


def benchmark_gnn_and_controller(n_iterations: int = 500):
    print("=" * 84)
    print(" 1. WALL-CLOCK COMPUTE TIMING (PYTHON / NUMPY ONLY; EXCLUDES E2 TRANSPORT)")
    print("=" * 84)

    bridge = UnifiedAICOPBridge(num_cells=12, use_bayesian=True)
    engine = bridge.trust_engine
    adjacency = bridge.adjacency
    dummy_feats = {f"gNB-{i+1:02d}": [0.45, 0.75, 0.45, 0.75] for i in range(12)}

    for _ in range(50):
        engine.infer_cell_trust(dummy_feats, adjacency)
        bridge.evaluate_ran_fleet(dummy_feats)

    gnn_times_ms = []
    for _ in range(n_iterations):
        t0 = time.perf_counter()
        engine.infer_cell_trust(dummy_feats, adjacency)
        gnn_times_ms.append((time.perf_counter() - t0) * 1000.0)

    ran_fusion_ms = []
    for _ in range(n_iterations):
        t0 = time.perf_counter()
        bridge.evaluate_ran_fleet(dummy_feats)
        ran_fusion_ms.append((time.perf_counter() - t0) * 1000.0)

    ctrl = UnifiedController(num_cells=12, enable_pre_arm=True)
    dummy_ntn = {
        "A-GW": LinkTelemetry("A-GW", 1000, 5.0, 0.5, 0.01, 50.0, 0.1),
        "GW-LEO1": LinkTelemetry("GW-LEO1", 1000, 25.0, 2.0, 0.01, 8.0, 0.2),
        "LEO1-B": LinkTelemetry("LEO1-B", 1000, 8.0, 0.5, 0.01, 50.0, 0.1),
        "GW-LEO2": LinkTelemetry("GW-LEO2", 1000, 26.0, 2.0, 0.01, 8.0, 0.2),
        "LEO2-B": LinkTelemetry("LEO2-B", 1000, 8.0, 0.5, 0.01, 50.0, 0.1),
    }

    for _ in range(50):
        ctrl.step(1, dummy_feats, dummy_ntn)

    ctrl_loop_times_ms = []
    for t_step in range(n_iterations):
        t0 = time.perf_counter()
        ctrl.step(t_step, dummy_feats, dummy_ntn)
        ctrl_loop_times_ms.append((time.perf_counter() - t0) * 1000.0)

    def _p95(xs):
        return sorted(xs)[int(0.95 * len(xs))]

    print(f"  Iterations Recorded                : {n_iterations}")
    print(f"  1-Layer GNN Pass (12 Cells)        : {st.mean(gnn_times_ms):.4f} +/- {st.stdev(gnn_times_ms):.4f} ms (p95: {_p95(gnn_times_ms):.4f} ms)")
    print(f"  Full RAN Fusion (GNN + Drift + ES) : {st.mean(ran_fusion_ms):.4f} +/- {st.stdev(ran_fusion_ms):.4f} ms (p95: {_p95(ran_fusion_ms):.4f} ms)")
    print(f"  Full UnifiedController Step        : {st.mean(ctrl_loop_times_ms):.4f} +/- {st.stdev(ctrl_loop_times_ms):.4f} ms (p95: {_p95(ctrl_loop_times_ms):.4f} ms)")
    print("  O-RAN Near-RT RIC Loop Range       : 10 ms to 1 s (E2AP/ASN.1/RMR transport excluded)")

    return gnn_times_ms, ran_fusion_ms, ctrl_loop_times_ms


def benchmark_socket_failover_latency(n_trials: int = 500):
    print("\n" + "=" * 84)
    print(" 2. LOOPBACK SOCKET RTT & CONTROLLER DECISION TIMING")
    print("=" * 84)

    server_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server_sock.bind(("127.0.0.1", 0))
    server_port = server_sock.getsockname()[1]
    server_sock.settimeout(0.05)
    client_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    rtts_ms = []
    failovers_ms = []
    ctrl = UnifiedController(num_cells=12, enable_pre_arm=True)
    ctrl.detector.pre_arm("GW-LEO1", primed_s0=1.0)
    severe_ntn = {
        "A-GW": LinkTelemetry("A-GW", 1000, 5.0, 0.5, 0.01, 50.0, 0.1),
        "GW-LEO1": LinkTelemetry("GW-LEO1", 1000, 150.0, 20.0, 0.75, 8.0, 0.9),
        "LEO1-B": LinkTelemetry("LEO1-B", 1000, 8.0, 0.5, 0.01, 50.0, 0.1),
        "GW-LEO2": LinkTelemetry("GW-LEO2", 1000, 26.0, 2.0, 0.02, 8.0, 0.2),
        "LEO2-B": LinkTelemetry("LEO2-B", 1000, 8.0, 0.5, 0.01, 50.0, 0.1),
    }
    dummy_ran = {f"gNB-{i+1:02d}": [0.5, 0.7, 0.5, 0.7] for i in range(12)}

    for trial in range(n_trials):
        payload = b"PING_" + os.urandom(64)
        t0 = time.perf_counter()
        client_sock.sendto(payload, ("127.0.0.1", server_port))
        try:
            server_sock.recvfrom(1024)
            rtts_ms.append((time.perf_counter() - t0) * 1000.0)
        except socket.timeout:
            rtts_ms.append(50.0)

        t_onset = time.perf_counter()
        ctrl.step(trial, dummy_ran, severe_ntn)
        failovers_ms.append((time.perf_counter() - t_onset) * 1000.0)

    server_sock.close()
    client_sock.close()

    print(f"  OS Loopback Socket RTT (UDP)       : {st.mean(rtts_ms):.4f} +/- {st.stdev(rtts_ms):.4f} ms")
    print(f"  Controller Decision Time           : {st.mean(failovers_ms):.4f} +/- {st.stdev(failovers_ms):.4f} ms")
    print("=" * 84)

    return rtts_ms, failovers_ms


def main():
    n_iter = 500
    gnn_ms, fusion_ms, ctrl_ms = benchmark_gnn_and_controller(n_iter)
    rtt_ms, fo_ms = benchmark_socket_failover_latency(n_iter)

    df = pd.DataFrame({
        "pure_gnn_ms": gnn_ms,
        "ran_fusion_ms": fusion_ms,
        "full_ctrl_loop_ms": ctrl_ms,
        "socket_rtt_ms": rtt_ms,
        "controller_decision_ms": fo_ms,
    })
    out_csv = RESULTS_DIR / "real_timing_benchmark.csv"
    df.to_csv(out_csv, index=False)
    print(f"\n[OK] Saved all {len(df)} benchmark iterations to: {out_csv}")


if __name__ == "__main__":
    main()
