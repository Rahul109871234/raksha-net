# AICOP Component: Independent Technical Audit

Scope: the AICOP part of RAKSHA-NET (`controller/aicop_bridge.py`, `anomaly_engine.py`, `route_engine.py`, `unified_controller.py`, `trust_engine.py`, `emulator/network_emulator.py`, the experiment scripts, `models/*.npz`, `results/*.csv`), checked against the claims in `README.md` sections 2 and 4 and in `docs/WHITEPAPER_AICOP_RAKSHA.md` (abstract, sections 4 to 6, 8.3).

Method: the repo was copied to `/tmp/aicop_audit` (no `__pycache__`, `runs/` or `generated_repo/`). Everything ran from that copy with system Python 3.10 (numpy, pandas, scikit-learn, scipy) on a 4-vCPU i7-12700H Linux sandbox. The original repo was not modified. The only file written into it is this report. Probe scripts were written to `/tmp/audit_scripts/` and are outside the repo.

Date: 2026-12-13.

---

## 1. Structure

### 1.1 Modules

| Module | What it is | Learned or hand-set |
|---|---|---|
| `controller/aicop_bridge.py::GraphSAGETrustEngine` | Per cell, builds a 4-D vector `x_v = [L_rep, S_rep, L_ref, S_ref]`, appends the 1-hop neighbour mean of `x_u`, and passes the 8-D result through a 16-unit ReLU layer and a sigmoid output. This is **one** aggregation layer (a 1-hop receptive field) followed by a dense readout. It is not a 2-layer GraphSAGE in the Hamilton et al. sense. | `W1 (16x8)`, `b1`, `w2 (16)`, `b2` are **learned** (Adam, 200 epochs) on synthetic data from `_generate_trust_training_data` (seed 42). The `exp(-2.5*L1)` penalty and the 0.05 clip are hand-set. |
| `aicop_bridge.py::CausalBayesianTrustFilter` | Per-cell online EWMA mean and variance of reported load and SINR. Computes a chi-square-like surprise `z`, then `logit = -3.0 + 0.45 z + 0.35 log((1-s)/s)`. The cell is flagged when p ≥ 0.5, and the baseline stops updating while flagged. | **All hand-set**: prior -3.0, weights 0.45 and 0.35, alpha 0.15 and 0.02, std floors 0.040 and 0.028, initial variances, the 0.5 threshold and the trust mapping shift ln 1.5. Nothing here is learned. The "posterior" is a hand-weighted logistic score, and there is no causal graph. |
| `aicop_bridge.py::UnifiedAICOPBridge.build_non_oracle_features` | `x_ref = 0.6·EWMA(own reports) + 0.4·median(neighbour reports)` | Hand-set (alpha 0.2, weights 0.6/0.4) |
| `aicop_bridge.py::AICOPPolicyCoordinator.arbitrate_cell` | Toy TS/ES/QoS deltas, a "conflict veto" and trust scaling that together give a SLEEP/ON state | Hand-set constants. **It can never output SLEEP at the shipped settings** (see F2). |
| `anomaly_engine.py::HeuristicDetector` | Weighted sum of normalised latency, loss and queue, windowed and then EWMA-smoothed | Hand-set |
| `anomaly_engine.py::CUSUMDetector` | Page CUSUM on standardised loss or on the composite score, with `pre_arm()` to set S0 | Hand-set (k, h, mu0, sigma0) |
| `anomaly_engine.py::GraphSAGEFallback` / `AICOPDetector` | **Per-link 5-feature MLP** (`[lat/200, jit/50, loss, q, 1-thr/50]`, 5-sample mean). It uses no graph. `AICOPDetector` builds a `UnifiedAICOPBridge` but never uses it in `score()`. | Learned by `scripts/train_detector.py` on emulator profiles (normal versus medium/severe/failed), with an i.i.d. 80/20 split from the same emulator |
| `trust_engine.py::TrustEngine` | Link trust as an EWMA of a weighted sum of PDR, latency, anomaly and queue | Hand-set |
| `route_engine.py::RouteEngine` | Weighted route score (latency, PDR, congestion, trust, jam) with a 0.05 switch margin | Hand-set |
| `route_engine.py::ReactiveBFDRouteEngine` | "BFD" baseline: per-tick loss ≥ 0.40 counted for 15 ticks (with decrement) | Hand-set (see F5) |
| `unified_controller.py::UnifiedController` | Runs AICOP on RAN telemetry. If ≥2 cells are corrupted, it pre-arms CUSUM on GW-LEO1. Fails over when joint threat ≥ 0.30, the path is compromised and the hysteresis condition holds. | Hand-set |
| `emulator/network_emulator.py` | Five discrete link profiles (latency, jitter, loss, throughput, queue) with linear ramps, Gaussian sampling and Bernoulli packet sends | Hand-set |

### 1.2 Data flow (as implemented)

