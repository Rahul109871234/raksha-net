#!/usr/bin/env python3
"""
scripts/run_ocudu_srsran_live.py
================================
Live End-to-End 5G-SA Validation:
  Open5GS 5GC <-> OCUDU gNodeB <-> GNU Radio ZMQ RF Channel <-> srsRAN srsUE
  integrated with RAKSHA-NET (`UnifiedController` + Causal Bayesian GraphSAGE + `liboqs-ML-KEM-768`).

Usage:
  # Attach to already-running Open5GS + OCUDU gNB + srsUE:
  python3 scripts/run_ocudu_srsran_live.py

  # Or manage full 5G-SA bring-up & clean shutdown automatically:
  python3 scripts/run_ocudu_srsran_live.py --launch
"""
from __future__ import annotations

import argparse
import csv
import os
import pathlib
import pty
import random
import socket
import subprocess
import sys
import time
from typing import Dict, List, Tuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from controller.security_engine import BACKEND as SEC_BACKEND
from controller.unified_controller import UnifiedController, UnifiedSystemMetrics
from emulator.ocudu_srsran_backend import DEFAULT_TESTBED_DIR, OcuduSrsranBackend, get_ue_pdu_ip

RESULTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)

_GR_BRIDGE_CODE = r"""
import signal, socket, sys, threading
from gnuradio import analog, blocks, gr, zeromq

ctrl_port = int(sys.argv[1])

class ControllableSingleUeRfBridge(gr.top_block):
    def __init__(self):
        super().__init__("ControllableSingleUeRfBridge")
        srate = 23.04e6
        tmo = 100
        hwm = -1
        self.dl_src = zeromq.req_source(gr.sizeof_gr_complex, 1, "tcp://127.0.0.1:2000", tmo, False, hwm, False)
        self.dl_thr = blocks.throttle(gr.sizeof_gr_complex, srate, True)
        self.jam = analog.noise_source_c(analog.GR_GAUSSIAN, 0.002, 42)
        self.dl_add = blocks.add_cc(1)
        self.dl_snk = zeromq.rep_sink(gr.sizeof_gr_complex, 1, "tcp://*:2100", tmo, False, hwm, True)
        self.ul_src = zeromq.req_source(gr.sizeof_gr_complex, 1, "tcp://10.201.0.6:2101", tmo, False, hwm, False)
        self.ul_snk = zeromq.rep_sink(gr.sizeof_gr_complex, 1, "tcp://127.0.0.1:2001", tmo, False, hwm, True)
        self.connect(self.dl_src, self.dl_thr, (self.dl_add, 0))
        self.connect(self.jam, (self.dl_add, 1))
        self.connect(self.dl_add, self.dl_snk)
        self.connect(self.ul_src, self.ul_snk)

tb = ControllableSingleUeRfBridge()

def ctrl_loop():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", ctrl_port))
    while True:
        data, _ = sock.recvfrom(256)
        try:
            tb.jam.set_amplitude(float(data.decode().strip()))
        except Exception:
            pass

threading.Thread(target=ctrl_loop, daemon=True).start()
def stop_handler(*_):
    tb.stop(); tb.wait(); sys.exit(0)
signal.signal(signal.SIGTERM, stop_handler)
signal.signal(signal.SIGINT, stop_handler)
tb.start()
signal.pause()
"""


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _launch_5g_sa_stack():
    o5 = str(DEFAULT_TESTBED_DIR / "5G_Core_Network")
    gnb_dir = str(DEFAULT_TESTBED_DIR / "Next_Generation_Node_B")
    ue_dir = str(DEFAULT_TESTBED_DIR / "User_Equipment")

    subprocess.run(["sudo", "pkill", "-9", "-x", "srsue"], capture_output=True)
    subprocess.run(["sudo", "pkill", "-9", "-x", "gnb"], capture_output=True)
    subprocess.run(["pkill", "-9", "-f", "multi_ue_scenario.py"], capture_output=True)
    subprocess.run(["pkill", "-9", "-f", "ControllableSingleUeRfBridge"], capture_output=True)

    print("[Launch 1/4] Starting Open5GS 5GC...")
    subprocess.run(["bash", "./run.sh"], cwd=o5, check=True, capture_output=True, text=True, timeout=240)
    time.sleep(6.0)

    print("[Launch 2/4] Setting up ue1 netns + GNU Radio ZMQ RF channel...")
    subprocess.run(["sudo", "./install_scripts/setup_ue_namespace.sh", "1"], cwd=ue_dir, check=True)
    ctrl_port = _free_udp_port()
    p_gr = subprocess.Popen(
        ["python3", "-c", _GR_BRIDGE_CODE, str(ctrl_port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    print("[Launch 3/4] Starting OCUDU gNodeB...")
    m_gnb, s_gnb = pty.openpty()
    gnb_out = open("/tmp/ocudu_gnb_live.log", "w")
    p_gnb = subprocess.Popen(
        ["sudo", "./ocudu/build/apps/gnb/gnb", "-c", "configs/gnb.yaml"],
        cwd=gnb_dir, stdin=s_gnb, stdout=gnb_out, stderr=subprocess.STDOUT,
    )
    gnb_log = DEFAULT_TESTBED_DIR / "Next_Generation_Node_B" / "logs" / "gnb.log"
    for _ in range(30):
        time.sleep(0.5)
        if gnb_log.exists() and "Connected to AMF" in gnb_log.read_text(errors="ignore"):
            break
    time.sleep(1.5)

    print("[Launch 4/4] Starting srsRAN srsUE & awaiting 5G-SA PDU session...")
    m_ue, s_ue = pty.openpty()
    ue_out = open("/tmp/srsue_live.log", "w", buffering=1)
    p_ue = subprocess.Popen(
        ["sudo", "ip", "netns", "exec", "ue1", "./srsRAN_4G/build/srsue/src/srsue", "configs/ue1.conf"],
        cwd=ue_dir, stdin=s_ue, stdout=s_ue, stderr=subprocess.STDOUT,
    )
    import threading
    def _pump_ue_pty():
        while p_ue.poll() is None:
            try:
                chunk = os.read(m_ue, 4096)
                if not chunk:
                    break
                ue_out.write(chunk.decode(errors="ignore"))
                ue_out.flush()
            except OSError:
                break
    threading.Thread(target=_pump_ue_pty, daemon=True).start()
    ue_ip = None
    for _ in range(90):
        time.sleep(0.5)
        ue_ip = get_ue_pdu_ip("ue1", "tun_srsue")
        if ue_ip:
            break
    if not ue_ip:
        raise RuntimeError("srsUE did not establish a 5G-SA PDU session within 45s.")
    try:
        os.write(m_ue, b"t\n")
    except Exception:
        pass
    print(f"[Launch OK] 5G-SA PDU session active: tun_srsue={ue_ip}")

    def cleanup():
        for p in (p_ue, p_gnb, p_gr):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=3)
                except Exception:
                    p.kill()
        for fd in (m_ue, s_ue, m_gnb, s_gnb):
            try:
                os.close(fd)
            except Exception:
                pass
        subprocess.run(["sudo", "pkill", "-9", "-x", "srsue"], capture_output=True)
        subprocess.run(["sudo", "pkill", "-9", "-x", "gnb"], capture_output=True)
        subprocess.run(["bash", "./stop.sh"], cwd=ue_dir, capture_output=True)
        subprocess.run(["bash", "./stop.sh"], cwd=gnb_dir, capture_output=True)
        subprocess.run(["bash", "./stop.sh"], cwd=o5, capture_output=True)

    return ("127.0.0.1", ctrl_port), cleanup


def _ran_telemetry_from_phy(
    phy: Dict[str, float],
    corrupted: List[str],
    stealth: List[str],
    rng: random.Random,
) -> Tuple[Dict[str, Tuple[float, float]], Dict[str, float]]:
    """Anchor 12-cell O-RAN observations to live srsUE PHY SINR & ping RTT."""
    raw_snr = min(30.0, max(0.0, phy.get("dl_snr", 22.0) / 5.0))
    nom_sinr = min(0.95, max(0.25, 0.55 + raw_snr * 0.012))
    nom_load = min(0.85, max(0.25, 0.50 + phy.get("dl_brate", 0.0) / 5e7))

    rep_batch: Dict[str, Tuple[float, float]] = {}
    true_loads: Dict[str, float] = {}
    for i in range(12):
        cid = f"gNB-{i+1:02d}"
        t_l = round(min(0.95, max(0.10, nom_load + rng.uniform(-0.02, 0.02))), 3)
        t_s = round(min(0.95, max(0.20, nom_sinr + rng.uniform(-0.02, 0.02))), 3)
        true_loads[cid] = t_l
        if cid in corrupted:
            rep_batch[cid] = (round(0.12 + rng.uniform(-0.02, 0.02), 3), round(0.32 + rng.uniform(-0.02, 0.02), 3))
        elif cid in stealth:
            rep_batch[cid] = (round(max(0.05, t_l - rng.uniform(0.10, 0.14)), 3), round(max(0.10, t_s - rng.uniform(0.08, 0.12)), 3))
        else:
            rep_batch[cid] = (round(t_l + rng.uniform(-0.015, 0.015), 3), round(t_s + rng.uniform(-0.015, 0.015), 3))
    return rep_batch, true_loads


def run_live_experiment(cycles: int = 15, launch: bool = False) -> pathlib.Path:
    print("\n" + "=" * 92)
    print("  RAKSHA-NET <-> Open5GS + OCUDU gNB + GNU Radio + srsRAN LIVE 5G-SA VALIDATION")
    print(f"  PQC Cryptography Engine: {SEC_BACKEND}")
    print("=" * 92)

    cleanup = None
    rf_ctrl_addr = None
    if launch:
        rf_ctrl_addr, cleanup = _launch_5g_sa_stack()

    backend = OcuduSrsranBackend(
        probe_interval_s=1.2,
        rf_ctrl_addr=rf_ctrl_addr,
    )
    controller = UnifiedController(
        num_cells=12,
        w_ran_threat=0.40,
        w_ntn_threat=0.60,
        failover_threshold=0.30,
        hysteresis_barrier=0.05,
        dt_ms=100,
    )

    rng = random.Random(42)
    records = []
    prev_route = controller.active_route_id
    prev_sec_events = len(controller.sec.events)
    try:
        for _ in range(10):
            rep_w, _ = _ran_telemetry_from_phy(backend.latest_phy_snapshot(), [], [], rng)
            controller.aicop.build_non_oracle_features(rep_w)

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

            route_switch_ts = now_ts if metrics.active_ntn_route != prev_route else ""
            prev_route = metrics.active_ntn_route

            ml_kem_rekey_ts = ""
            ml_kem_rekey_ms = ""
            if len(controller.sec.events) > prev_sec_events:
                last_evt = controller.sec.events[-1]
                ml_kem_rekey_ts = now_ts
                ml_kem_rekey_ms = round(getattr(last_evt, "rekey_ms", 0.0), 4)
                prev_sec_events = len(controller.sec.events)

            import hashlib
            pqc_key_id = hashlib.sha256(controller.sec.session_key).hexdigest()[:12]
            pqc_aead_ok = False
            try:
                probe_ct = controller.sec.send_message(b"raksha-pqc-verify")
                pqc_aead_ok = controller.sec.receive_message(probe_ct) == b"raksha-pqc-verify"
            except Exception:
                pqc_aead_ok = False

            graphsage_veto_ts = now_ts if metrics.ran_corrupted_cells > 0 else ""
            ue_to_upf_ok = (phy.get("ping_loss", 1.0) < 0.2 and phy.get("ping_rtt", 999.0) < 500.0)
            ue_to_app_ok = bool(phy.get("app_ok", 0.0) == 1.0)
            e2e_ok = (ue_to_upf_ok and ue_to_app_ok)
            ue_measured_pdr = round((1.0 - phy.get("ping_loss", 1.0)) * 100.0, 2)
            status_out = metrics.status_summary
            if status_out == "NOMINAL_OPERATIONS" and not e2e_ok:
                status_out = "E2E_SERVICE_UNVERIFIED (UE_APP_OR_PING_DOWN)"

            records.append(
                {
                    "tick": tick,
                    "timestamp": now_ts,
                    "ue_ip": backend.ue_ip,
                    "active_route": metrics.active_ntn_route,
                    "route_switch_ts": route_switch_ts,
                    "corrupted_cells": metrics.ran_corrupted_cells,
                    "graphsage_veto_ts": graphsage_veto_ts,
                    "ntn_pdr_modeled_pct": metrics.ntn_pdr,
                    "ue_measured_pdr_pct": ue_measured_pdr,
                    "ue_to_upf_ok": ue_to_upf_ok,
                    "ue_to_app_ok": ue_to_app_ok,
                    "app_rtt_ms": phy.get("app_rtt_ms", 999.0),
                    "e2e_service_verified": e2e_ok,
                    "ping_rtt_ms": round(phy.get("ping_rtt", 0.0), 2),
                    "ping_loss": round(phy.get("ping_loss", 0.0), 3),
                    "srsue_dl_mcs": phy.get("dl_mcs", 0.0),
                    "srsue_dl_brate_kbps": round(phy.get("dl_brate", 0.0) / 1000.0, 2),
                    "phy_age_s": phy.get("phy_age_s", 999.0),
                    "upf_ogstun_rx_pkts": phy.get("upf_tun_rx", 0.0),
                    "upf_ogstun_tx_pkts": phy.get("upf_tun_tx", 0.0),
                    "n3_iface": phy.get("n3_iface", ""),
                    "n3_gtp_in": phy.get("n3_in", 0.0),
                    "n3_gtp_out": phy.get("n3_out", 0.0),
                    "leo2_measured_rtt_ms": phy.get("leo2_rtt_ms", 0.0),
                    "leo2_measured_loss": phy.get("leo2_loss", 0.0),
                    "joint_threat": metrics.joint_anomaly_score,
                    "pqc_active": metrics.pqc_session_active,
                    "pqc_suite": controller.sec.suite.name,
                    "pqc_key_id": pqc_key_id,
                    "pqc_aead_verified": pqc_aead_ok,
                    "ml_kem_rekey_ts": ml_kem_rekey_ts,
                    "ml_kem_rekey_ms": ml_kem_rekey_ms,
                    "failover_ms": metrics.failover_latency_ms,
                    "status": status_out,
                }
            )
            print(
                f"T+{tick:02d} | UE={backend.ue_ip} | Route={metrics.active_ntn_route} | "
                f"Corrupt={metrics.ran_corrupted_cells} | MCS={phy.get('dl_mcs',0):.1f} "
                f"DL={phy.get('dl_brate',0)/1000:.1f}kbps N3({phy.get('n3_iface','')})={phy.get('n3_in',0):.0f}/{phy.get('n3_out',0):.0f} | "
                f"Ping={phy.get('ping_rtt',0):.0f}ms App={phy.get('app_rtt_ms',999):.0f}ms({ue_to_app_ok}) E2E={e2e_ok} | "
                f"Key={pqc_key_id}({pqc_aead_ok}) | {status_out}"
            )
            time.sleep(1.0)
    finally:
        backend.stop()
        if cleanup is not None:
            cleanup()

    out_csv = RESULTS_DIR / "ocudu_srsran_live_experiment.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)
    print(f"\n[LIVE 5G-SA EXPERIMENT COMPLETE] Saved -> {out_csv}")
    return out_csv


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=22)
    ap.add_argument("--launch", action="store_true", help="Launch Open5GS, OCUDU gNB, GNU Radio bridge, and srsUE")
    args = ap.parse_args()
    run_live_experiment(cycles=args.cycles, launch=args.launch)
