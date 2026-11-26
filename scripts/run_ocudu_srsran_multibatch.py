#!/usr/bin/env python3
"""
scripts/run_ocudu_srsran_multibatch.py
======================================
Multi-seed live 5G-SA validation runner over:
  Open5GS 5GC <-> OCUDU gNodeB <-> GNU Radio ZMQ <-> srsRAN srsUE
  with dual Linux veth NTN feeder paths (R1/R2) + DN app server (10.99.0.1:18080).

Launches the 5G-SA stack once (with --launch) and executes N independent seeded
trials, resetting R1 route, RF jammer, and UnifiedController state between seeds.
Outputs:
  - results/ocudu_srsran_multibatch_ticks.csv
  - results/ocudu_srsran_multibatch_summary.csv
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import math
import pathlib
import random
import statistics
import sys
import time
from typing import Dict, List

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from controller.security_engine import BACKEND as SEC_BACKEND
from controller.unified_controller import UnifiedController, UnifiedSystemMetrics
from emulator.ocudu_srsran_backend import OcuduSrsranBackend
from scripts.run_ocudu_srsran_live import _launch_5g_sa_stack, _ran_telemetry_from_phy

RESULTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)


def _mean_std_ci(vals: List[float]) -> Dict[str, float]:
    if not vals:
        return {"mean": 0.0, "std": 0.0, "ci95": 0.0}
    m = statistics.mean(vals)
    s = statistics.stdev(vals) if len(vals) > 1 else 0.0
    ci = 1.96 * s / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
    return {"mean": m, "std": s, "ci95": ci}


def run_multibatch(
    seeds: List[int],
    cycles: int = 18,
    settle_s: float = 4.0,
    launch: bool = False,
) -> pathlib.Path:
    print("\n" + "=" * 92)
    print(f"  RAKSHA-NET LIVE 5G-SA MULTI-SEED BATCH ({len(seeds)} seeds x {cycles} ticks)")
    print(f"  PQC Cryptography Engine: {SEC_BACKEND}")
    print("=" * 92)

    cleanup = None
    rf_ctrl_addr = None
    if launch:
        rf_ctrl_addr, cleanup = _launch_5g_sa_stack()

    backend = OcuduSrsranBackend(probe_interval_s=1.2, rf_ctrl_addr=rf_ctrl_addr)
    all_ticks: List[Dict[str, object]] = []
    summaries: List[Dict[str, object]] = []

    try:
        for idx, seed in enumerate(seeds, 1):
            print(f"\n--- [Seed {idx}/{len(seeds)}: seed={seed}] Resetting R1 & settling {settle_s:.1f}s ---")
            backend.set_profile("GW-LEO1", "normal")
            backend.apply_route("R1")
            time.sleep(settle_s)

            controller = UnifiedController(
                num_cells=12,
                w_ran_threat=0.40,
                w_ntn_threat=0.60,
                failover_threshold=0.30,
                hysteresis_barrier=0.05,
                dt_ms=100,
            )
            rng = random.Random(seed)
            for _ in range(10):
                rep_w, _ = _ran_telemetry_from_phy(backend.latest_phy_snapshot(), [], [], rng)
                controller.aicop.build_non_oracle_features(rep_w)

            prev_route = controller.active_route_id
            prev_sec_events = len(controller.sec.events)
            init_key_id = hashlib.sha256(controller.sec.session_key).hexdigest()[:12]

            snap0 = backend.latest_phy_snapshot()
            n3_in_start = float(snap0.get("n3_in", 0.0))
            n3_out_start = float(snap0.get("n3_out", 0.0))

            failover_ms = 0.0
            rekey_ms = 0.0
            attack_ts = None
            recovery_tick = None
            recovery_s = None
            baseline_pdrs: List[float] = []
            attack_pdrs: List[float] = []
            recovered_pdrs: List[float] = []
            aead_flags: List[bool] = []
            final_key_id = init_key_id
            final_status = ""

            for tick in range(1, cycles + 1):
                backend.tick(100)
                is_attack = 4 <= tick <= 10
                if tick == 4:
                    backend.set_profile("GW-LEO1", "severe")
                elif tick == 11:
                    backend.set_profile("GW-LEO1", "normal")

                phy = backend.latest_phy_snapshot()
                ntn_samples = {lid: backend.sample(lid) for lid in backend.link_ids}
                rep_batch, true_loads = _ran_telemetry_from_phy(
                    phy,
                    corrupted=["gNB-03", "gNB-07"] if is_attack else [],
                    stealth=["gNB-09", "gNB-10"] if is_attack else [],
                    rng=rng,
                )
                ran_feats = controller.aicop.build_non_oracle_features(rep_batch, alpha=0.10)
                metrics: UnifiedSystemMetrics = controller.step(tick, ran_feats, ntn_samples, true_loads=true_loads)
                if metrics.active_ntn_route != prev_route:
                    backend.apply_route(metrics.active_ntn_route)

                now_ts = round(time.time(), 6)
                if tick == 4:
                    attack_ts = now_ts
                if metrics.failover_latency_ms > 0 and failover_ms == 0.0:
                    failover_ms = float(metrics.failover_latency_ms)

                ml_kem_rekey_ms_val = ""
                if len(controller.sec.events) > prev_sec_events:
                    last_evt = controller.sec.events[-1]
                    rekey_ms = round(float(getattr(last_evt, "rekey_ms", 0.0)), 4)
                    ml_kem_rekey_ms_val = rekey_ms
                    prev_sec_events = len(controller.sec.events)

                prev_route = metrics.active_route_id if hasattr(metrics, "active_route_id") else metrics.active_ntn_route
                pqc_key_id = hashlib.sha256(controller.sec.session_key).hexdigest()[:12]
                final_key_id = pqc_key_id

                pqc_aead_ok = False
                try:
                    probe_ct = controller.sec.send_message(b"raksha-pqc-verify")
                    pqc_aead_ok = controller.sec.receive_message(probe_ct) == b"raksha-pqc-verify"
                except Exception:
                    pqc_aead_ok = False
                aead_flags.append(pqc_aead_ok)

                ue_to_upf_ok = (phy.get("ping_loss", 1.0) < 0.2 and phy.get("ping_rtt", 999.0) < 500.0)
                ue_to_app_ok = bool(phy.get("app_ok", 0.0) == 1.0)
                e2e_ok = (ue_to_upf_ok and ue_to_app_ok)
                ue_measured_pdr = round((1.0 - phy.get("ping_loss", 1.0)) * 100.0, 2)

                if tick <= 3:
                    baseline_pdrs.append(ue_measured_pdr)
                elif 4 <= tick <= 10:
                    attack_pdrs.append(ue_measured_pdr)
                else:
                    recovered_pdrs.append(ue_measured_pdr)

                if tick >= 5 and metrics.active_ntn_route == "R2" and e2e_ok and recovery_tick is None:
                    recovery_tick = tick
                    if attack_ts is not None:
                        recovery_s = round(now_ts - attack_ts, 3)

                status_out = metrics.status_summary
                if status_out == "NOMINAL_OPERATIONS" and not e2e_ok:
                    status_out = "E2E_SERVICE_UNVERIFIED (UE_APP_OR_PING_DOWN)"
                final_status = status_out

                all_ticks.append(
                    {
                        "seed": seed,
                        "tick": tick,
                        "timestamp": now_ts,
                        "active_route": metrics.active_ntn_route,
                        "corrupted_cells": metrics.ran_corrupted_cells,
                        "ue_measured_pdr_pct": ue_measured_pdr,
                        "ue_to_upf_ok": ue_to_upf_ok,
                        "ue_to_app_ok": ue_to_app_ok,
                        "e2e_service_verified": e2e_ok,
                        "ping_rtt_ms": round(phy.get("ping_rtt", 0.0), 2),
                        "app_rtt_ms": phy.get("app_rtt_ms", 999.0),
                        "srsue_dl_mcs": phy.get("dl_mcs", 0.0),
                        "srsue_dl_brate_kbps": round(phy.get("dl_brate", 0.0) / 1000.0, 2),
                        "n3_gtp_in": phy.get("n3_in", 0.0),
                        "n3_gtp_out": phy.get("n3_out", 0.0),
                        "leo2_measured_rtt_ms": phy.get("leo2_rtt_ms", 0.0),
                        "pqc_suite": controller.sec.suite.name,
                        "pqc_key_id": pqc_key_id,
                        "pqc_aead_verified": pqc_aead_ok,
                        "ml_kem_rekey_ms": ml_kem_rekey_ms_val,
                        "failover_ms": metrics.failover_latency_ms,
                        "status": status_out,
                    }
                )
                time.sleep(1.0)

            snap_end = backend.latest_phy_snapshot()
            n3_in_delta = int(max(0.0, float(snap_end.get("n3_in", 0.0)) - n3_in_start))
            n3_out_delta = int(max(0.0, float(snap_end.get("n3_out", 0.0)) - n3_out_start))

            summary_row = {
                "seed": seed,
                "failover_ms": round(failover_ms, 3),
                "ml_kem_rekey_ms": round(rekey_ms, 4),
                "pqc_key_rotated": (final_key_id != init_key_id),
                "pqc_aead_all_ok": all(aead_flags),
                "baseline_pdr_pct": round(statistics.mean(baseline_pdrs), 2) if baseline_pdrs else 0.0,
                "attack_min_pdr_pct": round(min(attack_pdrs), 2) if attack_pdrs else 0.0,
                "recovered_pdr_pct": round(statistics.mean(recovered_pdrs), 2) if recovered_pdrs else 0.0,
                "e2e_recovery_tick": recovery_tick if recovery_tick is not None else -1,
                "e2e_recovery_s": recovery_s if recovery_s is not None else -1.0,
                "n3_gtp_in_delta": n3_in_delta,
                "n3_gtp_out_delta": n3_out_delta,
                "final_status": final_status,
            }
            summaries.append(summary_row)
            print(
                f"  [Seed {seed} DONE] failover={summary_row['failover_ms']}ms | "
                f"rekey={summary_row['ml_kem_rekey_ms']}ms | "
                f"base={summary_row['baseline_pdr_pct']}% -> min={summary_row['attack_min_pdr_pct']}% -> "
                f"rec={summary_row['recovered_pdr_pct']}% | e2e_rec_tick={summary_row['e2e_recovery_tick']} | "
                f"N3+={n3_in_delta}/{n3_out_delta}"
            )
    finally:
        backend.stop()
        if cleanup is not None:
            cleanup()

    ticks_csv = RESULTS_DIR / "ocudu_srsran_multibatch_ticks.csv"
    summary_csv = RESULTS_DIR / "ocudu_srsran_multibatch_summary.csv"
    if all_ticks:
        with open(ticks_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(all_ticks[0].keys()))
            w.writeheader()
            w.writerows(all_ticks)
    if summaries:
        with open(summary_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(summaries[0].keys()))
            w.writeheader()
            w.writerows(summaries)

    print("\n" + "=" * 92)
    print(f"  MULTI-SEED LIVE 5G-SA SUMMARY (N = {len(summaries)} seeds)")
    for key, label, unit in [
        ("failover_ms", "Failover latency", "ms"),
        ("ml_kem_rekey_ms", "ML-KEM-768 rekey", "ms"),
        ("baseline_pdr_pct", "Baseline PDR (T1-3)", "%"),
        ("attack_min_pdr_pct", "Attack min PDR", "%"),
        ("recovered_pdr_pct", "Recovered PDR (T11+)", "%"),
        ("e2e_recovery_s", "E2E recovery time", "s"),
    ]:
        vals = [float(r[key]) for r in summaries if float(r[key]) >= 0]
        st = _mean_std_ci(vals)
        print(f"  - {label:22s}: {st['mean']:.3f} +/- {st['std']:.3f} {unit} (95% CI +/- {st['ci95']:.3f})")
    print(f"  Saved -> {summary_csv}")
    print(f"  Saved -> {ticks_csv}")
    print("=" * 92)
    return summary_csv


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 107, 211, 389, 523])
    ap.add_argument("--cycles", type=int, default=18)
    ap.add_argument("--settle-s", type=float, default=4.0)
    ap.add_argument("--launch", action="store_true")
    args = ap.parse_args()
    run_multibatch(seeds=args.seeds, cycles=args.cycles, settle_s=args.settle_s, launch=args.launch)