```
RAN side (synthetic in every experiment, including the "live" srsRAN run):
  reported (load, sinr) per cell ──► build_non_oracle_features ──► x_v = [rep_l, rep_s, ref_l, ref_s]
       └► GraphSAGE (8-D [x_v || mean_nbr x_u]) ──► s_v
       └► CausalBayesianTrustFilter(x_v, s_v) ──► p_attack, trust T(v)
       └► AICOPPolicyCoordinator ──► state ON (always, see F2), is_corrupted = T<0.40
       └► corrupted_cells >= 2  ──► CUSUM.pre_arm(GW-LEO1, S0)
NTN side:
  NetworkEmulator.sample() ──► LinkTelemetry(lat, jitter, loss, thr, q)
       └► (Controller) HeuristicDetector / link-MLP ──► anomaly ──► TrustEngine ──► RouteEngine.score ──► R1/R2
       └► (UnifiedController) CUSUM ──► joint threat ──► hysteresis gate ──► R1→R2 + PQC rekey
Actuation: in simulation, a variable assignment. In the batch and coupling scripts, failover time =
           detection ticks + a hard-coded Gaussian "FIB" constant (168 ms warm / 188 ms cold).
```

- The 8-D feature vector is real: `[rep_l, rep_s, ref_l, ref_s, mean_nbr(rep_l), mean_nbr(rep_s), mean_nbr(ref_l), mean_nbr(ref_s)]`. Only 2 of the 8 values are independent per-cell observations. The rest are derived from the same reports.
- Training data is fully synthetic. `_generate_trust_training_data` and `run_detection_ablation.generate_train_dataset` draw uniform references and add Gaussian noise for honest samples, or ±0.25–0.65 offsets for "gross FDI". The shipped `models/aicop_trust_engine.npz` is exactly reproducible from `_train_trust_engine()` (verified, `allclose` holds). The ablation does **not** evaluate the shipped weights. It retrains a slightly different model per seed (different ranges: SINR 0.30–0.90 rather than 0.25–0.95, and offsets up to 0.60 rather than 0.65).
- Two separate "GraphSAGE" models exist. One is the 8-D cell-trust MLP (RAN). The other is a 5-D link MLP (NTN, `graphsage_fallback.npz`) that has nothing graph-based in it. The `--detector aicop` path in `run_scenario.py` uses only the link MLP.

---

## 2. Reproduction table

All commands ran from `/tmp/aicop_audit`. Every run finished in under 8 minutes, so no seed or trial counts had to be reduced.

| Claim (source) | Claimed | Reproduced | Command | Verdict |
|---|---|---|---|---|
| Detection ablation, Unified GraphSAGE+Bayesian (README §4, WP Table 4.2) | F1 84.2 ± 2.7, P 96.3, R 74.9, FAR 0.1, AUC 0.979, collusion F1 96.1 | F1 84.2 ± 2.7, P 96.3 ± 0.9, R 74.9 ± 4.0, FAR 0.08, AUC 0.979, stealth F1 35.0, collusion F1 96.1 ± 0.8. The CSV is bit-identical to the committed one. | `python3 scripts/run_detection_ablation.py` (4.9 s) | **Reproduces exactly.** The meaning of the result is the problem (F6 to F9). |
| Same, on 20 fresh seeds (5000–5019) | n/a | F1 84.3 ± 2.4, FAR 0.10, AUC 0.978 | `/tmp/audit_scripts/abl_probe.py` | Generalises across seeds of the **same** generator |
| 100-seed batch PDR (README §2, WP abstract, §5) | 29.6 ± 4.8 → 96.8 ± 0.4 %, +67.16 pp, CI [66.19, 68.14] | 29.62 ± 4.82 → 96.79 ± 0.44, +67.16 ± 4.93 pp. The CSV is identical to the committed one apart from `controller_cpu_ms`. | `python3 scripts/run_100_seed_batch.py` (28.6 s) | **Reproduces exactly, but is true by construction** (F1) |
| Batch failover: BGP 1420.4, CUSUM 223.0, pre-armed 188.1 ± 3.6, all 201.7 ± 18.1 ms; r = 0.768 | as claimed | 1420.38 / 223.02 / 188.14 ± 3.63 / 201.67 ± 18.11 ms; r = 0.768 | same | Reproduces. Dominated by hard-coded constants (F3). |
| SLA under 50 % flapping: unmanaged 55.27, PACIFISTA 10.98, Always-ON 10.54, AICOP 10.54; t(99) = 50.65 | as claimed | 55.27 / 10.98 / 10.54 / 10.54; t = 50.65, p = 1.3e-72. **AICOP equals Always-ON in 100/100 trials and 60/60 sweep rows.** | same | Reproduces. AICOP never sleeps (F2). |
| AICOP vs reactive BFD vs static (README §2, n = 20) | failover 100–200 ms (mean 185); PDR 0.970 / 0.762 / 0.325; BFD outage 1.5–2.8 s | AI 0.970, BFD 0.762 ± 0.046, static 0.325 ± 0.017; AI route recovery mean 185, range 100–200 ms. **Harness-reported BFD recovery is 0.7–1.8 s, not 1.5–2.8 s**, and is offset by 2.0 s (bug). Measured on BFD's own clock it is 2.7–3.8 s. | `python3 -m scripts.run_scenario --trials 20 --compare-static --detector {heuristic,aicop}` (3–4 s each) | PDR values reproduce. The "AICOP" label is wrong because the detector does not matter: heuristic, aicop and a null detector all give the same result (F4). The BFD numbers are a strawman and the harness has a bug (F5). |
| Latency (README §4, WP §5) | GNN 0.128 ± 0.010 ms, loop 0.207 ± 0.006 ms, "40× under 8.4 ms" | Over all 500 iterations: GNN 0.135 ± 0.051 ms, loop 0.271 ± 0.085 ms. First 50 (the CSV): 0.122 / 0.240 ms. Committed CSV: 0.128 / 0.207. | `python3 scripts/benchmark_real_timing.py` | Order of magnitude reproduces and depends on the host. The deadline is unsourced (F10). |
| 3-arm coupling (`run_coupling_experiment.py`) | n/a | Means match. Per-trial values differ from the committed CSV (arm-3 seed 42: 230.4 committed vs 194.8 reproduced) because `failover_ms` includes host wall-clock time of the PQC rekey. | `python3 scripts/run_coupling_experiment.py` | Not bit-reproducible (F15) |
| Flapping 0.92 ± 1.02 vs 17.7 ± 4.1 (19.3×) | as claimed | Batch CSV: identical. `flapping_stability_results.csv`: 0.82 vs 19.0 (different numbers for the "same" test). | both scripts | Reproduces. It is a toy rule, not the controller (F11). |

