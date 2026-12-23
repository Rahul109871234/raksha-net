# Third-party validation package

Nothing in RAKSHA-NET has been validated outside the author's lab. This package is designed so a third party can do
that in one working day on their own hardware: C-DOT, a TEC lab, an IIT / IISc 5G testbed, or a TSDSI member lab. It
gives them the means to reproduce or refute every claim.

## What has been done internally

| Check | How | Result |
|---|---|---|
| Full E2E + native hardening suite (23 Dec 2026) | `scripts/verify_full_call_flow.sh` across all 8 single-site profiles + 3 WAN delays (`lab/core.py`, Open5GS `0001`–`0006`, N32 SEPP) | **17/17 scenarios (34/34 runs)** passing; `pq-suci` **26/26 checks** (`14/14` direct-to-UDM C OAuth2 cases, `8/8` N32 cases) |
| Clean-room build (13 Dec 2026 baseline) | Fresh upstream clones (Open5GS v2.8.0, UERANSIM `e22e057`), repo patches applied with `git am`, built in empty directories with a fresh dependency root | `pq-suci` profile passed 19/19 checks before `0004`–`0006` and N32 SEPP (now superseded by the 23 Dec suite) |
| Independent review | Fresh-context reviewer (code and claims, not anchored on the author's conclusions) | 3 High, 3 Medium and several Low findings plus overclaims. All fixed or closed; see the table below |

### Independent-review findings and their disposition

| Finding | Severity | Disposition |
|---|---|---|
| Token gate: `..` in the path reaches a different service | High | Fixed: path normalisation and rejection in both Python gate and Open5GS C verifier (`0006`); raw-target test cases (plain and percent-encoded) |
| Token service issues any scope; UDM reachable without a token | High | **Closed by patch `0006`:** per-NF scope policy + `sub` bound to cert CN + NF-native C verification inside `open5gs-udmd` (`default.oauth2.require`) with least-privilege `nudm` tokens injected by callers (`default.oauth2.tokens`) |
| UERANSIM patch "not self-contained" | High | Not a defect: the patch uses helpers present in upstream base e22e057. Base commit now pinned in `scripts/build_ueransim_pq.sh`; clean-room build verified |
| Cleartext ICMP on N4 quoting PFCP (SMF started before UPF) | Medium | Fixed: UPF starts first, ICMP is covered by block policies, and the ESP-only check now fails on any non-ESP/IKE IPv4 packet |
| Fail-closed test could pass vacuously | Medium | Fixed: XfrmOutPolBlock delta, no SA left, raw GTP-U probes, positive control after SA restore. Found that UERANSIM's gNB aborts on EPERM |
| Decrypted MSIN not validated (non-digit BCD) | Medium | Fixed in C and Python: strict digits, 9–10 digits, filler only as the last nibble; test added |
| KDF had no label and did not bind pk_x; no zero-X25519 check | Low | Fixed: SharedInfo = "RAKSHA-H1" ‖ E ‖ C ‖ pk_x; zero check in UE and UDM |
| Patch 0001: unchecked `curl_easy_setopt` | Low | Fixed: warning when the TLS backend ignores the groups |
| CBOM: invalid protocol type `ikev2`, `none` function, dangling refs, hard-coded IKE algorithms | Low | Fixed |
| Stale or over-broad claims in docs | — | Rewritten. Numbers now come from `results/RESULTS.md`, generated from JSON |

## Test plan for an external lab

| # | Claim under test | Procedure | Pass criterion | TEC 910028 / DST reference |
|---|---|---|---|---|
| V1 | SBI uses hybrid ML-KEM with ML-DSA mTLS on all NF pairs | `make lab-pq`; open `results/e2e/pq/pcap/sbi.pcap` in Wireshark | Every ServerHello `supported_group = 0x11EC`; no cleartext HTTP/2 | TEC p51–52 (SBI profile) |
| V2 | Classical-only and certificate-less peers are refused | `discover.scan` probes plus the negative tests | Handshake failure / certificate_required | TEC p52; DST p110 (no downgrade) |
| V3 | N2/N3/N4 carry only ESP after IKEv2 with ML-KEM-768 | `results/e2e/pq/pcap/n{2,3,4}.pcap`; `swanctl --list-sas` | 0 non-ESP/IKE IPv4 packets; `KE1_ML_KEM_768` | TEC p64–65 (N3 IPsec) |
| V4 | Fail-closed on SA loss | the fail-closed block of `summary.json`, or re-run by hand | Probes refused while the SA is down; ESP after restore; no cleartext | DST p110 |
| V5 | PQ SUCI de-conceals correctly and interoperates | `--profile pq-suci`; `tests/test_pq_suci.py` | UE↔UDM registration; C↔Python both directions; tampering rejected | TEC (PQ SUCI profiles) |
| V6 | PQ tokens enforce scope, audience, expiry and binding | `migration/sbi_token_gate.py selftest --native` (or via proxy gate) | All security cases as expected; unauthenticated direct POST to UDM returns 401 | — (TS 29.510, RFC 8705) |
| V7 | CBOM reflects the live core | `discover/` output; validate against the CycloneDX 1.6 schema | Schema-valid; assets match V1–V5 observations | DST p106 (M1 inventory); CERT-In §8.3 |
| V8 | Reproducible from source | `setup_lab_env.sh`, `build_open5gs_patched.sh`, `build_ueransim_pq.sh` on a fresh Ubuntu 22.04 VM | Same pass/fail; record binary hashes | DST (independent testing) |
| V9 | Inter-PLMN N32-c / N32-f PRINS | `migration/n32_sepp.py selftest` + `tests/test_n32_sepp.py` | Downgrade rejected (403), unauthorized IPX patch blocked (403), replay blocked (403), valid PRINS decrypted (200) | TS 29.573 / TS 33.501 (beyond TEC 910028) |

**What an external lab should try to break, in priority order:**
1. Downgrade on SBI and IKE with an on-path box.
2. SUCI fuzzing on the UDM (malformed scheme output, length extremes).
3. Token-gate bypasses.
4. Crashing the RAN by triggering policy refusals.
5. Timing side channels in RAKSHA-H1 de-concealment (not reviewed).

## Outreach drafts (to be sent by the author)

**C-DOT / TEC Quantum Technology Division.** "I have a reproducible lab implementation of the TEC 910028:2025 SBI and
N3 recommendations on Open5GS 2.8. It covers hybrid ML-KEM TLS and IKEv2 with ML-DSA certificates, together with a
hybrid PQ SUCI scheme and a CERT-In-style CBOM generator. I am looking for a lab to independently reproduce or refute
the results using the attached test plan. Everything runs on one Ubuntu VM without root."

**IIT / IISc 5G testbed.** "Could we run the RAKSHA-NET SBI and N3 profile against your srsRAN or commercial gNB? The
core-side changes are two small Open5GS patches. I would like to measure the real-radio cost of a 1.1 KB PQ SUCI and
check RAN behaviour under fail-closed IPsec."

**Open5GS maintainers.** Use the issue and PR text in `open5gs/patches/UPSTREAM_SUBMISSION.md`.
