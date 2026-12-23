# Discover report: pq-suci

Quantum-readiness score: **40.0 / 100** (100 x (1 - highest finding priority): the worst open item sets the score). PQ coverage: **100.0%** of inventoried protocol assets. Assets: {'algorithm': 11, 'certificate': 11, 'protocol': 15, 'related-crypto-material': 4}, libraries: 7.

| Priority | Interface | Threat | Finding | Migration target | DST milestone |
|---|---|---|---|---|---|
| 0.6 | suci | downgrade | UDM still holds Profile A/B keys for legacy SIMs; retire when the SIM fleet has migrated | Re-provision SIMs to the PQ scheme, then retire Profile A/B home-network keys | M2 (remove fallback once peers migrate) |
| 0.05 | suci | residual | UE uses RAKSHA-H1 (X25519 + ML-KEM-768) | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.045 | n3 | residual | n3: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519/KE1_ML_KEM_768 | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | nrf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | ausf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | udm: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | pcf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | nssf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | bsf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | udr: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | amf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | smf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | n2 | residual | n2: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519/KE1_ML_KEM_768 | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.03 | n4 | residual | n4: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519/KE1_ML_KEM_768 | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.025 | token | residual | ML-DSA-65 JWS, certificate-bound | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.025 | n32 | residual | N32-c X25519MLKEM768 mTLS + N32-f PRINS (AES-256-GCM + ML-DSA-65) | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |

Known unknowns: Uu / RRC radio interface (UERANSIM simulation, no real air interface); USIM / SIM-card cryptography and SUCI computation location; HSM / KMS custody of private keys; NF-internal key storage at rest (files on disk in this lab)
