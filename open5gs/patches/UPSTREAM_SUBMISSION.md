# Ready-to-send upstream submission: configurable SBI TLS & hardening (Open5GS & UERANSIM)

Status: patches **0001–0006** (Open5GS v2.8.0) and **ueransim/0001–0004** (UERANSIM `e22e057`) have been built from source and verified end to end in the RAKSHA-NET lab (`scripts/verify_full_call_flow.sh`, **17/17 scenarios / 34/34 runs** passing across 8 single-site profiles + 3 distributed WAN delays in `results/RESULTS.md`, including **71 SBI TLS flows** on `X25519MLKEM768`, `TLSv1.3` min-version enforcement, **26/26 checks** and **14/14 native C OAuth2 cases** on `open5gs-udmd` in `pq-suci`). Nothing has been submitted upstream yet: the author has to open the issue and pull request from their own GitHub account.

Before sending, replace the placeholder e-mail `rahul@example.invalid` in the patch header (`git commit --amend --author`)
and add `Signed-off-by:` if the project asks for it.

## Patch inventory (what to send upstream vs keep downstream)

| Patch | Upstream target | Scope / Status |
|---|---|---|
| `0001-sbi-make-TLS-key-exchange-groups-configurable.patch` | Open5GS PR (ready) | Optional `default.tls.{server,client}.groups`; unchanged defaults |
| `0003-sbi-operator-configurable-allowed-nf-types.patch` | Open5GS PR (ready) | Optional `default.allowed_nf_types` list appended to NF profile & services |
| `0004-hardening-suci-hex-kem-key-allowed-nf-types.patch` | Split: `allowed_nf_types` + core cleanup ready; SUCI parts go with `0002` | Hardening fixes (`kem_key` wipe, canonical hex check, malformed `allowed_nf_types` logging instead of asserting) |
| `0005-sbi-configurable-tls-min-version.patch` | Open5GS PR (ready) | Optional `default.tls.{server,client}.min_version` (`TLSv1.3`/`TLSv1.2`), failing closed on unknown values (verified live in `o5pq`) |
| `0002-udm-amf-RAKSHA-H1-hybrid-PQ-SUCI.patch` | Separate RFC/proposal (do not bundle with 0001) | HPLMN-proprietary scheme `0xC` hybrid X25519 + ML-KEM-768 SUCI |
| `0006-sbi-native-mldsa-oauth2-enforcement.patch` | Separate security PR / lab enforcement | NF-native ML-DSA-65 + RFC 8705 OAuth2 enforcement in `lib/sbi` + client `default.oauth2.tokens` |
| `ueransim/0002-udp-send-refused-is-a-drop-not-a-crash.patch` | UERANSIM PR (ready) | Count `EPERM`/`EACCES`/`ENOBUFS` on UDP send instead of throwing & crashing gNB |
| `ueransim/0003-ue-suci-profile-a-csprng.patch` | UERANSIM private security advisory first | Replace `Random::Mixed()` LCG seed with `SecureRandomBytes()` for Profile A ephemeral key |
| `ueransim/0004-ue-no-imei-fallback-wipe-keys.patch` | Combine with `0003` advisory / clean-up PR | Return `NO_IDENTITY` instead of cleartext IMEI fallback on SUCI failure; `OQS_MEM_cleanse` key material |

## 1. Issue (open first)

**Title:** SBI TLS: key-exchange group is hard-coded to P-256, which prevents hybrid post-quantum TLS (X25519MLKEM768)

**Body:**

> `lib/sbi/nghttp2-server.c` (v2.8.0, line 265) calls `SSL_CTX_set1_curves_list(ssl_ctx, "P-256")`. This pins every SBI
> server to P-256 ECDHE, even when Open5GS is linked against OpenSSL ≥ 3.5, which supports the hybrid post-quantum group
> X25519MLKEM768 natively and offers it by default.
>
> Operators preparing for post-quantum migration cannot enable hybrid key exchange on SBI without patching. This is the
> direction of 3GPP TR 33.703 (Rel-20), and nationally of the TEC 910028:2025 SBI profile (hybrid ECDHE-ML-KEM).
>
> A related point is packaging. Distribution builds link `libcurl-gnutls`, and GnuTLS has no ML-KEM, so the client side
> cannot negotiate PQ groups either. Building against an OpenSSL-backed libcurl solves the client side once groups are
> configurable.
>
> Proposal: an optional `groups` key under `default.tls.server` and `default.tls.client`. The default is unchanged.

## 2. Pull request

**Title:** sbi: make TLS key-exchange groups configurable (enables hybrid PQC)