---

## 3. Findings

Severity scale. **Critical**: the claimed result is an artefact or is false as stated. **High**: the result is materially overstated, or a baseline or comparison is invalid. **Medium**: methodological weakness. **Low**: hygiene.

### Critical

**F1. Critical: `scripts/run_100_seed_batch.py::run_single_trial` (lines 63–66, 190–193). "PDR 29.6 % → 96.8 %, +67.16 pp" is an input parameter, not an outcome.**
`pdr_during_jammed = 1 - jam_loss` with `jam_loss ~ N(0.699, 0.045)`. `pdr_after_recovered = 1 - leo2_loss` with `leo2_loss ~ N(0.032, 0.004)`. The gain is `leo2_loss - jam_loss` drawn from those two Gaussians, and no detector, controller or route decision enters the computation. The "95 % CI [66.19, 68.14]" is a confidence interval on the difference between two hand-chosen means. The abstract presents it as a system outcome ("restores satellite PDR from 29.6 % to 96.8 %").
*Fix:* remove the number, or replace it with a PDR measured from packets actually delivered over the route the controller chose, during a fixed window, compared with baselines over the same trace.

**F2. Critical: `controller/aicop_bridge.py::AICOPPolicyCoordinator.arbitrate_cell`. The energy-saving path is dead code, so "beats PACIFISTA", "period-invariant" and "25.3 % / 8.4 % energy saving" are not supported by the code.**
`es_delta < 0` requires `load < sleep_load_thresh` (default 0.20). In that case `ts_delta = (0.5 - load)·0.6 ≥ 0.18 > 0.05`, so the "conflict veto" (Eq. 4) always zeroes `es_delta`. SLEEP is therefore impossible for any threshold ≤ 0.4167. A grid over load × trust confirmed 0 SLEEP decisions for thresholds 0.15 to 0.42. In the 100-seed batch, `aicop_sla_50flap_pct == always_on_sla_pct` in 100/100 trials and in 60/60 rows of `sla_sensitivity_sweep.csv`. So:
- "AICOP 10.54 % vs PACIFISTA 10.98 %, t(99) = 50.65" is really **Always-ON versus a 10-line hysteresis rule**. The trust score has no effect on the outcome.
- "Period-invariant because of quadratic trust scaling T(v)²" is false. The result is period-invariant because the cell never sleeps.
- There is **no energy model anywhere in the code**. A grep for EARTH, P_sleep, 672, 25.3 and similar finds only generator and formatting scripts. The 25.3 % / 8.4 % / 1.2 % figures are asserted in prose and cannot also be true alongside "matching Always-ON".
- "PACIFISTA" is not a reimplementation of Brach del Prever et al. (TNSM 2024). The script contains a 3-tick counter and the label "PACIFISTA". The real PACIFISTA is a pre-deployment conflict-analysis framework that profiles xApps statistically. It is not a runtime per-cell hysteresis timer.
*Fix:* fix the veto logic (veto ES only on cells that are **receiving** steered traffic, not on the sleeping cell itself), implement an explicit power model with stated parameters, and log the SLEEP count. Rename the baseline "fixed-hysteresis ES guard" and drop the PACIFISTA name unless its method is actually reproduced.

**F3. Critical: `run_100_seed_batch.py::run_single_trial` (lines 95, 115, 168) and `run_coupling_experiment.py` (lines 103–105, 115). Failover latencies are mostly hard-coded constants.**
Arm 1 is a 500 ms heartbeat check plus `N(420, 20)` ms. Arm 2 is CUSUM ticks plus `N(188, 4.5)` ms ("cold FIB"). Arm 3 is CUSUM ticks plus `N(168, 3.8)` ms ("warm FIB"). The "34.9 ms (15.6 %) coupling gain" is 20 ms of assumed FIB difference plus the ticks saved by setting CUSUM S0 = 3.5 against h = 4.5. Pre-arming happens if and only if the script injects FDI before jamming (60 of 100 trials), and the FDI is a gross spoof (0.10, 0.35) that is always detected. The r = 0.768 is created by this construction, as the whitepaper itself admits. The docstring of `unified_controller.py` says "zero hardcoded constants". That is false for the reported numbers. No measured Linux FIB timing backs 168 or 188 ms; real `ip route replace` takes sub-millisecond time.
*Fix:* report only detection delay in ticks from the simulator. Measure actuation on a real data plane. State the threat-model assumption ("terrestrial FDI precedes NTN jamming") as an assumption, not a finding.

