# RAKSHA-NET: Autonomous Cross-Layer Resilience & Post-Quantum Cryptography for 5G/NTN

**PDPM Indian Institute of Information Technology, Design & Manufacturing (IIITDM), Jabalpur**  
*Department of Electronics & Communication Engineering*  
*Author:* G. Rahul Reddy

[![CI Test Suite](https://github.com/Rahul109871234/raksha-net/actions/workflows/ci.yml/badge.svg)](https://github.com/Rahul109871234/raksha-net/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Threat Model](https://img.shields.io/badge/Security-Threat%20Model-red.svg)](docs/THREAT_MODEL.md)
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

> **Audit notice (13 Dec 2026).** An independent reproduction of the AICOP results is in
> [`docs/AICOP_AUDIT.md`](docs/AICOP_AUDIT.md). All numbers reproduce from the code, but several are artefacts of how
> the experiments are built:
> - the "+67 pp PDR" is the difference of two drawn loss parameters, not a controller outcome;
> - failover timing and PDR are identical with a detector that always outputs zero;
> - the energy-saving and PACIFISTA claims have no implementation behind them (sleep is always vetoed);
> - the BFD baseline is a 1.5 s loss-hold rule, not RFC 5880 BFD;
> - "8.4 ms deadline" has no source (the O-RAN near-RT loop is 10 ms–1 s);
> - removing GraphSAGE does not lower F1.
>
> Treat Sections 2 and 4 as **emulation results under revision**. The re-evaluation plan (real E2SM-KPM telemetry, a
> fair BFD baseline, ramped and colluding attacks) is in the audit and in `docs/ARCHITECTURE_RAKSHA_5GSA_IIITDM.docx`.
> The post-quantum core work in Section 8 is unaffected.

## 2. Core Architecture: The Multi-Baseline Comparison

Traditional networks either lack automated failover (naive static) or rely on reactive **Bidirectional Forwarding Detection (BFD) / Hold-Timer Timeouts** (RFC 5880 / 3GPP TS 38.300), which suffer severe transient packet loss while waiting for loss counters to expire.

RAKSHA-NET combines O-RAN Near-RT RIC edge intelligence (AICOP inductive GraphSAGE) with proactive change-point detection (Page's CUSUM), achieving sub-second path healing and zero route flapping:

```
Normal Link → Jamming Injected (70% Loss) → Cross-Layer Telemetry Drift
  ├─ Naive Static:       Never reroutes → Collapses to 0.325 PDR (67.5% packet loss)
  ├─ Reactive BFD:       Wait-to-expire timeout (1.5s–2.8s) → Recovers late (0.762 PDR)
  └─ Proactive AICOP:    Joint Anomaly Score >= 0.60 → Reroutes in 100–200ms → Restores to 0.970 PDR
```

### Empirical Baseline Comparison (n=20 Paired Trials)

| Routing Approach | Detection Mechanism | Outage Window Before Failover | Sustained Attack Window PDR | Net Availability Gain vs Static |
| :--- | :--- | :---: | :---: | :---: |
| **Static Routing** | None (Manual Intervention) | $\infty$ (No failover) | **0.325** ($67.5\%$ loss) | Baseline ($0.0\text{ pp}$) |
| **Reactive BFD (3GPP standard)** | Loss hold-timer timeout ($15\text{ ticks}$) | $1,500\text{--}2,800\text{ ms}$ | **0.762** ($23.8\%$ loss) | **$+43.7\text{ pp}$** |
| **RAKSHA-NET (AICOP Proactive)** | Multi-parameter drift + CUSUM | **$100\text{--}200\text{ ms}$** (mean $185\text{ ms}$) | **0.970** ($3.0\%$ loss) | **$+64.4\text{ pp}$** ($+20.7\text{ pp}$ over BFD) |

*Large-Scale 100-Seed Batch (`results/batch_100_seeds_experiment.csv`):* PDR restored from $29.6 \pm 4.8\%$ to $96.8 \pm 0.4\%$ ($+67.16\text{ pp}$ net gain; $95\%\text{ CI: } [+66.19, +68.14]\text{ pp}$).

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

Unlike implementations requiring external proprietary checkpoints, RAKSHA-NET includes the complete, self-contained **2-Layer Inductive GraphSAGE Trust Engine and Pareto Arbitrator**:
- **Code:** [`controller/aicop_bridge.py`](controller/aicop_bridge.py) (8D GraphSAGE + Causal Bayesian Trust Network + Pareto arbitration)
- **Pre-trained Weights:** [`models/aicop_trust_engine.npz`](models/aicop_trust_engine.npz) and [`models/graphsage_fallback.npz`](models/graphsage_fallback.npz)
- **Training Harness:** [`scripts/train_detector.py`](scripts/train_detector.py) and [`scripts/run_detection_ablation.py`](scripts/run_detection_ablation.py)

Non-oracle 10-seed ablation achieves **84.2 ± 2.7% F1** (**96.3% Precision**, **74.9% Recall**, **0.1% FAR**, **0.979 AUC**, and **96.1% Adjacent Collusion F1**) with **0.128 ms** GNN / **0.207 ms** Near-RT RIC loop latency (`40×` headroom under the `8.4 ms` O-RAN deadline). Running `--detector aicop` or `--detector graphsage` operates 100% out-of-the-box using the verified NumPy model.

---

## 5. Quickstart & Step-by-Step Reproduction

### 5.1 Local Simulation Mode (Zero External Dependencies)

```bash
# 1. Clone repository
git clone https://github.com/Rahul109871234/raksha-net.git
cd raksha-net

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run full automated test suite (59 parameterized tests across 5 suites)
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
│   ├── THREAT_MODEL.md                      # STRIDE security & cryptography review
│   ├── WHITEPAPER_AICOP_RAKSHA.md           # 3GPP/O-RAN reference technical whitepaper
│   ├── ARCHITECTURE.md                      # Detailed 3-tier SAGIN architecture specification
│   ├── MATHEMATICAL_FORMULATION.md          # Complete equations & stopping-time bounds
│   └── PHYSICAL_HARDWARE_DEPLOYMENT_GUIDE.md # Open5GS & Linux tc netem deployment guide
├── results/                       # Master CSV datasets, benchmark charts, and whitepaper PDF
├── run_all_tests.py               # Self-contained 59-test runner (incl. ZMQ GNU Radio suite)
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
| Full 5G SA call flow | Open5GS 2.8.0 (10 NFs; packaged, or built with `open5gs/patches`), UERANSIM, strongSwan 6.2 (`lab/`) | UE registration, PDU session and ping pass in every profile; 12/12 final runs | `results/e2e/` |
| SBI | TLS 1.3 X25519MLKEM768 + ML-DSA-65 mTLS on all NF pairs | All TLS flows hybrid (33 in the last pq-suci run), 0 cleartext HTTP/2 | `results/e2e/pq-suci/pcap/sbi.pcap` |
| N2 / N3 / N4 | IKEv2 x25519 + ML-KEM-768, ESP AES-256-GCM, fail-closed block policies | Strict ESP-only on all three links; SA loss: 10/10 probes refused, 0 cleartext, positive control recovers | `results/e2e/pq-suci/summary.json` |
| SUCI | RAKSHA-H1 hybrid X25519 + ML-KEM-768 (HPLMN scheme 0xC) in UERANSIM and the Open5GS UDM | UE↔UDM registration; C↔Python interop both ways; 1133 B scheme output | `docs/PQ_SUCI_RAKSHA_H1.md` |
| SBI tokens | Nnrf_AccessToken JWS ML-DSA-65, cert-bound (RFC 8705), gate in front of the UDM | 14/14 cases; 4.8 KB vs 0.4 KB (ES256) | `migration/sbi_token_gate.py` |
| Native NF (CAF) | RAKSHA Crypto-Assurance Function registers with the NRF (NWDAF role; patch 0003 allowedNfTypes), is notified of every NF, probes it (`raksha_nf/`) | 8/8 NFs assessed compliant; negative control flags exactly the misconfigured BSF | `results/RESULTS.md` |
| RAN robustness | UERANSIM gNB patch: kernel-refused UDP sends are drops, not crashes (`open5gs/patches/ueransim/0002`) | SA lost: 0 delivered, gNB alive; SA restored: UE 5/5 pings | `results/e2e/pq-suci/summary.json` |
| Discover | Live inventory → signed CycloneDX 1.6 CBOM (CERT-In §8.3 elements) + quantum-risk report | plain 0% PQ coverage → pq-suci 100%; only remaining item is legacy SUCI keys | `results/e2e/*/discover/` |
| Distributed core | Edge (AMF, SMF) ↔ central site over WAN netem | PQ cost is dominated by ML-DSA certificate size, not ML-KEM | `docs/DISTRIBUTED_AND_REAL_RAN.md` |
| N3 under NTN delay | strongSwan + netem (`scripts/n3_pq_ipsec.py`) | Hybrid IKE adds one RTT (GEO 1,151 → 1,714 ms) | `results/n3_ipsec/` |
| Controller | Migrate / verify / downgrade-reject / signed rollback on real TLS (`migration/`) | 20/20 runs | `results/migration_batch_tls.csv` |
| Policy | DST roadmap and TEC 910028 read from the primary PDFs | Clause mapping with page numbers | `docs/POLICY_SOURCES_AND_TEC_MAPPING.md` |
| Validation | Clean-room build plus an independent review | pq-suci 19/19 checks on clean-room binaries; review findings fixed | `docs/VALIDATION_PACKAGE.md` |

Not protected or not tested:
- the Uu radio interface (simulated RAN);
- N32 / SEPP;
- HSM/KMS custody of private keys;
- NF-side token enforcement (Open5GS has no OAuth2 support);
- multi-host and real-radio deployments.

Lab-only: the `LD_PRELOAD` shim and the libcurl swap, used in the packaged-binary profiles.

Upstream: `open5gs/patches/UPSTREAM_SUBMISSION.md` has the issue and PR text, ready to send (not yet submitted).

## 9. Repository Structure

```
raksha-net/
├── lab/          5G SA lab manager: topology(.yaml|_distributed.yaml) -> configs -> namespaces, NFs, RAN, IPsec, evidence
├── migration/    Crypto-agility controller, TLS transport, policy/rollback, verifier, audit chain, SBI sidecar,
│                 crypto-state trust/routing, PQ SUCI reference (pq_suci.py), PQ tokens (pq_oauth.py, sbi_token_gate.py)
├── raksha_nf/    Native 5GC NF: RAKSHA Crypto-Assurance Function (NRF-registered, NF-status-notified verifier)
├── discover/     Live crypto inventory -> signed CycloneDX CBOM + quantum-risk scoring (scan.py, cbom.py, risk.py)
├── open5gs/      patches/ (0001 TLS groups, 0002 PQ SUCI, ueransim/0001), agility shim, UPSTREAM_SUBMISSION.md
├── pki/          ML-DSA (default) or ECDSA (--sig ecdsa) PKI generator; pki/out*/ generated, not committed
├── controller/ emulator/ common/ models/ dashboard/   AICOP resilience engine and emulators
├── scripts/      setup_lab_env.sh, build_open5gs_patched.sh, build_ueransim_pq.sh, run_all_evidence.sh,
│                 summarize_results.py, focused experiments
├── tests/        51 RAKSHA tests (migration, TLS, lab configs, PQ SUCI, PQ tokens, Discover) + legacy suites
├── results/      RESULTS.md (generated), e2e/, distributed/, validation/, n3_ipsec/, open5gs_sbi/, migration_*
└── docs/         ARCHITECTURE_RAKSHA_5GSA_IIITDM.docx (testbed architecture), AICOP_AUDIT, PQ_SUCI_RAKSHA_H1, DISTRIBUTED_AND_REAL_RAN, VALIDATION_PACKAGE, POLICY_SOURCES_AND_TEC_MAPPING,
                  architecture, threat model, sources/ (DST and TEC PDFs)
```
