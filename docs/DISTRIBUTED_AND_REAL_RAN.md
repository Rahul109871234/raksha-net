# Distributed core and the path to a real radio

## 1. What was measured: a distributed core over a WAN

`lab/topology_distributed.yaml` splits the control plane across two sites joined by a routed WAN link with `tc netem`
delay:

- **Edge site:** AMF and SMF.
- **Central site:** NRF, UDM, UDR, AUSF, PCF, NSSF, BSF and MongoDB.

Every NF-to-NF SBI call between the sites crosses that link on TLS 1.3. Run it with:

```bash
unshare -rnm --propagation private ~/py315/python/bin/python3 -m lab.core --topology lab/topology_distributed.yaml \
    --profiles classical-ecdsa,classical,pq-native --repeats 2 --wan-delay-ms 25
```

UE registration time (ms), median (min–max) of 2 interleaved post-fix runs (18 Dec 2026 baseline, `results/RESULTS.md`, `results/distributed/`):

| One-way WAN delay | classical-ecdsa (X25519, ECDSA certificates) | classical (X25519, ML-DSA certificates) | pq-native (X25519MLKEM768, ML-DSA certificates) |
|---|---|---|---|
| 0 ms | 64 (54–74) | 77 (67–87) | 78 (71–86) |
| 10 ms | 386 (373–399) | 514 (473–556) | 498 (495–502) |
| 25 ms | 866 (835–896) | 1130 (1115–1146) | 1144 (1143–1145) |

**Reading.** On a distributed core the visible post-quantum cost comes from **ML-DSA certificates, not ML-KEM**. ECDSA
to ML-DSA adds roughly +128 ms at 10 ms and +264 ms at 25 ms one-way. Adding hybrid ML-KEM on top of ML-DSA adds
roughly +14 ms at 25 ms (`1144` vs `1130` ms) and shows no consistent extra cost at 0–10 ms at this sample size.

The likely mechanism is that ML-DSA chains are 10.5× larger: 17.3 KB versus 1.6 KB PEM for leaf plus issuing CA. Each
mutual-TLS handshake's certificate flights then exceed TCP's initial congestion window, so they need extra round trips.
This is an **inference that is consistent with the numbers. It has not yet been verified packet by packet**, and n = 2
per cell is small.

**Engineering implications for operators.** Each of these is testable in this lab and none is done yet:

- Reuse SBI connections. Open5GS already uses HTTP/2, so measure how many fresh handshakes a registration triggers.
- Use ML-DSA-44 for NF leaf certificates.
- Compress certificates (RFC 8879).
- Suppress the intermediate certificate, or omit the known issuing CA from chains.
- Raise the initial congestion window on inter-site SBI links.

## 2. Multi-host and real radio status

| Item | Status | Notes |
|---|---|---|
| Separate machines (one VM or host per site) | **Tooling wired; multi-VM execution not run.** `lab/core.py` now supports `--only-ns <ns>` and `--render-only` (`namespace_manifest()` in `lab/configs.py`), unit-tested offline. All verified E2E runs so far still used single-kernel netns. | Run the generated per-host manifests across 3–4 VMs with real routing (`central`, `edge`, `upf`, `ran`). |
| Real gNB | **Tooling wired; OTA RF measurement pending.** `lab/core.py` supports `--ran-backend ueransim|srsran|external` and `--rf-driver zmq|uhd` (`srsran_gnb_config()`/`srsue_config()` in `lab/configs.py`); `emulator/ocudu_srsran_backend.py` already drives OCUDU + srsUE. Live E2E PQC suite so far ran UERANSIM. | Launch with `--ran-backend srsran` (ZMQ or UHD; supports `pq-native` / `pq-suci-a` — note `RAKSHA-H1` scheme 12 is currently implemented in `UERANSIM`, not yet in `srsUE`) or attach a remote SDR gNB with `--ran-backend external`. |
| Real UE / SIM | **Not run.** | A programmable SIM (e.g. sysmoISIM-SJA5) supports Profile A/B SUCI (`pq-suci-a`). RAKSHA-H1 (PQ SUCI, scheme 12) is currently implemented in patched UERANSIM + Open5GS UDM/AMF and would need an `srsUE` patch or USIM applet; see `docs/PQ_SUCI_RAKSHA_H1.md` limits. |
| Radio impact of the 1.1 KB PQ SUCI | **Not measured.** | RRC segmentation and airtime at cell edge need a real gNB and UE over RF. |

Known UERANSIM limitation: when a fail-closed IPsec policy refuses a GTP-U packet, the gNB process aborts
(`sendto failed: Operation not permitted`). In the lab this turns an SA loss into a RAN outage. A production gNB has to
handle EPERM/ENOBUFS on N3 sends without crashing, and an operator has to pair fail-closed policies with make-before-break
rekeying. That pairing is what RAKSHA-NET's migration controller provides.