**F4. Critical: `scripts/run_scenario.py::trial` and `controller/route_engine.py::RouteEngine.decide`. The 100–200 ms "AICOP proactive" failover does not depend on the AI detector.**
- `--detector heuristic` and `--detector aicop` give identical results across 20 seeds: PDR 0.970, recovery 185 ms, range 100–200 ms.
- A detector that always returns anomaly 0 gives 195 ms (100–300 ms) and PDR 0.970.
- The detector's anomaly score crosses 0.6 only 1.24 ± 0.05 s after onset, which is about 1 s **after** the switch.

The switch comes from `RouteEngine.score`: the weighted latency, PDR and queue of R1 versus a pristine R2 exceeds the 0.05 margin within 1–2 ticks of the ramp starting. README §2 says "Joint Anomaly Score ≥ 0.60 → Reroutes in 100–200 ms". That is false for this code.
*Fix:* report this result as "QoS-score routing with a clean backup path". Attributing it to AICOP requires an ablation in which the only change is the detector.

**F5. Critical/High: `route_engine.py::ReactiveBFDRouteEngine` and `run_scenario.py::_bfd_trial`. The BFD baseline is a strawman, and its harness is mis-aligned.**
1. *Not BFD.* RFC 5880 BFD is a liveness protocol. A session goes down after `detect_mult` consecutive missed control packets at the negotiated interval. Common deployments use 3 × 50 ms (150 ms), 3 × 10 ms (30 ms) or 3 × 3.3 ms in hardware. The repo's version instead needs a *loss-rate* sample ≥ 0.40 counted 15 times at a 100 ms tick, decrementing on misses. Per-hop severe loss is N(0.42, 0.05), so about 35 % of samples fall below 0.40 and the counter keeps decrementing. The claim also cites "3GPP TS 38.300" for BFD hold timers. BFD is IETF, and TS 38.300 does not define it.
2. *Harness bug.* The AI trial calls `_pdr(c, 20)` (20 extra ticks, 2.0 s) before onset. `_bfd_trial` and `_static_trial` do not. Their attack therefore starts 2.0 s earlier on their own clock, but `bfd_recovery_ms` is computed against the AI's `t_onset_ms`. Re-running with aligned onsets gives BFD recovery **2.7–3.8 s (mean 3.32 s) and PDR 0.695**, not 0.7–1.8 s and 0.762. The PDR window also silently drops BFD's first 2 s of outage.
3. *Fair baselines (audit simulation, same emulator, 20 seeds).* A loss-threshold rule at 0.10 with hold 1 gives 330 ms and PDR 0.968. Hold 3 gives 550 ms and PDR 0.961. Both are close to the claimed AICOP 0.970.
4. *A real BFD Monte Carlo at 42 % per-hop packet loss* (independent losses, 3 × interval) has median detection of **150 ms at 10 ms intervals** and 750 ms at 50 ms. At 66 % loss the medians are 50 ms and 250 ms. At full outage they are 30 ms and 150 ms. A correctly configured BFD therefore matches or beats 100–200 ms on hard failures. AICOP's real advantage could only be on *soft* degradations that BFD does not see, and that needs its own experiment.
*Fix:* fix the onset alignment. Implement packet-level BFD (RFC 5880 async mode, 3 × {10, 50, 300} ms). Add a loss-threshold baseline (TWAMP or IP SLA style, RFC 5357), and tune each baseline's threshold on validation data before comparing.

### High

**F6. High: `scripts/run_detection_ablation.py`. GraphSAGE adds nothing to F1, and the ablation table leaves out the row that would show it.**
On the exact repo trajectories, setting `w_sage = 0` (temporal chi-square filter alone, no GNN) gives **F1 84.6 ± 2.3, AUC 0.983, stealth F1 44.2, collusion F1 90.7, FAR 0.21 %**. With the GNN the figures are F1 84.2, AUC 0.979, stealth 35.0, collusion 96.1, FAR 0.08 %. On 20 fresh seeds: 85.6 without the GNN versus 84.3 with it. The GNN only moves the operating point: it lowers FAR and trades stealth recall for collusion recall. The whitepaper's "Why 2-layer GraphSAGE is essential" and the "+13.2 pp from the Bayesian network" both compare against the *heuristic L1 penalty*. The gain comes from the per-cell temporal innovation test, which is an EWMA z-score.
*Fix:* add the rows "Temporal filter only (no GNN)" and "per-cell EWMA z-score", and compare at matched FAR. Drop "essential". Call the model "one-layer mean-aggregator GNN".

**F7. High: `run_detection_ablation.py::generate_fleet_eval_trajectory`. The test world is built so that a per-cell temporal detector works.**
- Each cell's latent load is a fixed constant plus i.i.d. N(0, 0.05) noise. There is no diurnal pattern, no handover, no mobility and no correlated load between neighbours.
- Attacks occur **only** in the test window (epoch ≥ 1400). The first 1400 epochs are guaranteed clean, so the filter calibrates on known-clean data. This is a privileged assumption.
- Every attack lasts **exactly one epoch** and is drawn i.i.d. (25 % per epoch). Real FDI is persistent.

Audit probes (20 fresh seeds, same detector, my re-implementation validated to reproduce 84.2 exactly):

