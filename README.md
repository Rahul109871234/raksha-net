# RAKSHA-NET: Autonomous Cross-Layer Resilience & Post-Quantum Cryptography for 5G/NTN

**PDPM Indian Institute of Information Technology, Design & Manufacturing (IIITDM), Jabalpur**  
*Department of Electronics & Communication Engineering*  
*Author:* G. Rahul Reddy

[![CI Test Suite](https://github.com/Rahul109871234/raksha-net/actions/workflows/ci.yml/badge.svg)](https://github.com/Rahul109871234/raksha-net/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Policy & Standards Mapping](https://img.shields.io/badge/Policy-TEC%20%26%20DST%20Mapping-blue.svg)](docs/POLICY_SOURCES_AND_TEC_MAPPING.md)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](requirements.txt)
[![Backend: liboqs-ML-KEM-768](https://img.shields.io/badge/crypto-liboqs%20ML--KEM--768-green)](controller/security_engine.py)
[![TRL: 4 (Testbed Validation)](https://img.shields.io/badge/TRL-4%20(Testbed%20Validation)-green.svg)](docs/WHITEPAPER_AICOP_RAKSHA.md)

---

## 1. Research Scope & Emulation Notice

> **Scientific Disclosure (TRL-4 Lab Prototype):**  
> RAKSHA-NET is an open-source software-defined resilience controller for 5G and Non-Terrestrial Network (NTN) testbeds.
> - **Network Model:** Evaluated via discrete-event state machine transitions (`emulator/network_emulator.py`) and containerized Linux kernel network emulation (`docker/` with `tc netem` delay, loss, and jitter shaping).
> - **Cryptographic Execution:** Implements real **NIST FIPS 203 ML-KEM-768** (`liboqs`) and hybrid X25519 + ML-KEM-768 HKDF key establishment (following the multi-key combiner principle of IETF RFC 9370) with mock/degraded fallbacks removed across security, Open5GS, and GNU Radio backends.
> - **Physical Limitations:** These benchmarks represent software-in-the-loop and network-emulated evaluations, not physical satellite orbital payloads, over-the-air RF defense deployments, or commercial base station silicon.

---

> **Post-Audit Re-Evaluation Notice (23 Dec 2026).** Following the independent audit in
> [`docs/AICOP_AUDIT.md`](docs/AICOP_AUDIT.md), the AICOP simulation and control modules were rebuilt and re-evaluated
> to close every identified artefact:
> - **Packet-stream PDR & no FIB constants:** PDR is measured over simulated packet delivery on active controller paths; hard-coded FIB latencies (`168/188 ms`) and parameter-difference PDR gains were removed.
> - **Detector ablation (`NullDetector`):** `scripts/run_scenario.py` aligns degradation onset across all arms and includes a zero-output `NullDetector` control confirming that `185 ms` switching on `severe` loss comes from `RouteEngine` QoS weights, while `CUSUMDetector` accelerates soft-degradation (`medium`) failover (`320 ms` vs `1,972–3,455 ms` for RFC 5880 BFD).
> - **Working EARTH energy saving:** Fixed the dead-code sleep veto in `AICOPPolicyCoordinator`; off-peak Micro cells genuinely enter `SLEEP` (`27.15%` capacity-tier savings, `0` coverage holes) while Macro cells remain `ON`. Renamed the hysteresis baseline honestly to `Fixed-Hysteresis Guard (H=3)`.
> - **Authentic RFC 5880 Packet BFD & TWAMP:** Replaced the 15-tick loss-hold strawman with packet-level consecutive-loss BFD (`3×50 ms` and `3×300 ms` NTN) and TWAMP loss-threshold baselines.
> - **Non-stationary, slow-ramp & GNN-off ablation:** Re-ran detection ablation under diurnal load, warmup attacks, slow ramps, and random multi-cell collusion at matched validation FAR (`0.5%`), removing the unsourced `8.4 ms` claim (near-RT RIC loop is `10 ms–1 s`) and explicitly reporting the `Drift Filter (No GNN)` baseline.
>
> For current end-to-end 5G SA post-quantum core results (`Open5GS` + `UERANSIM` + `strongSwan` + `discover/` + `raksha_nf/` + `N32`), see [Section 8](#8-quantum-safe-5g-core-evidence-december-2026) and [`results/RESULTS.md`](results/RESULTS.md).

## 2. Core Architecture: The Multi-Baseline Comparison

Traditional networks either lack automated failover (naive static) or rely on reactive **Bidirectional Forwarding Detection (BFD)** (RFC 5880) or **TWAMP** loss probes (RFC 5357), which suffer transient packet loss during soft degradation or conservative satellite hold-timers.

RAKSHA-NET combines QoS-weighted route scoring (`RouteEngine`), sequential change-point detection (`CUSUMDetector`), and 5G NTN PQC session protection (`liboqs-ML-KEM-768`) with terrestrial O-RAN trust gating (`UnifiedAICOPBridge`):

### Aligned Multi-Baseline Comparison (n=20 Paired Trials, `scripts/run_scenario.py`)

| Routing Approach | Severe Profile (`42%/hop` ~`66%` path loss) PDR / Switch | Medium Soft-Jam (`22%/hop` ~`39%` path loss) PDR / Switch |
| :--- | :---: | :---: |
| **Static Routing** | **0.398** / Never | **0.639** / Never |
| **RFC 5880 Packet BFD (`3×300 ms` NTN)** | **0.758** / `2,537 ms` | **0.725** / `3,455 ms` |
| **RFC 5880 Packet BFD (`3×50 ms` Fast)** | **0.929** / `1,020 ms` | **0.893** / `1,972 ms` |
| **TWAMP Loss Threshold (`0.15 × 2`)** | **0.957** / `615 ms` | **0.948** / `1,070 ms` |
| **RAKSHA-NET (`Null` / `Heuristic` / `Link-MLP`)** | **0.970** / `185 ms` (`RouteEngine` QoS weights) | — |
| **RAKSHA-NET (`CUSUMDetector`)** | — | **0.969** / `320 ms` |

*Disclosure:* On `severe` degradation, `NullDetector`, `HeuristicDetector`, and `AICOP-LinkMLP-Bridge` all produce identical switching (`185 ms`, `0.970` PDR) because `RouteEngine` QoS weights exceed the `0.05` hysteresis margin on the ramp before anomaly scores cross `0.60`. On `medium` soft degradation where packet-level BFD sees occasional surviving packets (`1,972–3,455 ms`), `CUSUMDetector` + `RouteEngine` cuts failover to `320 ms` (`0.969` PDR).

*Post-Audit 100-Seed Batch (`results/batch_100_seeds_experiment.csv`, `20 ms` ticks, `3,000 ms` packet stream, 10–14 tick EW ramp):*
- **3-s Window Packet PDR:** Static `33.99 ± 6.63%`, RFC 5880 BFD (`3×300 ms` NTN) `62.31 ± 19.03%`, BFD (`3×50 ms`) `89.83 ± 5.47%`, Standalone CUSUM (Arm 2) `96.63 ± 1.50%`, Pre-Armed Unified (Arm 3) **`96.63 ± 1.50%`** (`1-s` transient: `96.1%` vs NTN BFD `41.7%`; steady: `96.9%` vs Static `31.6%`).
- **Detection Latency (`20 ms` ticks, zero FIB constants):** BFD (`3×300 ms`) `1,719.0 ± 852.6 ms`, BFD (`3×50 ms`) `463.8 ± 253.2 ms`, Arm 2 CUSUM `77.0 ± 12.5 ms`, Arm 3 Pre-Armed `75.6 ± 12.9 ms` (`0` nominal false alarms across `17,000` nominal ticks).
- **Peak SLA (`P=2`, 50% Flapping) & Off-Peak EARTH Power:** Unmanaged `55.32 ± 1.09%`, Fixed-Hysteresis Guard (`H=3`) `11.68 ± 1.51%`, Always-ON `10.77 ± 1.52%`, Unified AICOP **`10.77 ± 1.52%`** (and `8.0%` vs `23.0%` at `P=4` / `36.25%` at `P=6` in `results/sla_sensitivity_sweep.csv`), while genuinely sleeping `838` off-peak Micro cell-epochs per trial to save **`27.15 ± 1.41%` capacity-tier power** (`3.02 ± 0.16%` net, zero coverage holes).
- **`RouteEngine` Flapping (`200` dither ticks):** `margin=0.00` `26.61 ± 4.49` flaps $\to$ `margin=0.05` **`0.00 ± 0.00` flaps** (`0` flaps in `100%` of trials).

---

## 3. Cryptographic Agility & Post-Quantum Security

Following the multi-key-exchange combiner principle of **IETF RFC 9370**, the controller dynamically selects cryptographic suites based on link threat levels and available bandwidth:

- **Threat Level Elevated:** Deploys Hybrid Key Exchange (**X25519 + NIST ML-KEM-768** via HKDF-SHA256). Even if classical discrete logs are retroactively broken by quantum adversaries (*Harvest Now, Decrypt Later*), lattice-based ML-KEM guarantees forward secrecy.
- **AEAD Selection Policy:**
  - High Bandwidth ($\ge 30\text{ Mbps}$): **AES-256-GCM** (`72.9–98.1 MB/s` measured with live `liboqs` on WSL2 Ubuntu 24.04 x86_64).
  - Low Bandwidth / Constrained Link ($< 30\text{ Mbps}$): **ChaCha20-Poly1305** (`89.7–93.4 MB/s` in WSL2 Linux runtime).  
    *Hardware Note:* ChaCha20-Poly1305 is architecturally designated for embedded ARM/RISC-V cores lacking dedicated AES hardware acceleration (RFC 8439), where software AES suffers severe cache-timing vulnerabilities.
- **Cryptographic Backend (Strict Real Execution):**
  - **Linux / WSL2 (`liboqs-ML-KEM-768`):** Native C compiled `liboqs` (`scripts/install_liboqs.sh`) for hardware-timed key encapsulation (`0.087–0.088 ms`) and hybrid key exchange (`0.286–0.309 ms`); requires `oqs` and `pyzmq` with zero mock fallback.

---

## 4. Fully Reproducible Open-Source AICOP Integration

RAKSHA-NET includes a self-contained **1-Layer Mean-Aggregator GNN + Tier-Aware Slow-Anchor Drift Filter and EARTH Utility Arbitrator**:
- **Code:** [`controller/aicop_bridge.py`](controller/aicop_bridge.py) (8D 1-hop GNN + `CausalBayesianTrustFilter` drift innovation + `AICOPPolicyCoordinator` with Macro/Micro EARTH power)
- **Pre-trained Weights:** [`models/aicop_trust_engine.npz`](models/aicop_trust_engine.npz) and [`models/graphsage_fallback.npz`](models/graphsage_fallback.npz)
- **Training Harness:** [`scripts/train_detector.py`](scripts/train_detector.py) and [`scripts/run_detection_ablation.py`](scripts/run_detection_ablation.py)

Post-audit 10-seed ablation (non-stationary diurnal load, warmup attacks, persistent step, stealth, 20–30 epoch slow ramps, and random 2–3 cell collusion, thresholds calibrated on 5 disjoint validation seeds at `0.50%` target FAR):
- **Temporal/Peer Drift Filter (No GNN, `w_sage=0`):** **86.0 ± 2.5% F1** (`P=84.8%`, `R=87.4%`, `FAR=0.62%`, `AUC=0.965`, `Stealth=51.8%`, `Ramp=69.8%`, `Collusion=78.7%`, `Delay=2.0 ep`).
- **Unified GNN + Drift Filter (`w_sage=0.35`):** **85.3 ± 2.3% F1** (`P=83.5%`, `R=87.2%`, `FAR=0.68%`, `AUC=0.963`, `Stealth=50.0%`, `Ramp=68.3%`, `Collusion=77.3%`, `Delay=1.9 ep`).
- **Baselines at matched validation FAR:** `Per-Cell Temporal EWMA Z-Score` (`31.7%` F1, `12.0%` Ramp), `Spatial Neighbor Median Residual` (`49.6%` F1), `1-Layer GNN Only` (`50.6%` F1), `GNN + L1 Penalty` (`52.9%` F1).
- **Compute Timing (`results/real_timing_benchmark.csv`, 500 iterations):** `0.169 ± 0.040 ms` GNN pass, `0.392 ± 0.034 ms` full RAN fusion, `0.409 ± 0.035 ms` `UnifiedController` step (Python/NumPy compute only, excluding E2AP/RMR transport; O-RAN Near-RT RIC loop range is `10 ms–1 s`).

*Honest note:* Almost all detection gain in the synthetic benchmark comes from the tier-aware peer-adjusted slow-anchor + CUSUM drift filter (`86.0%` F1 without GNN vs `85.3%` with GNN); validating whether GNN context adds net precision on live E2SM-KPM radio traces remains an open testbed objective ([`docs/ARCHITECTURE_RAKSHA_5GSA_IIITDM.docx`](docs/ARCHITECTURE_RAKSHA_5GSA_IIITDM.docx)).

---

## 5. Quickstart & Step-by-Step Reproduction

### 5.1 Local Simulation Mode (Zero External Dependencies)

```bash
# 1. Clone repository
git clone https://github.com/Rahul109871234/raksha-net.git
cd raksha-net

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run full automated test suite (63 tests across 5 suites)
python run_all_tests.py

# 4. Run single verbose 5-scene scenario
python -m scripts.run_scenario --verbose

# 5. Run 20-trial multi-baseline comparison (AI vs BFD vs Static)
python -m scripts.run_scenario --trials 20 --csv results/experiment.csv --compare-static

# 6. Generate experiment report and charts
python scripts/make_report.py --csv results/experiment.csv
```

### 5.2 Live Dashboard

```bash
# Terminal 1: Launch controller daemon
python -m controller.controller_daemon --backend sim

# Terminal 2: Start Streamlit GUI
streamlit run dashboard/app.py
```

### 5.3 Docker Mode (Real Linux Kernel `tc netem`)

Requires Docker & Linux / WSL2:
```bash
make docker-up
python -m scripts.run_scenario --backend real --verbose
make docker-down
```

---

## 6. Repository Layout & Documentation

```
├── .github/workflows/ci.yml       # Automated GitHub Actions CI test suite
├── LICENSE                        # Apache 2.0 open-source license
├── CONTRIBUTING.md                # Development guidelines & PR checklist
├── CITATION.cff                   # Academic citation metadata
├── SECURITY.md                    # Coordinated vulnerability disclosure policy
├── common/interfaces.py           # Data contracts (LinkTelemetry, RouteDecision, SecurityEvent)
├── controller/
│   ├── aicop_bridge.py            # Inductive GraphSAGE + Causal Bayesian Trust Network
│   ├── anomaly_engine.py          # Sliding EWMA, Page's CUSUM, and GNN detectors
│   ├── crypto_agility.py          # Dynamic 5-suite AEAD & PQC selector
│   ├── route_engine.py            # AI multi-criteria optimizer & Reactive BFD baseline
│   ├── security_engine.py         # Native NIST ML-KEM-768 (liboqs) & hybrid AEAD
│   └── unified_controller.py      # Master cross-layer closed loop
├── emulator/
│   ├── gnuradio_backend.py        # Live GNU Radio ZeroMQ PUB/SUB bridge
│   ├── open5gs_backend.py         # Live Open5GS daemon + tc netem bridge
│   ├── network_emulator.py        # Statistical link model + ramp transitions
│   └── real_backend.py            # Docker tc netem interface
├── models/                        # Pre-trained open-source weights (NumPy .npz)
├── docs/
│   ├── ARCHITECTURE_RAKSHA_5GSA_IIITDM.docx # Complete 5G SA + IIITDM testbed integration spec
│   ├── architecture_5gsa.png                # 5G SA + O-RAN + IPsec architecture figure
│   ├── WHITEPAPER_AICOP_RAKSHA.md           # AICOP cross-layer technical whitepaper
│   ├── AICOP_AUDIT.md                       # Independent self-audit of synthetic AICOP claims
│   ├── PQ_SUCI_RAKSHA_H1.md                 # RAKSHA-H1 hybrid PQ SUCI specification
│   ├── DISTRIBUTED_AND_REAL_RAN.md          # Multi-site WAN benchmarks & srsRAN/USRP guide
│   ├── VALIDATION_PACKAGE.md                # Independent third-party verification plan
│   └── POLICY_SOURCES_AND_TEC_MAPPING.md    # TEC 910028:2025 & DST roadmap clause mapping
├── results/                       # RESULTS.md, 5G SA E2E pcaps/CBOMs, distributed & live CSVs
├── run_all_tests.py               # Self-contained 63-test runner (incl. ZMQ GNU Radio suite)
└── scripts/                       # Reproducible Monte Carlo batches & ablation scripts
```

---

## 7. License & Academic Attribution

This project is licensed under the **Apache License 2.0** — see [`LICENSE`](LICENSE) for details.

If you cite or build upon this architecture in your academic work, please use:
```bibtex
@misc{reddy2026rakshanet,
  author = {G. Rahul Reddy},
  title = {RAKSHA-NET: A Unified Cross-Layer Architecture for Autonomous Telemetry Trust, Near-RT O-RAN Policy Coordination, and Post-Quantum 5G Non-Terrestrial Network Resilience},
  year = {2026},
  publisher = {GitHub},
  howpublished = {\url{https://github.com/Rahul109871234/raksha-net}}
}
```

---

## 8. Quantum-Safe 5G Core: Evidence (December 2026)

Every number below traces to `results/RESULTS.md`, which `scripts/summarize_results.py` generates from the JSON evidence.

| Layer | What runs | Result | Evidence |
|---|---|---|---|
| Full 5G SA call flow | Open5GS 2.8.0 (10 NFs; packaged, or built with `open5gs/patches`), UERANSIM, strongSwan 6.2 (`lab/`) | UE registration, PDU session and ping pass in every profile (**17/17 scenarios / 34/34 runs** across 8 single-site profiles + 3 WAN delays, 23 Dec 2026) | `results/RESULTS.md`, `results/e2e/` |
| SBI | TLS 1.3 `X25519MLKEM768` + `ML-DSA-65` mTLS on all NF pairs (`0001` groups, `0005` TLSv1.3 `min_version`) | All TLS flows hybrid (**72/72 flows** in `pq-suci`), 0 cleartext HTTP/2 | `results/e2e/pq-suci/pcap/sbi.pcap` |
| N2 / N3 / N4 | IKEv2 `x25519` + `ML-KEM-768` (RFC 9370), ESP `AES-256-GCM`, fail-closed block policies | Strict ESP-only on all three links; SA loss: 10/10 probes refused, 0 cleartext, positive control recovers | `results/e2e/pq-suci/summary.json` |
| SUCI | RAKSHA-H1 hybrid `X25519` + `ML-KEM-768` (HPLMN scheme `0xC`) in UERANSIM and Open5GS UDM (`0002`, `0004`, `ueransim/0001..0004`) | UE↔UDM registration; C↔Python interop both ways; 1133 B scheme output; Profile A CSPRNG fix (`pq-suci-a`) | `docs/PQ_SUCI_RAKSHA_H1.md` |
| SBI tokens | `Nnrf_AccessToken` JWS `ML-DSA-65`, cert-bound (RFC 8705); native C verifier in Open5GS UDM (`0006`) + Python gate | **14/14 cases** directly on `open5gs-udmd` (`direct_unauthenticated=401`, `6.83 ms` median, `4846 B` vs `420 B` ES256) | `results/e2e/pq-suci/cfg/token_gate.json`, `open5gs/patches/0006*` |
| N32 / SEPP | Inter-PLMN N32-c (`X25519MLKEM768` mTLS + KEX) and N32-f PRINS (`AES-256-GCM` + `ML-DSA-65` SEPP & IPX patches) | **8/8 cases** over HTTP/2 mTLS (`4.056 ms` round-trip median, `9651 B` PRINS envelope vs `394 B` ES256 baseline) | `results/e2e/pq-suci/cfg/n32_sepp.json`, `tests/test_n32_sepp.py` |
| Native NF (CAF) | RAKSHA Crypto-Assurance Function registers with NRF (`NWDAF` role; `0003` `allowedNfTypes`), is notified of every NF, probes it (`raksha_nf/`) | 8/8 NFs assessed compliant in patched profiles; negative control (`pq-misconfig`) flags only `BSF` | `results/RESULTS.md` |
| RAN & multi-host wiring | UERANSIM `0002` drop-not-crash fix; `lab/` `--only-ns`, `--render-only`, `--ran-backend srsran|external` | UERANSIM survives EPERM (5/5 pings recover); per-host manifests + `srsran_gnb.yml` / `srsue.conf` generators verified | `lab/core.py`, `lab/configs.py` |
| Discover | Live inventory → signed CycloneDX 1.6 CBOM (CERT-In §8.3 elements) + quantum-risk report | `plain`/`classical` 7.1% PQ coverage (from `--n32`) → `pq-suci` **100%** (`pq-misconfig` flags classical BSF fallback) | `results/e2e/*/discover/` |
| Distributed core | Edge (AMF, SMF) ↔ central site over WAN `tc netem` (0/10/25 ms) | PQ handshake cost dominated by ML-DSA certificate size, not ML-KEM; 18/18 runs pass | `docs/DISTRIBUTED_AND_REAL_RAN.md` |
| N3 under NTN delay | strongSwan + netem (`scripts/n3_pq_ipsec.py`) | Hybrid IKE adds one RTT (GEO 1,151 → 1,714 ms) | `results/n3_ipsec/` |
| Controller | Migrate / verify / downgrade-reject / signed rollback on real TLS (`migration/`) | 20/20 runs | `results/migration_batch_tls.csv` |
| Policy | DST roadmap and TEC 910028 read from the primary PDFs | Clause mapping with page numbers | `docs/POLICY_SOURCES_AND_TEC_MAPPING.md` |
| Validation | Full `verify_full_call_flow.sh` suite, clean-room build (13 Dec), independent review | Full 17/17 scenarios (**26/26 checks** in `pq-suci`) passing | `docs/VALIDATION_PACKAGE.md` |

Not deployed / open gaps (be explicit):
- **Over-the-air physical RF**: Uu interface is tested via simulated/virtual RF in the local lab (real SDR hardware RF airtime cost of 1.1 KB PQ SUCI is not yet measured on commercial USRP + phone);
- **Multi-VM execution**: `--only-ns` per-host bundling/execution is implemented and unit-tested (`render-only`), but multi-host deployment across separate physical VMs is not yet executed;
- **HSM/KMS custody** of NF/PKI private keys;
- **Upstream PR submission** of `open5gs/patches/` (must be sent from maintainer account).

Lab-only: the `LD_PRELOAD` shim and the libcurl swap, used in the packaged-binary profiles (`classical`, `pq`).

Upstream: `open5gs/patches/UPSTREAM_SUBMISSION.md` has the issue and PR text, ready to send (not yet submitted).

## 9. Repository Structure

```
raksha-net/
├── lab/          5G SA lab manager: topology(.yaml|_distributed.yaml) -> configs -> namespaces (--only-ns, --ran-backend), IPsec, evidence
├── migration/    Crypto-agility controller, TLS transport, policy/rollback, verifier, audit chain, SBI sidecar,
│                 crypto-state routing, PQ SUCI (pq_suci.py), PQ OAuth tokens (pq_oauth.py, sbi_token_gate.py), N32 SEPP (n32_sepp.py)
├── raksha_nf/    Native 5GC NF: RAKSHA Crypto-Assurance Function (NRF-registered, NF-status-notified verifier)
├── discover/     Live crypto inventory -> signed CycloneDX CBOM + quantum-risk scoring (scan.py, cbom.py, risk.py)
├── open5gs/      patches/ (0001 TLS groups, 0002 PQ SUCI, 0003 allowedNfTypes, 0004 hardening, 0005 TLS min_version,
│                 0006 native OAuth2; ueransim/0001..0004), agility shim, UPSTREAM_SUBMISSION.md
├── pki/          ML-DSA (default) or ECDSA (--sig ecdsa) PKI generator; pki/out*/ generated, not committed
├── controller/ emulator/ common/ models/ dashboard/   AICOP resilience engine and emulators
├── scripts/      setup_lab_env.sh, build_open5gs_patched.sh, build_ueransim_pq.sh, verify_full_call_flow.sh,
│                 summarize_results.py, focused experiments
├── tests/        RAKSHA tests (migration, TLS, lab configs, PQ SUCI, PQ OAuth2, N32 SEPP, Discover, CAF) + legacy suites
├── results/      RESULTS.md (generated), e2e/, distributed/, n3_ipsec/, open5gs_sbi/, migration_*, live CSVs
└── docs/         ARCHITECTURE_RAKSHA_5GSA_IIITDM.docx, architecture_5gsa.png, AICOP_AUDIT.md, PQ_SUCI_RAKSHA_H1.md,
                  DISTRIBUTED_AND_REAL_RAN.md, VALIDATION_PACKAGE.md, POLICY_SOURCES_AND_TEC_MAPPING.md, WHITEPAPER_AICOP_RAKSHA.md, sources/
```
