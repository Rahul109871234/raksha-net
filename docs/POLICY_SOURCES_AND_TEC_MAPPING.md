# RAKSHA-NET: Policy Sources and TEC 910028 Clause Mapping

Verified 13 Dec 2026 against the primary PDFs:

- **DST**: "Report on Quantum-Safe Ecosystem in India: Roadmap to Quantum Resiliency", Government of India, DST / National Quantum Mission, May 2026 (140 pp).
- **TEC**: TEC 910028:2025 "Technical Report on Quantum Secure 5G / beyond 5G Core using Post-Quantum Cryptography", Release 1.0, January 2025 (78 pp).

Page numbers are physical PDF pages. In both documents the printed page number is the same as the physical page (TEC prints "N/78").

**Scope note.** RAKSHA-NET is a lab prototype. This document shows where its design is *aligned with* the DST roadmap and the TEC technical report. It is **not** a compliance or certification claim. Neither document is a binding standard (see A4 and A6), and no part of RAKSHA-NET has been tested by a designated TEC, STQC or BIS lab. Quotes are exact and shortened. "NOT FOUND" means a full-text search of the extraction returned nothing.

---

## Part A: Verification of clean-sheet claims

| # | Claim | Verified? | Exact wording (short quotes) | Page |
|---|---|---|---|---|
| A1a | Telecom is CII / "urgent adopter" | **Yes** | "Urgent Adopters, including Power Sector, Telecom Sector, ISRO, DRDO, ONGC, and other operators of critical information infrastructure (CII)"; table row "CII - Defence, Power, Telecom & Other Critical Sectors" | DST 114, 104 (also 33) |
| A1b | CII milestones 2027 / 2028 / 2029 | **Yes, but the exact dates are year-end** | "Milestones 1, 2 and 3 must be completed by 31 December 2027, 31 December 2028 and 31 December 2029 respectively" | DST 115 (table on 104; summary on 32-33, 36) |
| A1c | M1 = inventory, risk assessment, pilots, crypto-agility plan | **Yes, but incomplete** | M1 also includes governance, CBOM requests and PQC signatures: "Complete discovery and inventory of cryptographic artefacts"; "Conduct quantum risk analysis and prioritise assets"; "Perform crypto-agility assessment"; "Run pilots of PQC/Hybrid solutions… rollback plans"; "Start adopting PQC and/or Hybrid digital signatures" | DST 106 |
| A1d | Non-CII enterprise timelines | **Yes** | "Regular Enterprises 31 Dec 2028 / 31 Dec 2030 / 31 Dec 2033"; "baseline timelines of 2028, 2030, and 2033 respectively" | DST 104, 36 |
| A1e | (alt. framing in Sub-Group I) | **Note** | "commencing of migration to PQC of critical applications from January 2027 and to be completed by December 2029"; non-critical "January 2029 to December 2033" | DST 59 |
| A1f | CII sector list | **Yes** | "CII sectors — government, strategic, defence, power, telecom, transport, and… (BFSI)" | DST 36 |
| A2 | Preferential consideration for indigenous products, subject to suitability and interoperability | **Yes** | "Mandate preferential consideration of indigenously developed quantum-safe products and solutions in both public and private organisations, subject to technical suitability and interoperability." Section 9.0 A (Short-Term Actions). Related: "Public Procurement Order 2019 Cybersecurity Products (released by MeitY)" may be applied | DST 37; 34; 124 |
| A2b | (new) Indigenous PQC for critical sectors | **Found, not in clean-sheet** | "Indigenous PQC implementation is recommended to be used by critical sectors, however, other sectors may use standardised algorithms." | DST 57 (note 6) |
| A3a | CBOM: request from vendors | **Yes** | "Beginning from FY 2026–2027, start requesting CBOMs and Quantum Resiliency Roadmap from vendors" | DST 106 (also 110) |
| A3b | CBOM: mandatory from vendors | **Yes** | "Starting FY 2027–2028 mandate submission of CBOM from the vendors, through the procurement policy." | DST 106, 33 |
| A3c | CBOM at M2 / format | **Yes** | M2: "Require all suppliers to submit CBOMs and their resiliency roadmaps"; testing: "SBOM, CBOM, and QBOM frameworks as notified by CERT-In"; CBOM definition in footnote 2 | DST 107, 67, 37 |
| A4a | Advisory vs mandatory | **Mixed. It is advisory, and binding force comes through sectoral regulators** | Roadmap is "a reference for sectoral regulators, to give specific and binding mandates"; framework "is not itself a regulatory mandate"; "does not constitute a legal or regulatory mandate". However, Task Force text says "mandatory actions are recommended" | DST 103, 30, 51, 36 |
| A4b | Addressed to | **Yes** | Enterprises: "provides India's enterprises with a structured roadmap"; regulators: "guiding document for the sectoral regulators (RBI, TRAI, IRDAI, SEBI," … | DST 32, 50 |
| A4c | Named agencies | **Partly** | C-DOT: Task Force "chaired by… CEO, C-DOT". TEC: led Sub-Group I and the "National PQC Testing & Certification Program under TEC/STQC/BIS". CERT-In: CBOM formats; align roadmap with "nodal organisation for Cybersecurity (CERT-In)". DoT: only as TEC's parent ("TEC under the Department of Telecommunications"). **NCIIPC: NOT FOUND** | DST 13, 36, 67, 109 |
| A5a | Algorithms | **Yes (by reference only)** | Annexure lists "ML-KEM (Kyber)… FIPS 203", "ML-DSA (Dilithium)… FIPS 204", "SLH-DSA (SPHINCS+)… FIPS 205". No parameter sets are mandated. Higher assurance levels "require proportionally higher PQC security categories" | DST 93, 57 |
| A5b | Hybrid stance | **Yes, optional** | "Hybrid cryptography (classical + PQC) may be considered for adoption"; M1 "PQC/hybrid (classical + PQC) signatures" | DST 110, 32 |
| A5c | QKD vs PQC | **Yes** | "PQC is a more pragmatic & scalable approach"; QKD "may be suited for limited high-assurance/research-focused environments"; QKD users "must also combine PQC" | DST 32 (also 34) |
| A5d | AES-256 | **Yes** | "migrating from AES-128 to AES-256" | DST 36 |
| A6a | TEC document type and date | **Technical Report, not a standard** | "TECHNICAL REPORT"; "RELEASE 1.0 JANUARY 2025"; "does not intend to forge a strict regulatory agreement" | TEC 1, 18 |
| A6b | TEC audience | **Yes** | "cardinal users of this report are telecom operators and network service providers"; regulators "might make it mandatory" | TEC 19 |
| A6c | Interfaces covered | **SBI, OAuth/JWT, SUCI, N2, N3, PKI certs** | Migration table: "SBI Communication mTLS → PQ-mTLS"; "N2 CP Message DTLS / IPSec → PQ-DTLS / PQ-IPSec"; "N3 User Data IPSec → PQ-IPSec"; ECIES → ML-KEM. Also (m)TLS "& OAuth 2.0" | TEC 48-49 |
| A6d | N4 / N32 / SEPP / PFCP | **NOT FOUND** | none | none |
| A6e | SBI algorithms | **Yes** | Cert: "Homogeneous: ML-DSA-44/65/87", hybrid "ML-DSA_Ed448, ML-DSA_Ed25519"; KEX: "Hybrid: ECDHE_ML-KEM (e.g., X25519MLKEM768)"; AEAD "AES256_GCM, ChaCha20_Poly1305"; CA type "Private (Internal) CA" | TEC 51-52 |
| A6f | Fallback | **Yes. TEC permits fallback** | "Fallback Methods: TLS v1.2, Classical signature algorithms & Classical key exchanges supported" | TEC 52 |
| A6g | SUCI | **Yes** | New "Profile C" (homogeneous ML-KEM) and "Profile D" (ML-KEM + X25519/secp256r1); "AES-256 in CTR mode", HMAC-SHA-256 | TEC 59-60 |
| A6h | N2 / N3 algorithms | **Yes** | N2 PQ-DTLS: "signatures generated through ML-DSA… ML-KEM… AES256-GCM", over SCTP. N2/N3 PQ-IPsec: "Post-Quantum Key exchange algorithm with Post-Quantum Digital Certificates"; optional PQ pre-shared key | TEC 64-65 |
| A6i | OAuth/JWT | **Yes** | "each of the network functions is assigned with PQ JWT token by NRF"; token "encrypted using AES256_GCM" | TEC 57, 56 |
| A6j | AES-256 recommendation | **Yes, but softer in the table** | Text: "it is recommended to use AES-256". Migration table: "AES-128 → AES-256 (optional)". Targets: SUCI, AKA, Milenage, NAS | TEC 42, 50-51, 48 |
| A6k | Migration phases | **Undated, qualitative only** | "A phased migration approach should be implemented, starting with the most critical systems"; prioritise "5G-AKA procedure, SUPI concealment, and SBI communication" | TEC 66 |
| A6l | Testing / validation requirements | **None prescriptive** | Only "can also act as a reference for independent audits". Test requirements live in the DST/TEC framework instead (DST 52-79) | TEC 18-19 |
| A6m | Performance overhead | **Yes. TEC acknowledges overhead and gives no benchmarks** | "some algorithms might introduce overhead"; "does not provide specific performance benchmarks" | TEC 66, 67 |
| A6n | Crypto-agility, CBOM, CRL/revocation, HSM in TEC | **NOT FOUND** | none | none |