| Perturbation | Bayesian F1 | Stealth F1 | Collusion F1 | FAR |
|---|---|---|---|---|
| Baseline (as in repo) | 84.3 | 37.7 | 94.7 | 0.10 % |
| Persistent attacks, 10 epochs | 77.6 ± 11.6 | 10.8 | 85.5 | 0.11 % |
| Persistent attacks, 30 epochs (step) | 66.6 ± 26.8 | 3.1 | 51.0 | 0.13 % |
| **Slow-ramp attack, 30-epoch linear ramp** | **5.1 ± 7.4** (recall 4.4 %) | 0.3 | 1.2 | 1.08 % |
| Collusion at stealth amplitude | 58.1 | 37.0 | **19.3** | 0.09 % |
| Attacks from epoch 0 (no clean warm-up) | 79.4 ± 15.2 | 34.7 | 87.8 | 0.90 % |
| Non-stationary load (±0.15 sinusoid) | 84.3 | 37.7 | 94.8 | 0.09 % |

The "attack-frozen" baseline offers no protection against a boiling-frog ramp: the EWMA follows the attacker.
*Fix:* include persistent, ramped and adaptive (threshold-aware) attackers, realistic load traces, and attacks in the calibration period. Report detection delay and time-to-poisoning, not only per-epoch F1.

**F8. High: `run_detection_ablation.py::main`. The baselines are strawmen and nothing is calibrated on held-out data.**
- The "Tuned Spatial Median Residual" uses **load only**, compares a cell's raw report to its neighbours' raw median, and uses a fixed 0.12 threshold. Per-cell base loads are U(0.40, 0.65), so the honest residual is often larger than 0.12. That is why it gets a 28.5 % FAR, which the whitepaper then presents as "breakdown of 1-hop spatial medians". The breakdown is caused by the baseline design, not by collusion.
- The MLP, GraphSAGE-only and L1-penalty rows use fixed thresholds (0.40 and 0.25) that no one calibrated. The Bayesian row uses a different decision rule.
- There is no validation split. The Bayesian hyperparameters are hand-set and the repo has no record of how they were chosen. The F1 sensitivity is mild (81–84 for prior ±1 and w_chi2 0.30–0.60), but collusion F1 swings from 83 to 98 and FAR from 0.01 to 0.41 %.
*Fix:* choose every method's threshold on validation seeds at a common FAR (for example 0.1 %), then report recall or F1 on disjoint test seeds. Add a per-cell temporal residual baseline.

**F9. High: collusion claim (`generate_fleet_eval_trajectory`, collusion branch).** Collusion always hits the same fixed pair (gNB-09 and gNB-10), always pushes in the same direction (down), and uses an amplitude (0.18–0.32 load) about 2× the stealth amplitude. The detector judges each cell against its own temporal baseline, so a "collusion F1 of 96.1 %" says nothing about robustness to spatial collusion. At stealth amplitude it falls to 19 %. "Breakdown point" arguments about 1-hop medians do not apply to a detector that barely uses neighbours.
*Fix:* randomise the colluding sets (sizes 2 to 4, including interior cells) and the direction, use stealth-level amplitudes, and include attackers that also poison neighbours' references.

**F10. High: the 8.4 ms "O-RAN Near-RT RIC deadline" (`scripts/benchmark_real_timing.py` line 92; README §4; WP abstract and §5).** The value is a hard-coded print string with no source in the repo or the references. O-RAN (WG1 architecture, WG3 near-RT RIC) defines the near-RT RIC control loop as **10 ms to 1 s**. Loops under 10 ms belong to the real-time / dApp domain. The figures 8.4 / 0.207 = 40× and 8.4 / 0.128 = 65× are therefore meaningless. The benchmark also has problems of its own:
- It times `infer_cell_trust` (the L1-penalty path), not the Bayesian path that the headline F1 uses.
- It uses a wrong adjacency (`abs(i-j) in (1, 4)` wraps the row ends, so gNB-04 becomes adjacent to gNB-05).
- It stores only the first 50 of 500 iterations to CSV, so the published ± comes from a different sample than the printed mean.
- It excludes E2AP/E2SM ASN.1 decoding, RMR or SCTP transport, SDL access and KPM reporting periodicity. In practice KPM reporting runs at 100 ms to 1 s and dominates the loop.
*Fix:* say "compute cost about 0.1–0.3 ms per 12-cell evaluation on an i7-12700H in Python/NumPy, excluding E2 transport". Compare against the 10 ms lower bound only after measuring the whole E2 round trip in a real RIC.

**F11. High: flapping claim (`run_100_seed_batch.py` lines 273–293, `run_coupling_experiment.py::run_flapping_experiment`).** The "AICOP" arm is an inline toy rule, not `RouteEngine` or `UnifiedController`, which contradicts the docstring's "real RouteEngine hysteresis dither testing". The dither has amplitude 0.035 plus N(0, 0.008) noise, and the "AICOP" threshold is 0.05. Crossings happen only on more than 1.9σ noise excursions, while the naive rule switches on sign. So the 19.3× reduction follows directly from the parameter choice. Two scripts give two different numbers for the "same" test (0.92 versus 0.82).
*Fix:* drive the real controller with realistic near-threshold traces, compare against BFD/IGP dampening (RFC 2439-style) at matched reaction time, and report the trade-off between reaction delay and flap count.

