# RAKSHA-H1: hybrid post-quantum SUCI (protection scheme 0xC)

**Status (13 Dec 2026):** implemented in the UE (UERANSIM patch) and the home network (Open5GS UDM/AMF patch), plus a
Python reference. All three interoperate end to end in the lab. **Not a 3GPP-standardised profile.**

## Why SUCI matters most

The SUPI (IMSI) of a subscriber stays valuable for years. A registration recorded today under ECIES Profile A or B
(X25519 or P-256) can be de-concealed later by a quantum adversary, which is "harvest now, decrypt later" applied to
identity. 3GPP TR 33.703 studies KEM-based SUCI, and TEC 910028 lists post-quantum SUCI profiles. Neither is a
normative profile yet.

## Construction

- **Scheme ID:** 12 (0xC). TS 33.501 Annex C.1 reserves 0xC–0xF for HPLMN-proprietary schemes, so a home network can
  deploy this without a standards change.
- **Home network keys:**
  - X25519 key pair `(sk_x, pk_x)`.
  - ML-KEM-768 key pair `(dk, ek)`, where `ek` is 1184 B and `dk` is 2400 B.
- **UE side** (fresh for every registration):
  - Ephemeral key: `E = X25519(e, G)`, with `e` from the CSPRNG.
  - Classical secret: `Z1 = X25519(e, pk_x)`.
  - PQ secret: `(C, Z2) = ML-KEM-768.Encaps(ek)`.
  - Key derivation: `K = X9.63-KDF-SHA256(Z1 ‖ Z2, SharedInfo = "RAKSHA-H1" ‖ E ‖ C ‖ pk_x, 64 B)`, split as
    `EK = K[0:16]`, `ICB = K[16:32]`, `MK = K[32:64]`.
  - Encryption and tag: `CT = AES-128-CTR(EK, ICB, BCD(MSIN))`, `MAC = HMAC-SHA256(MK, CT)[0:8]`.
  - Scheme output: `E ‖ C ‖ CT ‖ MAC`. That is 32 + 1088 + 5 + 8 = **1133 B** for a 10-digit MSIN.
- **Home network side:** recompute both secrets (rejecting an all-zero X25519 result), run the same KDF, check the MAC
  in constant time, then decrypt. The decrypted MSIN must be strict BCD: digits only, 9 or 10 digits, with the `0xF`
  filler allowed only as the last nibble. A failure on any part rejects the SUCI.

Design choices:

| Choice | Reason |
|---|---|
| Profile A as the template | Same KDF, cipher, MAC and BCD handling. Smallest change to both 3GPP stacks and to review effort. |
| Hybrid, not ML-KEM alone | Secure if *either* X25519 or ML-KEM-768 holds. This matches the hybrid stance in DST, TEC and the TLS/IKE work. |
| `"RAKSHA-H1" ‖ E ‖ C ‖ pk_x` as SharedInfo | Domain separation from other uses of the same keys; binds both ciphertexts and the home-network X25519 key. Tampering with any part changes `K`. |
| Strict MSIN validation after decryption | The MAC proves only that the sender encrypted to the HN public key, which anyone can do. Content must be checked before it reaches UDR URIs. |
| Fresh `e` and fresh encapsulation per registration | SUCIs for the same SUPI cannot be linked (tested). |

## Evidence

| Check | Result | Where |
|---|---|---|
| UE (C, UERANSIM) → UDM (C, Open5GS): registration, PDU session, ping | Pass in every run. Registration median 258 ms vs 212 ms for pq-native with null SUCI: about +46 ms, n = 2 interleaved, with overlapping spread. Treat it as an upper estimate. | `results/RESULTS.md` |
| UE SUCI as logged by the AMF, de-concealed by the Python reference | MSIN `0000000001` recovered | same, `suci.python_deconceal_of_ue_suci` |
| Python-concealed SUCI → live UDM `generate-auth-data` over ML-DSA mTLS | HTTP 200 | same, `suci.python_to_udm_http_status` |
| Tamper anywhere (E, C, CT, MAC), wrong HN keys, only one of the two secrets right, valid-MAC non-digit MSIN | Rejected | `tests/test_pq_suci.py` |
| Clean-room build (13 Dec fresh upstream trees plus patches) | pq-suci passed 19/19 checks (superseded by 23 Dec full suite in `results/RESULTS.md`) | `scripts/verify_full_call_flow.sh` |
| MSIN visible in the SUCI | No | `checks.suci_scheme_12_on_air` |

## Code

- `open5gs/patches/0002-udm-amf-RAKSHA-H1-hybrid-PQ-SUCI.patch`:
  - New file `lib/sbi/raksha-suci.c`.
  - `OGS_PROTECTION_SCHEME_IS_SUPPORTED()` replaces four copy-pasted allowlists.
  - hnet `kem_key` loading.
  - `uint8_t` → `size_t` for the scheme-output length.
  - liboqs dependency.
- `open5gs/patches/ueransim/0001-ue-RAKSHA-H1-hybrid-PQ-SUCI.patch`: new `homeNetworkKemPublicKeyFile` config key,
  scheme-12 conceal, CSPRNG for the ephemeral key (fails closed), and liboqs linking.
- `migration/pq_suci.py`: reference implementation and key generation (`python -m migration.pq_suci keygen`).

## Limits a reviewer should push on

0. **"Hybrid: secure if either holds" is a design argument, not a proof.** The construction is the standard
   concatenate-then-KDF combiner (sound in the random-oracle model). The tests only show that de-concealment needs
   both secrets.

1. **Not standardised.** Interoperability beyond this lab needs a 3GPP profile or a bilateral HPLMN agreement. An
   operator-specific scheme only works for the operator's own SIMs and UDM.
2. **SIM / USIM side.** On a real network SUCI is computed by the USIM or the ME. This lab computes it in the UE
   software (UERANSIM). Card memory, ML-KEM on a SIM and provisioning of the 1184 B key are untested.
3. **Message size and airtime.** The registration request grows by about 1.1 KB. That is harmless over IP, but on a
   real radio it means RRC segmentation and extra uplink airtime at cell edge. This is unmeasured; a real gNB is needed.
4. **Key management.** Rotating HN keys, protecting `dk` in an HSM, and running several key IDs side by side are not
   implemented.
5. **Side channels.** liboqs ML-KEM-768 and the Open5GS / UERANSIM crypto are used as-is. They have not been reviewed
   for side channels in this deployment.
6. **Downgrade.** A UE configured for scheme 12 never falls back. But a home network that also accepts Profile A
   lets an attacker-controlled UE choose the weaker scheme. Policy for retiring Profile A is the operator's decision.