---

## Part B1: TEC 910028 clause mapping

Evidence keys: (i) SBI hybrid TLS 1.3 on Open5GS 2.8.0, pcap; (ii) PQ PKI + CRL; (iii) N3 IKEv2/ESP; (iv) crypto-agility controller; (v) crypto-state-aware routing; (vi) not done.

| TEC item | Page | RAKSHA status | Evidence / notes |
|---|---|---|---|
| SBI mTLS → PQ-mTLS (TLS 1.3, mutual) | 48, 51 | **Covered** | (i) NRF/AUSF/UDM/NSSF/BSF; `results/open5gs_sbi/` |
| Cert signature ML-DSA-44/65/87 (homogeneous) | 51 | **Covered** | (i)(ii) ML-DSA-65 leaf certs, ML-DSA-87 root. Hybrid composite certs (ML-DSA_Ed25519) are not used on SBI |
| Hybrid KEX X25519MLKEM768 | 51, 55 | **Covered** | (i) pcap-verified group |
| AEAD AES256_GCM | 52, 55 | **Covered** | TLS_AES_256_GCM_SHA384 appears in the SBI evidence |
| Private (internal) CA | 51 | **Covered** | (ii) `pki/make_pki.py`, `pki/out/issuing.crl` (CRL goes beyond TEC) |
| Fallback to TLS 1.2 / classical allowed | 52 | **Deliberate deviation** | (iv) rejects downgrades. This is stricter than TEC and matches DST p110 "without leading to downgrade attacks" |
| NRF checks NF profile against the NF's PQ certificate | 57 | **Covered (control plane)** | Native CAF verifies NRF profile vs mTLS PQ cert; Open5GS patch `0006` enforces RFC 8705 `x5t#S256` mTLS cert binding in UDM |
| PQ JWT / OAuth 2.0 token signing by NRF | 48, 57 | **Covered (prototype + native UDM)** | `migration/pq_oauth.py` + `sbi_token_gate.py` (`/oauth2/token` ML-DSA-65 JWS) + Open5GS `0006` NF-native verifier in `open5gs-udmd` (`default.oauth2`) |
| JWT carried under AES256_GCM | 56 | **Covered** | Tokens are signed by `ML-DSA-65` and carried inside TLS 1.3 `X25519MLKEM768` + `TLS_AES_256_GCM_SHA384` (N32-f PRINS also encrypts sensitive IEs under `AES-256-GCM`) |
| SUCI PQ-IES Profile C / D | 59-64 | **Covered (HPLMN proprietary `0xC`)** | RAKSHA-H1 (`0002` + `0004` + UERANSIM `0001..0004`): hybrid `X25519` + `ML-KEM-768` end-to-end UE↔UDM registration |
| AES-256 for SUCI / AKA / Milenage / NAS | 50-51 | **Not covered** | Outside SBI / N2 / N3 / N4 / N32 scope |
| N2 PQ-DTLS or PQ-IPsec | 64 | **Covered** | `n2` strongSwan IKEv2 `aes256gcm16-prfsha384-x25519-ke1_mlkem768` + `ML-DSA-65` + ESP over SCTP |
| N3 PQ-IPsec: PQ KEX + PQ certificates | 64-65 | **Covered** | (iii) `aes256gcm16-prfsha384-x25519-ke1_mlkem768`; charon log shows IKE auth "with ML_DSA_65 successful"; ESP AES-256-GCM |
| PQ pre-shared key on N2/N3 (optional) | 64-65 | **Not covered** | Certificate-based auth is used instead |
| QRNG/TRNG seeding | 48-50, 53 | **Not covered** | Uses the OS CSPRNG (`SecureRandomBytes` / OpenSSL) |
| AES-256 symmetric (table marks it "(optional)") | 42, 48 | **Covered** | SBI, N2/N3/N4, and N32-f PRINS use AES-256-GCM |
| Migrate firmware-update roots-of-trust first | 48 | **Not covered** | No code/firmware signing |
| Identify critical systems / interfaces (N1, N2, N3) | 66 | **Covered** | `docs/ARCHITECTURE_RAKSHA_5GSA_IIITDM.docx` + `discover/` live CycloneDX 1.6 CBOM with CERT-In §8.3 metadata |
| Prioritise 5G-AKA, SUPI, SBI | 66 | **Partial** | SBI, SUPI (`RAKSHA-H1` PQ SUCI), OAuth2 and N32 PRINS covered; 5G-AKA Milenage internals unchanged (tunnel/SUCI protected) |
| Assess performance / compatibility; hybrid during transition | 66 | **Covered** | Single-site & distributed WAN latency measurements (`results/RESULTS.md`); N3 LEO/GEO timings |
| Phased migration + continuous monitoring | 66 | **Covered** | (iv) policy-driven groups, rollback, audit log; native CAF (`raksha_nf/`) |
| NIST ML-KEM / ML-DSA / SLH-DSA | 66-67 | **Covered** | ML-KEM-768 and ML-DSA-65/87 are used; SLH-DSA is not used |
| Performance benchmarks (TEC gives none) | 67 | **Gap filled** | Our measurements address a gap that TEC acknowledges |
| N4, N32/SEPP, CBOM, crypto-agility, CRL | none | **NOT FOUND in TEC** | Our N4 (IPsec), N32/SEPP (`migration/n32_sepp.py`), CBOM (`discover/`), CAF and CRL (`pki/`) go beyond TEC |