**F12. High: "live 5G-SA validation" of AICOP (`scripts/run_ocudu_srsran_live.py::_ran_telemetry_from_phy`).** The 12 "cells" are synthetic. They are derived from one srsUE's DL SNR and bitrate with uniform jitter, and the FDI values (0.12, 0.32) are written by the script. There is one real gNB and no E2 interface or KPM. The whitepaper abstract presents the SLA, PACIFISTA and PDR results next to "tested against a live 3GPP Rel-17/18 5G-SA stack", but those results come from the synthetic batch.
*Fix:* separate clearly what ran on the live stack (route actuation, rekey, UE probes) from what is synthetic (all RAN-trust results).

### Medium

**F13. Medium: label and oracle leakage review.**
- *Detection ablation: no direct label leakage found.* Features use only reported values and their EWMA or median. Labels and attack types never enter the features. The Bayesian freeze uses its own prediction, not the label. No normaliser is fitted. The training generator is separate from the test trajectories (the same seed integer, but independent generators and distributions), and test windows do not overlap training data.
- *Indirect or privileged information:* (a) the clean 1400-epoch warm-up (F7); (b) the train and test generators are written by the same author with matched noise scales (honest σ 0.045/0.03 in training against about 0.054/0.036 at test) and matched attack ranges, so "held-out" stealth and collusion are held out by amplitude only; (c) the ablation's `true_loads` is never used, which is good.
- *NTN emulator, near-oracle feature:* `NetworkEmulator.sample` returns `jitter_ms = jit`, the **profile parameter** (times a burst multiplier), not a measured jitter. That value directly encodes the hidden profile (2/8/20/45 ms), and the link-MLP uses it as a feature (`jit/50`). `train_detector.py` uses an i.i.d. 80/20 split of samples from the same emulator profiles. Its test F1 measures how well it separates the profile table.
- *Emulator truth versus observation:* `NetworkEmulator.send` delivers packets with the profile's **mean** loss, while the detector sees a noisy sample. That is acceptable, but the PDR outcome is then a deterministic function of the profile and the route.
*Fix:* measure jitter from samples, use block-wise (time-separated) splits, and draw test attacks from a generator family that the detector designers did not write.

**F14. Medium: statistical claims.**
- Ablation figures are mean ± SD over 10 seeds, labelled "±", with no CI. That is acceptable if stated, but the seeds are runs of the same simulator and not independent datasets.
- `run_scenario.py` uses `pstdev` (population SD) and a paired t-test (t = 159.9, n = 20) on a deterministic emulator in which the static arm is (1-0.42)² by construction.
- t(99) = 50.65 compares PACIFISTA with Always-ON on shared random draws, so a tiny constant gap (0.44 ± 0.09 pp) becomes "significant" (F2).
- The PDR CI is a CI on input parameters (F1). The r = 0.768 is built into the design.
- No multiple-comparison control appears anywhere, and no effect sizes are given with uncertainty on real data.
*Fix:* report 95 % CIs (bootstrap over seeds, or block bootstrap over time on real traces), and do not run significance tests on outcomes the simulator fixes by construction.

**F15. Medium: reproducibility and drift.**
- `run_detection_ablation.py` re-implements the Bayesian filter in vectorised form instead of calling `CausalBayesianTrustFilter.update_and_score`. The deployed bridge also initialises `mu` from `ref` rather than from `rep`. The two paths can drift apart.
- The F1 reported is for per-seed retrained models, not the shipped `.npz`.
- `UnifiedController` adds host wall-clock time (including the liboqs rekey in `sec.on_threat`) to the simulated `failover_ms`, which makes `coupling_experiment_results.csv` non-deterministic. For seed 42, arm 3 is 230.4 ms committed versus 194.8 ms here.
- `run_scenario` has no committed CSV, and the README's BFD range of 1.5–2.8 s cannot be reproduced with the current code (it now gives 0.7–1.8 s, or 2.7–3.8 s once the onset is aligned).
- `Controller` writes `runs/live_state.json` relative to the current working directory on every tick.
*Fix:* have one implementation called by both the experiments and the deployed controller, pin package versions, keep simulated time separate from wall-clock time, and commit every CSV a claim depends on, together with the command that produced it.

**F16. Medium: terminology that overstates the method.**
- "Causal Bayesian Trust Network": there is no causal graph and no learned likelihood. It is a hand-weighted logistic score over an EWMA z-score and the GNN's log-odds.
- "2-layer inductive GraphSAGE that expands the receptive field": there is one 1-hop mean aggregation.
- "Reactive BFD (3GPP standard)": BFD is IETF.
- "Pareto utility arbitration": nothing computes a Pareto front. The utility in Eq. 5 is never evaluated in code, and λ is not used.
- "MAP threshold": no calibrated posterior exists.
- "TRL 4 (Testbed Validation)": this does not hold for AICOP, because no AICOP component has consumed real RAN telemetry.

### Low

**F17. Low.** README §2 says "Jamming 70 % loss". The scenario profile is 42 % per hop, which compounds to 66 % path loss over two hops, so the static PDR of 0.325 is (1-0.42)².

**F18. Low.** Whitepaper §2.1 describes macro and micro tiers with EARTH power parameters. No code uses these tiers. `arbitrate_cell` treats all 12 cells identically.