**Description:**

> Adds an optional `groups` setting (OpenSSL group-list syntax) for SBI TLS:
>
> ```yaml
> default:
>   tls:
>     server:
>       groups: X25519MLKEM768:X25519     # SSL_CTX_set1_groups_list
>     client:
>       groups: X25519MLKEM768:X25519     # CURLOPT_SSL_EC_CURVES
> ```
>
> * **Backward compatible:** when `groups` is not set, the server keeps the historical `"P-256"` and the client keeps the
>   TLS library default.
> * `SSL_CTX_set1_curves_list` is replaced by its modern alias `SSL_CTX_set1_groups_list` (same semantics). The selected
>   list is logged once at startup. An invalid list fails server start-up with an error.
> * The client checks the `curl_easy_setopt` result and warns when the libcurl TLS backend ignores the groups
>   (e.g. GnuTLS builds).
> * Tested on v2.8.0 with OpenSSL 3.5 and libcurl 8.11 (OpenSSL backend). All 5GC NFs plus UERANSIM: registration,
>   PDU session and data path pass. A loopback pcap shows ServerHello group 0x11EC (X25519MLKEM768) with 1216 B and
>   1120 B key shares, and mutual TLS with ML-DSA-65 certificates.
> * Not in this PR: changing the default to hybrid. That is a separate discussion once distributions ship OpenSSL ≥ 3.5.

Files changed: `lib/sbi/context.h`, `lib/sbi/context.c`, `lib/sbi/nghttp2-server.c`, `lib/sbi/client.c` (+40 / −3).
Patch 0002 (PQ SUCI) is a separate, larger proposal; do not bundle it with 0001.

## 3. Other findings worth reporting (separate issues, with care)

| Finding | Where | Suggested wording |
|---|---|---|
| SUCI scheme-output length held in `uint8_t` | `lib/sbi/conv.c`, `parse_scheme_output()` | Any scheme output above 255 bytes wraps around. That is harmless for Profile A and B, but any future KEM-based profile that reuses this parser would break (ML-KEM-768 ciphertext alone is 1088 B). Suggest `size_t` as a standalone change. RAKSHA-H1 does not use this parser. |
| `ogs_kdf_ansi_x963()` fixed 69-byte input | `lib/crypt/ogs-kdf.c` | Asserts `z_len + 4 + info_len <= 69`, which is fine for ECIES but not for hybrid KEM inputs. |

Report these as engineering limitations, not vulnerabilities. Neither was shown to be exploitable.

## 4. UERANSIM: gNB aborts when the kernel refuses a UDP send (ready to send)

Patch: `ueransim/0002-udp-send-refused-is-a-drop-not-a-crash.patch` (against e22e057). `Socket::send()` throws on any
`sendto()` error other than EAGAIN, and nothing catches it. Under a fail-closed IPsec policy, the first GTP-U packet
after an N3 SA loss gets EPERM and `nr-gnb` terminates. With the patch, EPERM, EACCES, ENOBUFS and the
unreachable/down errors are counted as dropped datagrams. Other errors still throw.

Tested in the RAKSHA-NET lab (pq-suci profile). With the SA torn down, 0/10 UE pings are delivered and the gNB stays
alive. With the SA restored, 5/5 UE pings succeed.

## 5. UERANSIM: SUCI Profile A ephemeral key from a non-cryptographic RNG (report privately first)

Patch: `ueransim/0003-ue-suci-profile-a-csprng.patch` (against e22e057). `generateSUCIProfileA()` builds the UE's
ephemeral X25519 key from `Random::Mixed()`, a 64-bit LCG seeded with the clock in nanoseconds. The ephemeral public key
is sent inside the SUCI. An observer who roughly knows the registration time can therefore search the seed space,
recover the ephemeral private key and de-conceal the SUPI, which defeats the purpose of SUCI. Profile B in the same file
already uses `/dev/urandom`.

The fix uses `SecureRandomBytes()` and fails closed if it is unavailable (further hardened in `ueransim/0004-ue-no-imei-fallback-wipe-keys.patch` to return `NO_IDENTITY` instead of cleartext IMEI and wipe keys with `OQS_MEM_cleanse`). It was tested in the RAKSHA-NET lab with
profile `pq-suci-a`: Profile A registration against the Open5GS UDM passes, and the MSIN is not visible. This is a
privacy weakness in a simulator, not in a commercial UE. Because it is a security issue, contact the maintainer
privately (GitHub security advisory) before opening a public PR. No exploit code was written; the issue is clear from
the source.
