# Open5GS and post-quantum crypto (RAKSHA-NET)

**There are two ways to run it** (see `lab/README.md` for profiles):
1. **Patched build (recommended):** Open5GS v2.8.0 plus `patches/0001` (configurable TLS groups) and optionally
   `patches/0002` (RAKSHA-H1 PQ SUCI). It is built against OpenSSL 3.5, an OpenSSL-backed libcurl and liboqs by
   `scripts/build_open5gs_patched.sh`, and verified with a clean-room build.
2. **Unmodified packages plus runtime workarounds (lab only):** the shim below and a drop-in libcurl. This is what the
   rest of this page describes. It was the first step, kept for comparison.

---

## Earlier result: unmodified packages, NF-to-NRF path

Result (13 Dec 2026, unmodified Open5GS v2.8.0 packages from the official PPA): NRF + AUSF + UDM + NSSF + BSF.
All four NFs register with the NRF over TLS 1.3 with **X25519MLKEM768** key exchange and mutual
**ML-DSA-65** certificates (ML-DSA-87 root). This was confirmed from a pcap of the loopback interface, which
showed ServerHello group X25519MLKEM768 and key shares of 1216 B / 1120 B. See `results/open5gs_sbi/`.

## Finding: Open5GS pins SBI key exchange to P-256

`lib/sbi/nghttp2-server.c` (v2.8.0, line 265):

```c
if (SSL_CTX_set1_curves_list(ssl_ctx, "P-256") != 1) {
```

Because of this line, the SBI server will only do P-256 ECDHE, even when it is linked to an OpenSSL 3.5
build that supports ML-KEM. Hybrid PQC cannot be negotiated without changing it. On the client side,
NF clients use `libcurl-gnutls`, and GnuTLS 3.7 has neither ML-KEM nor ML-DSA.

## How RAKSHA-NET gets PQC anyway (no source changes)

| Side | Mechanism |
|---|---|
| NRF (SBI server, OpenSSL) | OpenSSL 3.5 shared libs via `LD_LIBRARY_PATH` (3.x ABI-compatible), plus `agility_shim/raksha_groups_shim.so` (`LD_PRELOAD`). The shim replaces the hard-coded `"P-256"` with the operator policy in `RAKSHA_TLS_GROUPS`. |
| NF clients (curl-GnuTLS) | `migration/sbi_sidecar.py`, a boundary entity. The NF speaks h2c to the local sidecar, and the sidecar originates hybrid mTLS with the NF's own ML-DSA certificate. It verifies the negotiated group and logs every session. |

The shim is a lab technique. The production route is the upstream change in `patches/`.

## Reproduce

```bash
# 1. Open5GS 2.8.0 packages, extracted without root (see scripts/fetch_open5gs.sh)
# 2. OpenSSL >= 3.5 shared build in ~/ossl35, Python >= 3.15 on OpenSSL >= 3.5
cc -shared -fPIC -O2 -I$HOME/ossl35/include open5gs/agility_shim/raksha_groups_shim.c -o /tmp/raksha_groups_shim.so -ldl
OPENSSL=~/ossl35/bin/openssl python pki/make_pki.py --out pki/out
SHIM=/tmp/raksha_groups_shim.so unshare -rn python3.15 scripts/open5gs_pqc_sbi.py --mode hybrid
SHIM=/tmp/raksha_groups_shim.so unshare -rn python3.15 scripts/open5gs_pqc_sbi.py --mode classical
```

`unshare -rn` gives an isolated network namespace, so real root is not needed.

## Scope limits

- Only the NF-to-NRF path is protected (registration, heartbeat, discovery). NRF-to-NF notifications and
  NF-to-NF traffic stay on plaintext h2c on loopback in this run.
- The AMF (N2/SCTP), SMF and UPF were not started.
- The handshake medians are within run-to-run noise (about 4 to 8 ms in both modes, 200 to 300 handshakes per
  run), so no hybrid overhead is claimed beyond the measured byte cost (+2,272 B in the key shares).