**F19. Low.** `AICOPDetector.__init__` builds a `UnifiedAICOPBridge` that `score()` never uses, and its LABEL changes to "AICOP-LinkMLP-Bridge". The naming suggests a GNN is involved in link scoring when it is not.

---

## 4. Claims to retract or reword

| Current claim | Action | Suggested wording |
|---|---|---|
| "PDR restored from 29.6 ± 4.8 % to 96.8 ± 0.4 % (+67.16 pp, 95 % CI [66.19, 68.14])" (README §2, WP abstract, §5) | **Retract** | Leave it out until PDR is measured from delivered packets under controller decisions, against tuned baselines. |
| "Reroutes in 100–200 ms … AICOP proactive" and "Joint Anomaly Score ≥ 0.60 → reroute" (README §2) | **Reword** | "In the discrete-event emulator, a weighted QoS-score router with a clean backup switches 1–2 ticks (100 ms each) after degradation onset. The result does not depend on the anomaly detector." |
| "Reactive BFD (3GPP standard), 1.5–2.8 s, PDR 0.762" | **Retract** | Replace with packet-level BFD (3 × 10/50/300 ms) and a tuned loss-threshold baseline, after fixing the onset bug. |
| "84.2 ± 2.7 % F1 … 96.1 % adjacent collusion F1" | **Reword** | "On a synthetic stationary 12-cell model with single-epoch, i.i.d. attacks and a clean warm-up period, the temporal-innovation filter (with or without GNN fusion) achieves about 84 % F1 at 0.1 % FAR. Stealth F1 is 35 %. Under persistent or ramped attacks, F1 falls to 5–67 %." Always report stealth F1 next to the headline. |
| "Why 2-layer GraphSAGE is essential" / "+13.2 pp from the Bayesian network" | **Retract** | The GNN adds no F1 over the temporal filter alone (84.6 vs 84.2). |
| "0.128 ms GNN / 0.207 ms loop, 40× headroom under the 8.4 ms O-RAN deadline" | **Reword** | "Python/NumPy compute cost of about 0.1–0.3 ms per 12-cell evaluation on an i7-12700H, excluding E2 transport and encoding. The near-RT RIC loop budget is 10 ms to 1 s." |
| "Beats reimplemented PACIFISTA … t(99) = 50.65"; "−14.1 pp at P = 4" | **Retract** | The AICOP arm equals Always-ON (it never sleeps). The baseline is not PACIFISTA. |
| "Saves 25.3 % off-peak capacity power (8.4 % daily …)" | **Retract** | No energy model is implemented, and the ES action is unreachable. |
| "19.3× flap reduction" | **Reword** | "A toy rule with a 0.05 threshold over ±0.035 dither flaps less than a zero-threshold rule." Better still, remove it. |
| "34.9 ms (15.6 %) cross-layer acceleration, r = 0.768" | **Reword** | Describe it as an assumed-constant model result (168 versus 188 ms FIB, with S0 priming). Not empirical. |
| "Tested against a live 5G-SA stack … reduces SLA violations …" (WP abstract) | **Reword** | Keep the live-stack claims to route actuation, the rekey and UE probes. State that the 12-cell RAN telemetry and FDI were synthetic. |
| "Causal Bayesian Trust Network", "Pareto arbitration", "MAP threshold", "TRL 4" | **Reword** | Use "hand-weighted logistic fusion of an EWMA innovation score and GNN log-odds", "rule-based xApp conflict guard", and TRL 3 for AICOP. |

---

## 5. Required changes before an external lab sees this

1. Remove or correct every claim marked Retract in §4: README §2 and §4, the whitepaper abstract and §§2, 4–6, 8.3, and the generated PDFs and poster (`scripts/generate_*`), which contain the same numbers.
2. Fix `arbitrate_cell` so that ES can actually fire. Add a real power model, or drop the energy claims.
3. Fix the onset misalignment in `run_scenario._bfd_trial` and `_static_trial`. Implement packet-level BFD and a loss-threshold baseline, and tune every baseline on validation seeds.
4. Re-run the ablation with: a temporal-filter-only row; thresholds calibrated on validation seeds at a matched FAR; disjoint test seeds; persistent, ramped, adaptive and randomised-collusion attacks; non-stationary load; and attacks during calibration. Report detection delay as well as F1, and report CIs.
5. Keep simulated time separate from wall-clock time in `UnifiedController`. Remove the hard-coded FIB constants from reported latencies.
6. Use a single implementation of the Bayesian filter for both experiments and deployment, and evaluate the shipped weights.
7. Take the 8.4 ms figure out of all documents.
8. State the threat-model assumption (that terrestrial FDI precedes NTN jamming) explicitly, and give a reason to believe it.

---

## 6. Real-testbed evaluation plan

### 6.1 Testbed