**TEC counts (22 scored rows):** Covered 16, Partial 1, Not covered 4, Deliberate deviation 1. The two information rows (benchmarks, NOT FOUND items) are not scored.

> **Note (16 Dec 2026 refresh):** Part B1/B2 reflect updates from patches `0001`–`0006`, `discover/`, `raksha_nf/`, `migration/pq_oauth.py`, and `migration/n32_sepp.py`. Part A exact PDF quotes above remain unchanged from the 13 Dec 2026 extraction.

---

## Part B2: DST roadmap milestone mapping (telecom = CII dates)

| Milestone / action (CII deadline) | Page | RAKSHA status | Evidence / notes |
|---|---|---|---|
| M1 (31 Dec 2027): governance, Quantum Lead, board oversight | 106 | **Not covered** | Organisational; outside prototype scope |
| M1: discovery and inventory of crypto artefacts | 106, 110 | **Covered** | `discover/` generates signed CycloneDX 1.6 CBOMs (CERT-In §8.3 elements) from live SBI/IKE/SUCI/OAuth2/N32 observations |
| M1: request CBOMs (FY26-27), mandate CBOMs (FY27-28) | 106 | **Covered (tooling)** | Automated CycloneDX CBOM generator + ML-DSA signature (`discover/cbom.py`); vendor procurement is organisational |
| M1: quantum risk analysis and prioritisation | 106, 110 | **Partial** | Threat model plus per-NF crypto state (v); no Mosca-style formal QRA |
| M1: crypto-agility assessment / guiding principle | 106, 110 | **Covered** | (iv) |
| M1: pilots of PQC/hybrid with "rollback plans" | 106, 111 | **Covered** | (i)(iii) plus (iv) operator-signed, time-limited rollback |
| M1: PQC/hybrid signatures for software/firmware | 106 | **Not covered** | ML-DSA is used only for TLS/IKE auth |
| M1: new products crypto-agile, backward compatible, "without leading to downgrade attacks" | 110 | **Covered** | (iv) downgrade rejection |
| M1/M2: interim quantum-safe tunnels / gateways | 111, 113 | **Covered** | (iii) PQ-IPsec over GTP-U |
| M2 (31 Dec 2028): "no new classical-only deployments" | 107, 112 | **Partial** | Policy can enforce PQ-only groups (iv); lab only |
| M2: PQC-capable PKI, dual-chain/hybrid certs, retire classical root | 107, 112 | **Partial** | (ii) ML-DSA-87 root; no dual-chain on SBI |
| M2: upgrade HSMs, KMS to PQC-ready | 107, 112 | **Not covered** | (vi) |
| M2: assess performance overheads, baseline tests | 107, 112 | **Covered** | (iii) LEO/GEO; benchmarks |
| M2: independent third-party validation | 107, 112 | **Not covered** | Needs a designated lab |
| M2: continuous monitoring / telemetry | 107, 112 | **Partial** | (iv) hash-chained audit log; dashboard |
| M2: crypto incident playbooks for algorithm changes | 107, 112 | **Partial** | (iv) signed rollback; no written playbook |
| M2: contain classical-only systems in enclaves | 107, 113 | **Partial** | (v) crypto-state-aware routing/UPF selection |
| M2: all suppliers submit CBOMs | 107, 112 | **Not covered** | (vi) |
| M3 (31 Dec 2029): PQC/hybrid default for all systems | 113-114 | **Covered (core lab)** | SBI (all NFs), N2/N3/N4 IPsec, SUCI (`RAKSHA-H1`), OAuth2, and N32 SEPP PRINS prototype covered; live OTA RF + HSM pending |
| M3: PQC-only trust chains for internal systems | 114 | **Covered** | (ii) ML-DSA-87 → ML-DSA-65 chain (lab) |
| M3: all digital signatures PQC | 114 | **Partial** | SBI mTLS, IKE auth, CBOM signatures, CAF, OAuth2 (`ML-DSA-65`), and N32 JWS all use ML-DSA; binary/firmware code signing not in scope |
| M3: periodic algorithm / parameter review | 113 | **Not covered** | Process item |
| M3: conformance register of vendor algorithm usage | 114 | **Not covered** | (vi) |
| Cross-cutting: AES-128 → AES-256 | 36 | **Covered** | SBI and N3 use AES-256-GCM |
| Cross-cutting: National PQC Testing & Certification (TEC/STQC/BIS) | 36 | **Not covered** | External; a future certification target |

