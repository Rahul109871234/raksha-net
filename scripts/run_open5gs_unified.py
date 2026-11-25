#!/usr/bin/env python3
"""
scripts/run_open5gs_unified.py
==============================
Unified Validation: Open5GS 5G Core + AICOP-RAKSHA Architecture (Non-Oracle).
"""

from __future__ import annotations

import csv
import logging
import pathlib
import random
import sys
import time
from typing import Dict, List, Tuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from common.interfaces import LinkTelemetry
from controller.security_engine import BACKEND as SEC_BACKEND
from controller.unified_controller import UnifiedController, UnifiedSystemMetrics
from emulator.open5gs_backend import Open5GSBackend

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("raksha.open5gs_unified")

RESULTS_DIR = pathlib.Path("results")
RESULTS_DIR.mkdir(exist_ok=True)


def synthesize_reported_ran_metrics(
    open5gs_samples: Dict[str, LinkTelemetry],
    num_cells: int = 12,
    corrupted_cells: List[str] | None = None,
    stealth_cells: List[str] | None = None,
    rng: random.Random | None = None,
) -> Tuple[Dict[str, Tuple[float, float]], Dict[str, float]]:
    """
    Produces reported O-RAN observations and an evaluation-only `true_loads` map.
    The detector only receives `reported_batch` via non-oracle `build_non_oracle_features`.
    """
    if rng is None:
        rng = random.Random(42)
    corrupted_cells = corrupted_cells or []
    stealth_cells = stealth_cells or []

    gw_tel = open5gs_samples.get("A-GW")
    base_core_latency = gw_tel.latency_ms if gw_tel else 5.0
    base_core_loss = gw_tel.loss if gw_tel else 0.0

    reported_batch: Dict[str, Tuple[float, float]] = {}
    true_loads: Dict[str, float] = {}

    for i in range(num_cells):
        cid = f"gNB-{i+1:02d}"
        true_l = min(0.95, max(0.10, 0.50 + (base_core_latency - 5.0) * 0.02 + rng.uniform(-0.03, 0.03)))
        true_s = min(0.95, max(0.15, 0.80 - base_core_loss * 0.5 + rng.uniform(-0.02, 0.02)))
        true_loads[cid] = round(true_l, 3)

        if cid in corrupted_cells:
            rep_l = min(0.95, max(0.05, 0.12 + rng.uniform(-0.02, 0.02)))
            rep_s = min(0.95, max(0.10, 0.35 + rng.uniform(-0.03, 0.03)))
        elif cid in stealth_cells:
            rep_l = min(0.95, max(0.05, true_l - rng.uniform(0.10, 0.14)))
            rep_s = min(0.95, max(0.10, true_s - rng.uniform(0.08, 0.12)))
        else:
            rep_l = min(0.95, max(0.05, true_l + rng.uniform(-0.02, 0.02)))
            rep_s = min(0.95, max(0.10, true_s + rng.uniform(-0.02, 0.02)))

        reported_batch[cid] = (round(rep_l, 3), round(rep_s, 3))
    return reported_batch, true_loads


def run_unified_open5gs_experiment(num_cycles: int = 25) -> pathlib.Path:
    print("\n" + "=" * 90)
    print("   AICOP-RAKSHA <-> Open5GS LIVE 5G CORE VALIDATION EXPERIMENT (NON-ORACLE)")
    print(f"   Cryptography Engine : {SEC_BACKEND}")
    print("=" * 90 + "\n")

    links = ["A-GW", "GW-LEO1", "GW-LEO2", "LEO1-B", "LEO2-B"]
    backend = Open5GSBackend(
        link_ids=links,
        probe_interval_s=0.8,
        ping_count=8,
        setup_kernel_veth=True,
    )

    daemon_status = backend.check_daemons()
    live_daemons = sum(1 for up in daemon_status.values() if up)
    print(f"[Open5GS Status] {live_daemons}/{len(daemon_status)} daemons running")

    controller = UnifiedController(
        num_cells=12,
        w_ran_threat=0.40,
        w_ntn_threat=0.60,
        failover_threshold=0.30,
        hysteresis_barrier=0.05,
        dt_ms=100,
    )

    rng = random.Random(42)
    # Warm up non-oracle EWMA baseline on nominal traffic
    nom_samples = {lid: backend.sample(lid) for lid in links}
    for _ in range(10):
        rep_w, _ = synthesize_reported_ran_metrics(nom_samples, 12, [], [], rng)
        controller.aicop.build_non_oracle_features(rep_w)

    attack_cells_gross = ["gNB-03", "gNB-07"]
    attack_cells_stealth = ["gNB-09", "gNB-10"]
    records = []

    try:
        for tick in range(1, num_cycles + 1):
            backend.tick(dt_ms=100)
            is_attack = 6 <= tick <= 15

            if tick == 6:
                backend.set_profile("GW-LEO1", "severe")
                backend.set_profile("LEO1-B", "severe")
            elif tick == 16:
                backend.set_profile("GW-LEO1", "normal")
                backend.set_profile("LEO1-B", "normal")

            ntn_samples = {lid: backend.sample(lid) for lid in links}
            rep_batch, true_loads = synthesize_reported_ran_metrics(
                ntn_samples,
                num_cells=12,
                corrupted_cells=attack_cells_gross if is_attack else [],
                stealth_cells=attack_cells_stealth if is_attack else [],
                rng=rng,
            )
            ran_feats = controller.aicop.build_non_oracle_features(rep_batch, alpha=0.10)
            metrics: UnifiedSystemMetrics = controller.step(
                tick, ran_feats, ntn_samples, true_loads=true_loads
            )

            records.append(
                {
                    "tick": tick,
                    "active_route": metrics.active_ntn_route,
                    "corrupted_cells_count": metrics.ran_corrupted_cells,
                    "sla_violation_risk_pct": metrics.ran_sla_violations,
                    "ntn_pdr_pct": metrics.ntn_pdr,
                    "gw_leo1_latency_ms": ntn_samples["GW-LEO1"].latency_ms,
                    "gw_leo1_loss": ntn_samples["GW-LEO1"].loss,
                    "gw_leo2_latency_ms": ntn_samples["GW-LEO2"].latency_ms,
                    "joint_threat_score": metrics.joint_anomaly_score,
                    "pqc_active": metrics.pqc_session_active,
                    "failover_latency_ms": metrics.failover_latency_ms,
                    "status": metrics.status_summary,
                }
            )
            print(
                f"T+{tick:02d} | Route={metrics.active_ntn_route} | Corrupt={metrics.ran_corrupted_cells} | "
                f"PDR={metrics.ntn_pdr:.1f}% | Threat={metrics.joint_anomaly_score:.2f} | {metrics.status_summary}"
            )
            time.sleep(0.15)
    finally:
        backend.stop()

    out_csv = RESULTS_DIR / "open5gs_unified_experiment.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        writer.writeheader()
        writer.writerows(records)

    print(f"\n[EXPERIMENT COMPLETE] Results saved to: {out_csv}")
    return out_csv


if __name__ == "__main__":
    run_unified_open5gs_experiment(num_cycles=25)