- **RAN:** srsRAN Project gNB (or OAI gNB) on USRP B210/X310 (or N310), at least 3 cells or sectors, preferably 4–6 so that neighbourhoods exist. Run them as separate gNB instances on separate USRPs or bands, in a cabled or shielded setup with attenuators.
- **UEs:** COTS UEs with test SIMs plus srsUE. Generate traffic with iperf3 or replayed traces with a diurnal shape and a mix of UL and DL.
- **Core:** Open5GS.
- **RIC:** O-RAN SC near-RT RIC (J or K release) or FlexRIC, with the E2SM-KPM v2/v3 service model. Write a KPM-monitor xApp that subscribes at 100 ms, 500 ms and 1 s reporting periods (whatever the E2 agent supports). It should log raw indications with E2 node timestamps and RIC receive timestamps.
- **Ground truth:** an independent channel. Use gNB-side metrics, logs or the JSON metrics socket (srsRAN) collected out-of-band through a separate collector, not through E2. These serve as the "true" values against which injected falsification is labelled.
- **FDI injection:** a shim between the E2 agent and the RIC (an E2 proxy, or a modified E2 agent build) that rewrites selected KPM fields for chosen cells according to pre-registered attack scripts: gross, stealth, persistent step, slow ramp, adaptive (stays just below the detector's last known threshold), and random multi-cell collusion. Log every injection with a timestamp, and use that log as the label.
- **Transport / NTN path:** two real paths (for example two Linux routers or FRR VMs, with `tc netem` driven by LEO RTT/loss traces or a satellite channel emulator). Configure **real BFD** in FRR or BIRD at 3 × 10, 3 × 50 and 3 × 300 ms, plus a TWAMP-light loss probe (RFC 5357). For RF impairment, inject noise legally and in a cabled setup (a GNU Radio noise source through a combiner, or an attenuator step). Do not radiate.

### 6.2 KPM metric mapping

The current features are synthetic "load" and "SINR" in [0, 1]. Map them to E2SM-KPM measurement names (3GPP TS 28.552 naming). **Check which measurements your gNB's E2 agent actually exports**, because srsRAN and OAI support only a subset that changes between releases.

| Current feature | KPM / source | Notes |
|---|---|---|
| `L_rep` (cell load) | `RRU.PrbUsedDl` / `RRU.PrbAvailDl` (or `RRU.PrbTotDl` as %), plus the UL equivalents | The primary FDI target. Normalise per cell using that cell's own capacity. |
| `S_rep` (cell SINR) | No standard cell-level SINR KPM. Use the UE-level CQI distribution, `L1M.SS-SINR` / `L1M.SS-RSRP` style distributions where available, or a mean CQI → SINR mapping | It is a distribution in practice. Use the mean and spread, not a single scalar. |
| Complementary consistency features (new) | `DRB.UEThpDl` / `DRB.UEThpUl`, `RRC.ConnMean` (or the active UE count), `DRB.RlcSduDelayDl`, `DRB.RlcPacketDropRateDl` / `DRB.PacketLossRateUl`, MCS distribution | Physical consistency checks such as load against throughput and UE count are much stronger than spatial medians. |
| `L_ref`, `S_ref` | Computed in the xApp from history and neighbours (as now) | Neighbour relations come from the NRT/ANR config, not a fixed grid. |
| NTN link `latency/jitter/loss/throughput/queue` | Not E2. Use TWAMP or BFD on the transport path, GTP-U echo (N3), UPF counters, and `tc -s qdisc` backlog | Measure jitter from samples. Do not copy a profile parameter. |

### 6.3 Protocol

1. **Pre-registration:** fix the metrics, attack scripts, baselines, thresholds-selection rule and success criteria before collecting test data.
2. **Data split by time:** use day or session 1 for training, day 2 for calibrating thresholds at a fixed FAR (for example 1 false alarm per cell-hour), and days 3 onward for testing. Attacks must also appear in the calibration period. Repeat across different traffic scripts and UE placements.
3. **Detection metrics:** report the per-cell-epoch ROC/PR with AUC (block bootstrap CI), detection delay distribution, false alarms per cell-hour, time-to-poisoning under ramp attacks, and performance against each attack family separately. Report stealth results first, not hidden behind the headline.
4. **Ablations:** compare per-cell temporal z-score, physical-consistency rules, the temporal filter alone, the GNN alone, and the fusion, all at matched FAR.
5. **Control loop:** measure E2 indication → xApp decision → E2 control (or A1 or O1 action) round trip, as the p50, p99 and max over at least 10⁴ loops, at each KPM period. Compare with the 10 ms – 1 s near-RT budget.
6. **Failover:** timestamp the impairment onset and the first packet on the new path using packet captures on both paths. Compare AICOP-triggered switching, real BFD (three intervals), TWAMP loss-threshold and static, using the same impairment traces (hard failure, 40 %, 70 % and ramped loss). Report outage duration, packets lost and the number of false switches per hour under nominal noise.
7. **Energy (only if ES is implemented):** apply a real action (cell deactivation or carrier off via E2SM-RC or O1, or srsRAN cell stop), measure power with a meter on the RU/USRP and host, and compare with Always-ON and a fixed-hysteresis guard. Report coverage and QoS impact measured on UEs.
8. **Reporting:** publish the raw logs (KPM indications, injection logs, pcaps), scripts and commit hashes, and give 95 % CIs over independent sessions rather than over simulator seeds.

---

*Audit artefacts (not in the repo):* `/tmp/audit_scripts/scen_probe.py` (null detector, BFD variants, real-BFD Monte Carlo), `/tmp/audit_scripts/abl_probe.py`, `abl_probe2.py` and `abl_probe3.py` (GNN-off ablation, fresh seeds, persistent, ramp, collusion and non-stationary probes, hyperparameter sensitivity). All five were run in the sandbox, and each command finished in under 3 minutes.