**DST counts (25 rows):** Covered 10, Partial 7, Not covered 8.

---

## Corrections to clean-sheet

| # | Correction |
|---|---|
| C1 | Give the deadlines as "no later than 31 December 2027 / 2028 / 2029" (CII). For enterprises use 31 December 2028 / 2030 / 2033 (DST 104, 115). Bare years are not precise enough. |
| C2 | Milestone 1 also includes governance, CBOM requests and PQC/hybrid code signing, not just inventory, risk, pilots and agility (DST 106). |
| C3 | The CBOM timeline has two steps. Vendors are *requested* to supply CBOMs from FY 2026–27, and submission is *mandated* via procurement from FY 2027–28 (DST 106). CERT-In formats apply (DST 67). |
| C4 | Preferential consideration is a Task Force recommendation in Section 9.0 A (DST 37). Also add DST 57: "Indigenous PQC implementation is recommended to be used by critical sectors". This matters because RAKSHA-NET uses NIST algorithms. |
| C5 | Do not call the roadmap "mandatory". It is guidance that sectoral regulators (e.g. TRAI) may make binding (DST 103, 30, 51). NCIIPC is not named. DoT appears only as TEC's parent. |
| C6 | TEC 910028 is a *Technical Report* (Release 1.0, Jan 2025), not a TEC standard. It is explicitly non-regulatory (TEC 1, 18). |
| C7 | TEC 910028 does not mention N4, N32/SEPP, CBOM, crypto-agility or CRL. Do not attribute these to TEC. |
| C8 | TEC *permits* fallback to TLS 1.2 and classical algorithms (TEC 52). Describe our downgrade rejection as stricter than TEC and aligned with DST 110. |
| C9 | AES-256 is "recommended" in TEC's text but "(optional)" in its migration table (TEC 42, 48). |
| C10 | DST p127 links a TEC TR titled "Final technical report on migration to PQC 28-03-25". The repo holds a file with a similar name. Confirm whether it is the same document as TEC 910028 before citing both. |
