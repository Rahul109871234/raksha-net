# Discover report: pq-misconfig

Quantum-readiness score: **0.0 / 100** (100 x (1 - highest finding priority): the worst open item sets the score). PQ coverage: **85.7%** of inventoried protocol assets. Assets: {'algorithm': 11, 'certificate': 11, 'protocol': 14, 'related-crypto-material': 2}, libraries: 7.

| Priority | Interface | Threat | Finding | Migration target | DST milestone |
|---|---|---|---|---|---|
| 1.0 | suci | present-day | UE uses the null scheme | Enable SUCI protection (Profile A/B now, PQ scheme next) | M1 now (inventory + immediate fix) |
| 0.48 | sbi | downgrade | bsf: accepts ['X25519'] besides ['X25519MLKEM768'] | Hybrid-only policy with signed, time-limited rollback | M2 (remove fallback once peers migrate) |
| 0.045 | n3 | residual | n3: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519/KE1_ML_KEM_768 | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | nrf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | ausf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | udm: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | pcf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | nssf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | udr: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | amf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | sbi | residual | smf: ['X25519MLKEM768'] only | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.04 | n2 | residual | n2: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519/KE1_ML_KEM_768 | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.03 | n4 | residual | n4: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519/KE1_ML_KEM_768 | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |
| 0.025 | n32 | residual | N32-c X25519MLKEM768 mTLS + N32-f PRINS (AES-256-GCM + ML-DSA-65) | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |

Known unknowns: Uu / RRC radio interface (UERANSIM simulation, no real air interface); USIM / SIM-card cryptography and SUCI computation location; HSM / KMS custody of private keys; NF-internal key storage at rest (files on disk in this lab); SBI OAuth 2.0 access tokens: not deployed (Open5GS has no Nnrf_AccessToken)
