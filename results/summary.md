# RAKSHA-NET — Experiment Summary

> **Emulated Testbed** — PDPM IIITDM Jabalpur — Sovereign Technology for India  
> All results from statistical simulation (100ms emulated control cycle).  
> Not real satellites, RF jamming, QKD, or defense deployment.

**Trials:** 20 | **Backend:** liboqs-ML-KEM-768 | **Detector:** AICOP-LinkMLP-Bridge  
**Source:** `benchmark_graphsage.csv`

---

## Table: Multi-Phase Attack Dynamics (Before, Initial Dip, and Rerouted)

| Operational Phase | RAKSHA-NET (AI Routing) | Static Routing (No AI) | Impact / Note |
|:---|:---:|:---:|:---|
| **Normal (Pre-Attack)** | 0.972 | 0.972 | Baseline nominal traffic |
| **Initial Reaction Dip (Onset $\rightarrow$ Switch)** | **0.785** (21.5% loss) | **0.785** (21.5% loss) | Transient impact before failover |
| **Rerouted Steady-State (LEO-2 Backup)** | **0.970** | **0.398** (60.2% loss) | AI/QoS rescues link; Static stays jammed |
| **Post-Attack Recovery (Normal restored)** | **0.970** | **0.969** | Network profile restored to normal |
| **Route Recovery Latency** | **mean=185ms** (SD=36ms, min=100, max=200) | No failover | Emulated control cycles |
| **NIST ML-KEM-768 Rekey Latency** | **10.08 ms (wall-clock, SD=42.16)** | No rekey | Native C `liboqs` when compiled (else `MOCK`) |

> **Key takeaway:** The initial EW attack causes a measurable transient dip in packet delivery (78.5% PDR, 21.5% loss). In contrast to static routing which remains degraded (39.8% PDR), RAKSHA-NET switches traffic to LEO-2 in 185 ms mean emulated time, restoring attack-window delivery to 97.0%.

---

## AI vs Static Routing — Window-Wide PDR Comparison

| Window / Metric | AI/QoS Routing (RAKSHA) | Static (No Failover) | Advantage |
|:---|:---:|:---:|:---:|
| **Initial Reaction Dip** | 0.785 | 0.785 | **+0.000** |
| **Full 6-Second Attack Window** | 0.970 | 0.398 | **+0.572** |
| **Post-Attack Restoration** | 0.970 | 0.969 | **+0.001** |

---

## Route Recovery Statistics (emulated-clock ms)

| Stat | Value |
|---|---|
| Trials | 20 |
| Switch Success Rate | 20/20 (100%) |
| Mean Failover Latency | 185 ms |
| Standard Deviation | 36 ms |
| Range (Min - Max) | 100 ms - 200 ms |
