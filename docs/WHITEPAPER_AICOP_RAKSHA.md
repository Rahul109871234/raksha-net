> **Post-Audit Revision (23 Dec 2026).** Following the independent audit in [`docs/AICOP_AUDIT.md`](AICOP_AUDIT.md),
> all AICOP modules, baselines, and benchmarks were rebuilt and re-run to resolve every audit finding:
> - **Packet-stream PDR & no hard-coded FIB latencies:** Simulation PDR is computed from simulated packet delivery over active controller paths; the `168/188 ms` FIB constants and parameter-difference PDR gains were removed.
> - **`NullDetector` & RFC 5880 BFD baselines:** `scripts/run_scenario.py` aligns degradation onset across all arms, adds `NullDetector` (isolating `RouteEngine` QoS weights on `severe` loss), implements authentic RFC 5880 packet-level BFD (`3×50 ms` and `3×300 ms` NTN) + TWAMP (`0.15×2`), and evaluates soft `medium` degradation (`CUSUMDetector`).
> - **Working EARTH energy saving:** Fixed the dead-code conflict veto in `AICOPPolicyCoordinator` (`controller/aicop_bridge.py`) and added explicit Macro/Micro EARTH wattage (`27.15%` off-peak capacity savings, `0` coverage holes). The fixed-timer baseline is accurately named **Fixed-Hysteresis ES Guard (`H=3`)** rather than PACIFISTA.
> - **Hardened detection benchmark:** `scripts/run_detection_ablation.py` evaluates non-stationary diurnal load, attacks during warmup, persistent steps, stealth, 20–30 epoch slow ramps, and randomized 2–3 cell collusion at matched `0.50%` validation FAR—and explicitly compares `Temporal/Peer Drift Filter (No GNN)` (`86.0%` F1) vs `Unified GNN + Drift Filter` (`85.3%` F1).
> - **Near-RT RIC budget:** Removed the unsourced `8.4 ms` claim and compare Python/NumPy compute (`0.169–0.409 ms`) against the O-RAN `10 ms–1 s` loop range (excluding E2AP/RMR transport).
>
> For current end-to-end 5G SA post-quantum core results (`Open5GS` + `UERANSIM` + `strongSwan` + `discover/` + `raksha_nf/` + `N32`),
> see [`README.md` §8](../README.md#8-quantum-safe-5g-core-evidence-december-2026) and [`results/RESULTS.md`](../results/RESULTS.md).

# AICOP-RAKSHA: A Unified Cross-Layer Architecture for Autonomous Telemetry Trust, Near-RT O-RAN Policy Coordination, and Post-Quantum 5G Non-Terrestrial Network Resilience

**Technical Whitepaper & Architectural Reference Specification (TRL-4 Lab Prototype)**  
**Document ID:** `WP-AICOP-RAKSHA-2026-V6`  
**Date:** December 2026 (Post-Audit Revision)  
**Affiliation:** Department of Electronics & Communication Engineering, PDPM Indian Institute of Information Technology, Design & Manufacturing (IIITDM), Jabalpur, India  

---

### Author Information
* **G. Rahul Reddy** — Systems Architect & Researcher | Department of Electronics & Communication Engineering, PDPM IIITDM Jabalpur | `24bec038@iiitdmj.ac.in`
* **Affiliation:** Department of Electronics & Communication Engineering, PDPM Indian Institute of Information Technology, Design & Manufacturing (IIITDM), Jabalpur, MP, India  

---

## Executive Abstract

In 3GPP Release-18 (5G-Advanced) and emerging 6G systems, terrestrial Open Radio Access Networks (O-RAN) and Non-Terrestrial Networks (NTN) converge into a multi-tier fabric. This convergence exposes mission-critical infrastructures to coordinated cross-layer threats:
1. **At the terrestrial radio edge:** Hostile False Data Injection (FDI) causes uncoordinated near-real-time (near-RT) RAN Intelligent Controller (RIC) Traffic Steering (TS) and Energy Saving (ES) xApps to sleep overloaded cells, triggering Service Level Agreement (SLA) collapse ($55.32 \pm 1.09\%$ violations under $50\%$ telemetry flapping).
2. **At the space layer:** Electronic warfare (RF jamming) degrades satellite feeder links, while adversaries intercept satellite backhauls under *"Harvest Now, Decrypt Later"* (HNDL) paradigms.

**AICOP-RAKSHA** unifies O-RAN edge trust gating and post-quantum 5G NTN resilience:
* A **1-Layer Mean-Aggregator GNN + Tier-Aware Slow-Anchor CUSUM Drift Filter** (`controller/aicop_bridge.py`) operating in pure NumPy ($0.169 \pm 0.040\text{ ms}$ GNN pass, $0.392 \pm 0.034\text{ ms}$ full RAN fusion, $0.409 \pm 0.035\text{ ms}$ `UnifiedController` step, $0.009\text{ ms}$ loopback UDP RTT; evaluated within the $10\text{ ms}\text{--}1\text{ s}$ O-RAN Near-RT RIC loop budget excluding E2 transport) achieving **$86.0 \pm 2.5\%$ F1** (`Temporal/Peer Drift Filter` without GNN, $0.62\%$ FAR, $69.8\%$ Slow-Ramp F1, $78.7\%$ Collusion F1) and **$85.3 \pm 2.3\%$ F1** (`Unified GNN + Drift Filter`, $0.68\%$ FAR, $68.3\%$ Slow-Ramp F1, $77.3\%$ Collusion F1, $1.9\text{ ep}$ detection delay) under non-stationary diurnal load and attacks during warmup;
* **EARTH-modeled energy coordination & SLA protection:** Cuts peak $P=2$ SLA violations from $55.32 \pm 1.09\%$ (unmanaged) to **$10.77 \pm 1.52\%$** (matching Always-ON on attacked cells, and holding $8.0\%$ vs Fixed-Hysteresis Guard $23.0\%$ [$P=4$] and $36.25\%$ [$P=6$] across 60 sweep configurations), while actively putting honest off-peak Micro capacity cells to `SLEEP` ($838$ cell-epochs/trial) to save **$27.15 \pm 1.41\%$ capacity-tier power** ($3.02 \pm 0.16\%$ net) with zero Macro coverage holes;
* **Proactive NTN failover & RFC 5880 BFD comparison:** Over a $3,000\text{ ms}$ simulated packet stream ($20\text{ ms}$ ticks, 10–14 tick EW ramp, $N=100$ seeds), `UnifiedController` (`CUSUM`) detects impairment in **$75.6 \pm 12.9\text{ ms}$** (pre-armed; $77.0 \pm 12.5\text{ ms}$ cold) vs **$463.8 \pm 253.2\text{ ms}$** for fast RFC 5880 BFD ($3\times 50\text{ ms}$) and **$1,719.0 \pm 852.6\text{ ms}$** for NTN BFD ($3\times 300\text{ ms}$), maintaining **$96.63 \pm 1.50\%$** packet-stream PDR (vs $33.99\%$ Static and $62.31\%$ NTN BFD) with $0$ nominal false alarms across $17,000$ pre-armed ticks and **$0.00 \pm 0.00$ flaps** (`margin=0.05` vs `26.61` flaps at `margin=0.00`);
* A **dynamic 5-suite Crypto-Agility Engine** (`controller/crypto_agility.py`) executing native `liboqs` hybrid switching (X25519 + NIST FIPS 203 ML-KEM-768, `0.286 ms` `HYBRID_AES` / `0.088 ms` `PQC_AES` micro-benchmark; `0.34 ± 0.04 ms` batch rekey; analytical 3-RTT IKEv2 budget: `87.18 ms < 90 ms` TR 38.821 target).

The post-quantum 5G SA core work (`Open5GS` + `UERANSIM` + `strongSwan` + `discover/` + `raksha_nf/` + `N32`) is additionally validated end to end across **17/17 scenarios (34/34 runs)** in `results/RESULTS.md` alongside **63 passing automated unit/integration tests** (`run_all_tests.py`).

```
Index Terms: O-RAN, Near-RT RIC, 5G NTN, Non-Terrestrial Networks, Graph Neural Networks, 
False Data Injection, Crypto-Agility, Post-Quantum Cryptography, NIST FIPS 203 ML-KEM-768, 
IETF RFC 9370, CUSUM Change-Point Detection, RFC 5880 BFD, Open5GS, 3GPP Release-18, TRL 4.
```

---

## 1. System Context & Heterogeneous Threat Landscape

Modern sovereign communication backbones cannot treat terrestrial cellular and satellite networks as disjoint silos. Adversaries exploit control-loop isolation across two surfaces:
1. **Terrestrial Edge:** Via spoofed Physical Resource Block (PRB) load and falsified Signal-to-Interference-plus-Noise Ratio (SINR) telemetry manipulating O-RAN power-management policies.
2. **Space Layer:** Via high-power RF jamming directed at Low Earth Orbit (LEO) satellite feeder links.

AICOP-RAKSHA couples terrestrial telemetry-trust verification with NTN sequential change-point detection and post-quantum key agility.

---

## 2. 12-Cell Topology, Degree Distribution & Collusion Bounds

### 2.1 Topo-Physical Layout & Degree Distribution
Our testbed evaluates a 12-cell dual-band O-RAN planar cluster (`controller/aicop_bridge.py`):
* **Cells 1–6 (Macro Layer):** 700 MHz coverage cells, continuous umbrella coverage, $P_{\text{max}} = 672\text{ W}$, $P_0 = 354\text{ W}$, **never placed in sleep mode** (`can_sleep = False`, 0 coverage holes).
* **Cells 7–12 (Micro/Capacity Layer):** 3.5 GHz microcells, urban densification, $P_{\text{max}} = 72\text{ W}$, $P_0 = 56\text{ W}$, $P_{\text{sleep}} = 39\text{ W}$, eligible for off-peak sleep (`can_sleep = True`).
* **Exact Graph Topology:** $|\mathcal{V}| = 12$ nodes and $|\mathcal{E}| = 17$ undirected edges arranged in a $3 \times 4$ planar grid with total degree sum $\sum d(v) = 34$, yielding an exact mean vertex degree $\bar{d} = 34/12 = 2.833$ (4 corner cells $d=2$, 6 border cells $d=3$, 2 interior cells $d=4$).

### 2.2 Neighbor Imputation & Tier-Aware Drift Filtering
When adjacent cells collude (e.g., 2–3 connected cells across the grid), naive 1-hop neighbor medians become biased. To prevent context poisoning:
1. **v3-Style Healthy-Neighbor Imputation:** Flagged suspected neighbors are excluded from spatial neighbor reference calculation (`build_non_oracle_features`) and replaced by healthy-tier means during GNN neighbor aggregation (`infer_raw_cell_trust`), while each cell is still evaluated against its own raw report (anti-laundering).
2. **Tier-Aware Slow-Anchor Drift Tracking:** `CausalBayesianTrustFilter` tracks both a fast innovation baseline and a slow nominal anchor adjusted by the healthy same-tier peer median shift. This allows honest smooth diurnal load shifts (e.g., off-peak Micro ramp-down) without false alarms, while catching slow-ramp ("boiling-frog") FDI attacks that evade fast EWMA trackers.

---

## 3. Mathematical Formulations & Analytical Invariants

### A. 1-Layer Mean-Aggregator GNN with Self-Feature Concatenation
$$h_v^{(1)} = \text{ReLU}\left( W_1 \cdot \left[ x_v \parallel \frac{1}{|\mathcal{N}(v)|} \sum_{u \in \mathcal{N}(v)} \tilde{x}_u \right] + b_1 \right), \quad W_1 \in \mathbb{R}^{16 \times 8}, \ b_1 \in \mathbb{R}^{16} \tag{1}$$
*Where $x_v = [L_{\text{rep}}(v), \gamma_{\text{rep}}(v), L_{\text{ref}}(v), \gamma_{\text{ref}}(v)]^T \in \mathbb{R}^4$, $\tilde{x}_u$ uses healthy-tier imputation if $u$ is flagged suspected, and $L_{\text{ref}}(v) = 0.6 \cdot L_{\text{EWMA}}(v) + 0.4 \cdot \text{Median}_{u \in \mathcal{N}_{\text{healthy}}(v)}(L_{\text{rep}}(u))$.*

### B. Latent Linear Readout & Raw Trust Logit
$$z_v = w_2^T h_v^{(1)} + b_2, \quad s_v = \sigma(z_v), \quad w_2 \in \mathbb{R}^{16}, \ b_2 \in \mathbb{R} \tag{2}$$

### C. Sequential EWMA + Slow-Anchor CUSUM Drift Fusion
$$z_{\text{eff}}(v) = \max\left(z_{\text{fast}}(v), z_{\text{anchor}}(v)\right), \quad C_t(v) = \begin{cases} 0 & r_{\text{anchor}} < 1.25 \land z_{\text{fast}} < 1.8 \\ \min\left(8.0, \max(0, C_{t-1}(v) + r_{\text{anchor}} - 1.45)\right) & \text{otherwise} \end{cases}$$
$$\text{logit}_{\text{atk}}(v) = -3.0 + 0.45\,z_{\text{eff}}(v) + 0.90\,\max(0, C_t(v) - 1.5) + w_{\text{sage}}\ln\left(\frac{1 - s_v}{s_v}\right) \tag{3}$$
*Online baselines $(\hat{\mu}_v, \hat{\sigma}_v^2)$ freeze whenever $p_{\text{atk}}(v) \ge 0.50$, and calibrated trust $T(v) = \text{clip}(\sigma(-(\text{logit}_{\text{atk}}(v) + \ln 1.5)), 0.05, 1.00)$ maps the decision boundary to $T(v) < 0.40$.*

### D. Conflict Veto Invariant (Corrected)
$$\text{IF } \left( \text{steer\_in}(v) > 0.05 \ \land \ \Delta_{\text{ES}}(v) < 0 \right) \implies \Delta_{\text{ES}}(v) \leftarrow 0.0, \quad \Delta_{\text{TS}}(v) \leftarrow 0.5 \cdot \Delta_{\text{TS}}(v) \tag{4}$$
*Applies specifically when a cell is designated to absorb steered neighbor load (`receiving_steered_traffic=True`), allowing genuinely light-loaded Micro capacity cells to enter `SLEEP` while preventing capacity-anchor cells from sleeping simultaneously.*

### E. Trust-Weighted Utility Scalarization & EARTH Power Model
$$U_{\text{joint}}(v, \lambda) = \lambda \cdot \left[ T(v) \cdot \Delta_{\text{TS}}(v) \right] + (1 - \lambda) \cdot \left[ T(v)^2 \cdot \Delta_{\text{ES}}(v) \right] + \Delta_{\text{QoS}}(v) \tag{5}$$
$$P_{\text{EARTH}}(v) = \begin{cases} P_{\text{sleep}} & \text{if state}(v)=\text{SLEEP} \land \text{can\_sleep}(v) \\ P_0 + (P_{\text{max}} - P_0)\cdot L_{\text{true}}(v) & \text{otherwise} \end{cases}$$

### F. Page's CUSUM Optimal Stopping Test & $\epsilon$-Hysteresis Failover Barrier
$$S_0 = 0, \quad S_t = \max\left( 0, \ S_{t-1} + \frac{L_t - \mu_0}{\sigma_0} - k \right), \quad \text{Trigger } R_1 \to R_2 \iff \text{Loss}(R_1) > \text{Loss}(R_2) + 0.05 \tag{6}$$

### G. Authenticated Post-Quantum Handshake Latency & NTN Budget Bound
$$\tau_{\text{handshake}} = 3 \times \text{RTT}_{\text{LEO}} + \tau_{\text{wire}} + \tau_{\text{crypto}} = 75.0\text{ ms} + 10.91\text{ ms} + 1.27\text{ ms} = \mathbf{87.18\text{ ms}} < 90\text{ ms Target} \tag{7}$$
*Analytical 3-RTT hybrid IKEv2 budget inspired by **IETF RFC 9370** across 600 km transparent orbit ($\text{RTT}_{\text{LEO}} = 25\text{ ms}$, 3GPP TR 38.821 Table 6.1.1-1 normative target $< 90\text{ ms}$). Single-RTT rekeying budget is $27.53\text{ ms}$.*

---

## 4. Post-Audit Detection Experiment & Full Algorithmic Ablation

### 4.1 Hardened Experimental Protocol (`scripts/run_detection_ablation.py`)
* **Non-Stationary Traffic & Warmup Attacks:** 12-cell trajectories over 2,000 epochs with correlated diurnal waves ($\pm 0.14\sin$), cell phase offsets, and persistent/ramp/colluding attacks occurring in **both** the warmup window (epochs `350..1250`) and the held-out evaluation window (epochs `1400..2000`, `7,200` cell-epochs, `3.72%` attack prevalence).
* **Four Realistic Attack Families (All Held Out From Neural Training):**
  1. Persistent Gross FDI (5–10 epochs, $\Delta \in [0.25, 0.50]$)
  2. Persistent Stealth FDI (5–10 epochs, $\Delta \in [0.10, 0.16]$)
  3. Slow-Ramp ("Boiling-Frog") FDI (20–30 epoch linear ramp up to $0.26\text{--}0.36$)
  4. Randomized Multi-Cell Collusion (6–12 epochs, 2–3 random connected cells across the grid, random sign, $\Delta \in [0.14, 0.26]$)
* **Matched-FAR Calibration:** Every baseline threshold is calibrated on 5 disjoint validation seeds (`[11, 23, 37, 53, 71]`) at a common `0.50%` target FAR, then evaluated on 10 disjoint test seeds (`[42, 107, 211, 389, 523, 647, 761, 883, 941, 1039]`). Crucially, we explicitly include **`Temporal/Peer Drift Filter (No GNN)`** (`w_sage = 0.0`) to isolate the GNN contribution.

### 4.2 Comprehensive Ablation Table (10 Disjoint Test Seeds, Matched Validation FAR)

| Model Architecture | Precision | Recall | F1-Score | FAR | AUC-ROC | Stealth F1 | Ramp F1 | Collusion F1 | Mean Delay |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Per-Cell Temporal EWMA Z-Score** | $68.9 \pm 35.0\%$ | $23.0 \pm 6.9\%$ | $31.7 \pm 8.9\%$ | $1.09 \pm 1.51\%$ | $0.925$ | $0.7\%$ | $12.0\%$ | $24.2\%$ | $9.1\text{ ep}$ |
| **Spatial Neighbor Median Residual** | $73.8 \pm 14.0\%$ | $38.4 \pm 7.4\%$ | $49.6 \pm 6.9\%$ | $0.64 \pm 0.66\%$ | $0.845$ | $7.7\%$ | $48.2\%$ | $22.9\%$ | $5.8\text{ ep}$ |
| **1-Layer Mean-Agg GNN Only** | $73.4 \pm 10.1\%$ | $38.9 \pm 4.2\%$ | $50.6 \pm 5.0\%$ | $0.57 \pm 0.27\%$ | $0.866$ | $11.5\%$ | $38.9\%$ | $36.8\%$ | $4.5\text{ ep}$ |
| **2-Layer MLP (No Graph)** | $69.5 \pm 18.9\%$ | $43.0 \pm 4.7\%$ | $52.0 \pm 7.2\%$ | $0.93 \pm 0.93\%$ | $0.864$ | $13.9\%$ | $40.2\%$ | $37.5\%$ | $4.1\text{ ep}$ |
| **GNN + L1 Penalty** | $74.7 \pm 7.0\%$ | $41.1 \pm 3.8\%$ | $52.9 \pm 3.7\%$ | $0.55 \pm 0.20\%$ | $0.889$ | $13.3\%$ | $41.5\%$ | $39.0\%$ | $4.1\text{ ep}$ |
| **Temporal/Peer Drift Filter (No GNN)** | **$84.8 \pm 3.7\%$** | **$87.4 \pm 2.7\%$** | **$86.0 \pm 2.5\%$** | **$0.62 \pm 0.21\%$** | **$0.965$** | **$51.8\%$** | **$69.8\%$** | **$78.7\%$** | $2.0\text{ ep}$ |
| **Unified GNN + Drift Filter (AICOP)** | $83.5 \pm 3.4\%$ | $87.2 \pm 3.1\%$ | $85.3 \pm 2.3\%$ | $0.68 \pm 0.21\%$ | $0.963$ | $50.0\%$ | $68.3\%$ | $77.3\%$ | **$1.9\text{ ep}$** |

*Honest Scientific Findings:*
1. Adding the **tier-aware slow-anchor + CUSUM drift filter** lifts overall F1 from `31.7–52.9%` to **`85.3–86.0%`** (`AUC = 0.963–0.965`) and boosts slow-ramp detection from `12.0%` (per-cell EWMA) to **`68.3–69.8%`**.
2. Removing the 1-layer GNN (`Temporal/Peer Drift Filter (No GNN)`) achieves **`86.0%` F1** vs **`85.3%` F1** with GNN fusion; the GNN slightly reduces F1 variance (`2.5%` $\to$ `2.3%`) and cuts mean detection delay (`2.0` $\to$ `1.9` epochs), confirming that the sequential peer-relative drift filter drives the detection accuracy.

---

## 5. Master Quantitative Performance & Baseline Comparisons

### 5.1 100-Seed Batch & Mixed Diurnal EARTH Evaluation (`results/batch_100_seeds_experiment.csv`)

| Evaluation Dimension | Baselines | Unified AICOP-RAKSHA | Empirical Effect / Disclosure |
| :--- | :--- | :---: | :--- |
| **Peak SLA Violations ($P=2$, 50% Flap)** | Unmanaged: $55.32 \pm 1.09\%$<br/>Fixed-Hyst Guard ($H=3$): $11.68 \pm 1.51\%$<br/>Always-ON: $10.77 \pm 1.52\%$ | **$10.77 \pm 1.52\%$** | Matches Always-ON on attacked cells; Fixed-Hyst degrades to **$23.0\%$ ($P=4$)** and **$36.25\%$ ($P=6$)** vs AICOP **$8.0\%$** (`results/sla_sensitivity_sweep.csv`) |
| **Off-Peak EARTH Power Savings** | Always-ON: $0.0\%$ ($0$ sleeps) | **Capacity tier: $27.15 \pm 1.41\%$** ($3.02 \pm 0.16\%$ net) | `838` off-peak Micro `SLEEP` cell-epochs/trial; **0 coverage holes** (Macro tier always `ON`) |
| **CUSUM / BFD Detection Delay ($20\text{ ms}$ ticks)** | RFC 5880 BFD ($3\times 300\text{ ms}$): $1,719.0 \pm 852.6\text{ ms}$<br/>RFC 5880 BFD ($3\times 50\text{ ms}$): $463.8 \pm 253.2\text{ ms}$<br/>Arm 2 CUSUM: $77.0 \pm 12.5\text{ ms}$ | **Arm 3 Pre-Armed: $75.6 \pm 12.9\text{ ms}$** (All: $77.0\text{ ms}$) | **$-1.4\text{ ms}$** vs Arm 2 ($0$ nominal false alarms across $17,000$ pre-armed ticks; $r=0.232$); zero hard-coded FIB constants |
| **3-s Attack Window Packet PDR** | Static: $33.99 \pm 6.63\%$<br/>BFD ($3\times 300\text{ ms}$): $62.31 \pm 19.03\%$<br/>BFD ($3\times 50\text{ ms}$): $89.83 \pm 5.47\%$<br/>Arm 2 CUSUM: $96.63 \pm 1.50\%$ | **Arm 3: $96.63 \pm 1.50\%$**<br/>(1-s transient: $96.1 \pm 2.9\%$; steady: $96.9 \pm 1.8\%$) | **$+62.6\text{ pp}$** vs Static; **$+34.3\text{ pp}$** vs NTN BFD (measured on delivered packets over active controller paths) |
| **`RouteEngine` Dither Flapping** | `margin=0.00`: $26.61 \pm 4.49$ flaps | **`margin=0.05`: $0.00 \pm 0.00$ flaps** | Eliminated ($0$ flaps in $100\%$ of trials) |
| **Compute & `liboqs` Rekey Time** | Near-RT RIC budget: $10\text{ ms}\text{--}1\text{ s}$ (excl. E2 transport) | **GNN: $0.169 \pm 0.040\text{ ms}$**<br/>**RAN fusion: $0.392 \pm 0.034\text{ ms}$**<br/>**Ctrl loop: $0.409 \pm 0.035\text{ ms}$** | `500` iterations (`results/real_timing_benchmark.csv`); UDP RTT: $0.009\text{ ms}$; batch ML-KEM rekey: $0.34 \pm 0.04\text{ ms}$ |

### 5.2 Aligned 20-Trial Multi-Baseline Scenario (`scripts/run_scenario.py`)
All arms (`Null`, `Heuristic`, `Link-MLP`, `CUSUM`, `RFC 5880 BFD 3x50ms`, `RFC 5880 BFD 3x300ms NTN`, `TWAMP 0.15x2`, and `Static`) share identical onset alignment:
* **Severe Profile (`42%/hop`, ~`66%` two-hop path loss):** `NullDetector`, `HeuristicDetector`, and `AICOP-LinkMLP-Bridge` all achieve **`0.970` PDR** and **`185 ms`** mean switch (`RouteEngine` QoS weights drive failover before anomaly scores pass `0.60`), outperforming `TWAMP` (`0.957`, `615 ms`), `BFD 3x50ms` (`0.929`, `1,020 ms`), `BFD 3x300ms` (`0.758`, `2,537 ms`), and `Static` (`0.398`).
* **Medium Soft-Degradation Profile (`22%/hop`, ~`39%` two-hop path loss):** `CUSUMDetector` switches in **`320 ms`** (**`0.969` PDR**), outperforming `TWAMP` (`0.948`, `1,070 ms`), `BFD 3x50ms` (`0.893`, `1,972 ms`), `BFD 3x300ms` (`0.725`, `3,455 ms`), and `Static` (`0.639`).

---

## 6. Dynamic Crypto-Agility Engine & Multi-Suite Benchmarks

*(Unchanged native `liboqs` micro-benchmarks across 200 repetitions in WSL2 Ubuntu 24.04 x86_64; `real=True` across all 5 suites)*

| Cipher Suite | Key Exchange | AEAD Cipher | Handshake Wire | Handshake Mean (p95) | AEAD MB/s (1 KiB) | tx @ 8 Mbps | tx @ 50 Mbps |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `CLASSICAL_CHACHA` | X25519 | ChaCha20-Poly1305 | 64 Bytes | $0.271\text{ ms}$ ($0.371\text{ ms}$) | $89.7\text{ MB/s}$ | $0.064\text{ ms}$ | $0.010\text{ ms}$ |
| `PQC_CHACHA` | ML-KEM-768 | ChaCha20-Poly1305 | 2,272 Bytes | $0.087\text{ ms}$ ($0.108\text{ ms}$) | $93.4\text{ MB/s}$ | $2.272\text{ ms}$ | $0.364\text{ ms}$ |
| `PQC_AES` | ML-KEM-768 | AES-256-GCM | 2,272 Bytes | $0.088\text{ ms}$ ($0.120\text{ ms}$) | $72.9\text{ MB/s}$ | $2.272\text{ ms}$ | $0.364\text{ ms}$ |
| **`HYBRID_CHACHA`** | **X25519 + ML-KEM-768** | **ChaCha20-Poly1305** | **2,336 Bytes** | **$0.309\text{ ms}$ ($0.523\text{ ms}$)** | **$91.8\text{ MB/s}$** | **$2.336\text{ ms}$** | **$0.374\text{ ms}$** |
| **`HYBRID_AES`** | **X25519 + ML-KEM-768** | **AES-256-GCM** | **2,336 Bytes** | **$0.286\text{ ms}$ ($0.380\text{ ms}$)** | **$98.1\text{ MB/s}$** | **$2.336\text{ ms}$** | **$0.374\text{ ms}$** |

---

## 7. Automated Test Suite, Live 5G-SA Testbed & Artifact Availability

### 7.1 63 Automated Unit & Integration Tests & Real Timing Benchmarks
The repository is verified by **63 automated test executions** across five suites running live `liboqs-ML-KEM-768` and ZeroMQ (`python run_all_tests.py`):
* `test_crypto_agility.py` (19 tests)
* `test_scenario.py` (30 tests — including slow-ramp diurnal detection, off-peak EARTH `SLEEP` savings, RFC 5880 `PacketBFDRouteEngine`, observable IPDV jitter, and attack-frozen collusion recovery)
* `test_detector.py` (4 tests)
* `test_aggregation_engine.py` (8 tests)
* `test_gnuradio_integration.py` (2 tests)

### 7.2 Live 5G-SA End-to-End Testbed Validation (Open5GS + OCUDU gNB + GNU Radio ZMQ + srsUE)
Beyond core-only emulation, the controller pipeline is also exercised over a 5G-SA radio and core stack (`emulator/ocudu_srsran_backend.py`, `scripts/run_ocudu_srsran_live.py`, `results/ocudu_srsran_live_experiment.csv`), where the RAN FDI/cell-trust inputs remain synthetic (`corrupted_cells`) while the feeder paths, route actuation (`ip route replace`), and PQC keys (`ML-KEM-768`) are real:
* **17/17 5G SA PQ Core Scenarios (34/34 Runs):** Documented in `results/RESULTS.md` (`SBI` `72/72` `X25519MLKEM768` + `ML-DSA-65`, `N2/N3/N4` fail-closed `ML-KEM-768` IPsec, `RAKSHA-H1` PQ-SUCI `0xC`, native `open5gs-udmd` `ML-DSA-65` OAuth2, `N32/SEPP` PRINS, `raksha_nf/` CAF, and `discover/` CycloneDX 1.6 CBOM).

### 7.3 Artifact & Code Availability
* **Repository:** [https://github.com/Rahul109871234/raksha-net](https://github.com/Rahul109871234/raksha-net)
* **Verification Scripts:** `scripts/run_detection_ablation.py`, `scripts/run_100_seed_batch.py`, `scripts/run_coupling_experiment.py`, `scripts/benchmark_real_timing.py`, `scripts/run_scenario.py`, `scripts/generate_paper_tables.py`.

---

### Core References & Standards
1. **NIST FIPS 203 & FIPS 204 (August 2024):** *ML-KEM & ML-DSA Standards*, National Institute of Standards and Technology.
2. **IETF RFC 9370 (2023):** *Multiple Key Exchanges in the Internet Key Exchange Protocol Version 2 (IKEv2).*
3. **IETF RFC 5880 / RFC 5357:** *Bidirectional Forwarding Detection (BFD) & Two-Way Active Measurement Protocol (TWAMP).*
4. **3GPP TS 38.300 / TR 38.821 / TS 33.501:** *5G NR, NTN Requirements, and 5G Security Architecture.*
5. **F. Brach del Prever, S. D'Oro, L. Bonati, M. Polese, T. Melodia (2024/2025):** *PACIFISTA: Conflict Evaluation and Management in Open RAN.*
6. **G. V. Moustakides (1986):** *Optimal Stopping Times for Detecting Changes in Distributions*, The Annals of Statistics.
7. **G. Auer et al. (2011):** *How Much Energy is Needed to Run a Wireless Network? (EARTH Project)*, IEEE Wireless Communications.
8. **W. L. Hamilton, R. Ying, J. Leskovec (2017):** *Inductive Representation Learning on Large Graphs (GraphSAGE)*, NeurIPS.
9. **Open5GS Project:** *Open Source 5G Core and EPC Software Implementation.*
