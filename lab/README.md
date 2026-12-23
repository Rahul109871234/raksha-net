# RAKSHA-NET 5G SA lab

One command brings up a complete 5G standalone core with a simulated RAN, runs a UE call flow, collects wire evidence,
inventories the cryptography (CBOM) and tears everything down. No root is needed, because the lab runs in user and
network namespaces. **All numbers are in `results/RESULTS.md`**, which `scripts/summarize_results.py` generates from the
JSON evidence.

```bash
bash scripts/setup_lab_env.sh            # toolchain: OpenSSL 3.5, liboqs, Python 3.15, strongSwan 6.2, MongoDB, UERANSIM
bash scripts/build_open5gs_patched.sh    # Open5GS v2.8.0 + open5gs/patches (needed for pq-native / pq-suci)
bash scripts/build_ueransim_pq.sh        # UERANSIM e22e057 + RAKSHA-H1 patch (needed for pq-suci)
unshare -rnm --propagation private ~/py315/python/bin/python3 -m lab.core --profiles classical,pq-native,pq-suci --repeats 3
python3 scripts/summarize_results.py
```

## Topology (single source of truth: `topology.yaml`; distributed variant: `topology_distributed.yaml`)

```
 ran ns: UERANSIM gNB + UE ──N2 (SCTP/NGAP)──▶ core ns: MongoDB, NRF, UDR, UDM, AUSF, PCF, NSSF, BSF, SMF, AMF
        └──N3 (GTP-U/UDP 2152)──▶ upf ns: Open5GS UPF + ogstun ◀──N4 (PFCP/UDP 8805)──┘
```

## Security profiles

| Profile | Open5GS build | SBI | N2 / N3 / N4 | SUCI | Tokens |
|---|---|---|---|---|---|
| `plain` | packaged | h2c (cleartext) | none | null | – |
| `classical-ecdsa` | patched | TLS 1.3 X25519, ECDSA P-256 mTLS | IKEv2 x25519 | null | – |
| `classical` | packaged + shim + libcurl swap | TLS 1.3 X25519, ML-DSA-65 mTLS | IKEv2 x25519 | null | – |
| `pq` | packaged + shim + libcurl swap | TLS 1.3 **X25519MLKEM768**, ML-DSA-65 mTLS | IKEv2 x25519 **+ ML-KEM-768** | null | – |
| `pq-native` | **patched** (configurable groups) | same as `pq`, policy set in Open5GS YAML | same as `pq` | null | – |
| `pq-suci` | patched | same | same | **RAKSHA-H1** (X25519 + ML-KEM-768) | **ML-DSA-65 JWS** native in UDM (patch 0006) |

All IPsec profiles also install **fail-closed** XFRM block policies (host-to-host plus protocol, including ICMP).

Scope:
- Only `pq-suci` protects SUCI.
- Nothing protects the Uu radio interface, because UERANSIM simulates it.
- The `packaged` builds are unmodified Open5GS 2.8.0 PPA packages.
- `classical` and `pq` add two runtime workarounds: an `LD_PRELOAD` group-override shim and an OpenSSL-backed
  `libcurl-gnutls.so.4`. Neither is a deployment method.

## What every run checks (`summary.json → checks`)

- All NFs registered with the NRF, and PFCP associated.
- The UE registers, gets a PDU session, and pings through the UPF.
- **SBI:** no cleartext HTTP/2 on the core loopback, and only the policy group in every ServerHello.
- **N2 / N3 / N4:** the SA is established, and the link pcap contains ESP and IKE **and nothing else** (strict).
- **Fail-closed (N3, gNB to UPF):** the SA is torn down and raw GTP-U probes from port 2152 get EPERM. XfrmOutPolBlock
  rises by the probe count and no cleartext appears. After the SA is restored, the same probes leave as ESP (positive
  control).
- **`pq-suci`:**
  - the UE's scheme-12 SUCI is de-concealed by the Python reference;
  - a Python-concealed SUCI gets HTTP 200 from the live UDM;
  - the 14 token-gate cases behave as expected.
- **Discover:** a signed CycloneDX 1.6 CBOM and risk report are generated (`<profile>/discover/`).

## Findings (each fixed or worked around in the code; the reason is in a comment there)

1. **Open5GS pins the SBI server to P-256** (`nghttp2-server.c:265`). Patch 0001 makes the groups configurable.
2. **Open5GS links libcurl-GnuTLS**, which has no ML-KEM. Build against an OpenSSL-backed libcurl (done by patch build),
   or use the drop-in library in the `classical` and `pq` profiles.
3. **https URIs must be FQDNs** in Open5GS. NFs advertise `<nf>.5gc.mnc001.mcc001.3gppnetwork.org`.
4. **Default IPsec fails open.** Once strongSwan removes its policies, traffic goes out in clear. Two consequences:
   - strongSwan installs with `XFRM_MSG_UPDPOLICY`, so a block policy with an identical selector is silently
     replaced, then deleted. Block policies must use broader selectors.
   - ICMP errors quote protected payloads: a port-unreachable on N4 quoted a PFCP request. The UPF must start before
     the SMF, and ICMP must be covered.
5. **UERANSIM's gNB aborts** when a fail-closed policy refuses a GTP-U send (EPERM). In this lab an SA loss is
   therefore a RAN outage. This is the case for make-before-break rekeying.
6. **GTP-U uses UDP 2152 as both source and destination port.** A selector on both ports is bypassed by an ephemeral
   source port.
7. **Measurement discipline.** Profile-to-profile latency differences are smaller than run-to-run drift, so runs are
   interleaved (`--profiles`), and spread is reported.

## Files

| File | Role |
|---|---|
| `topology.yaml`, `topology_distributed.yaml` | Namespaces, links, NF placement and addresses, routes, WAN, subscriber, profiles, IPsec selectors |
| `configs.py` | Renders Open5GS, UERANSIM and strongSwan configs and the lab `/etc/hosts` |
| `core.py` | `CoreLab`: network, fail-closed policies, IPsec, MongoDB, NFs (UPF first), RAN, ping, SUCI interop, token gate, Discover, fail-closed test, evidence, teardown |
| `capture.py` | AF_PACKET capture per namespace to pcap; SBI TLS and ESP-only analyzers |
| `subscriber.py` | Subscriber provisioning |
