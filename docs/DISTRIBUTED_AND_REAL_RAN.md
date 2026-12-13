# Distributed core and the path to a real radio

## 1. What was measured: a distributed core over a WAN

`lab/topology_distributed.yaml` splits the control plane across two sites joined by a routed WAN link with `tc netem`
delay:

- **Edge site:** AMF and SMF.
- **Central site:** NRF, UDM, UDR, AUSF, PCF, NSSF, BSF and MongoDB.

Every NF-to-NF SBI call between the sites crosses that link on TLS 1.3. Run it with:

```bash
unshare -rnm --propagation private python3.15 -m lab.core --topology lab/topology_distributed.yaml \
    --profiles classical-ecdsa,classical,pq-native --repeats 2 --wan-delay-ms 25
```

UE registration time (ms), median (min–max) of 2 interleaved runs (`results/RESULTS.md`, `results/distributed/`):

| One-way WAN delay | classical-ecdsa (X25519, ECDSA certificates) | classical (X25519, ML-DSA certificates) | pq-native (X25519MLKEM768, ML-DSA certificates) |
|---|---|---|---|
| 0 ms | 214 (212–216) | 274 (224–324) | 278 (248–307) |
| 10 ms | 641 (611–671) | 776 (722–831) | 798 (762–835) |
| 25 ms | 1086 (1006–1166) | 1412 (1402–1423) | 1321 (1271–1371) |

**Reading.** On a distributed core the visible post-quantum cost comes from **ML-DSA certificates, not ML-KEM**. ECDSA
to ML-DSA adds roughly +135 ms at 10 ms and +326 ms at 25 ms one-way. Adding hybrid ML-KEM on top of ML-DSA shows no
consistent extra cost at this sample size.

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

## 2. What is not done: multi-host and real radio

| Item | Status | What it takes |
|---|---|---|
| Separate machines (one VM or host per site) | **Not run.** All sites are network namespaces on one kernel, so CPU contention and timers are shared. | Run the same topology on 3–4 VMs with real routing. `lab/core.py` would need a per-host mode (`--only-ns`); the configs are already host-independent. |
| Real gNB | **Not run** (UERANSIM simulates RRC/NGAP/GTP-U, not the PHY). | srsRAN Project gNB with ZMQ virtual RF and srsUE first, then a USRP B210/X310. The repo's `emulator/ocudu_srsran_backend.py` already drives an OCUDU/srsRAN setup. N2/N3 IPsec and SBI TLS are unchanged; only `ran` changes. |
| Real UE / SIM | **Not run.** | A programmable SIM (e.g. sysmoISIM-SJA5) supports Profile A/B SUCI. RAKSHA-H1 (PQ SUCI) would need card applet or ME-side computation; see `docs/PQ_SUCI_RAKSHA_H1.md` limits. |
| Radio impact of the 1.1 KB PQ SUCI | **Not measured.** | RRC segmentation and airtime at cell edge need a real gNB and UE. |

Known UERANSIM limitation: when a fail-closed IPsec policy refuses a GTP-U packet, the gNB process aborts
(`sendto failed: Operation not permitted`). In the lab this turns an SA loss into a RAN outage. A production gNB has to
handle EPERM/ENOBUFS on N3 sends without crashing, and an operator has to pair fail-closed policies with make-before-break
rekeying. That pairing is what RAKSHA-NET's migration controller provides.
