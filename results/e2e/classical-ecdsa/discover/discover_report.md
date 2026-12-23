# Discover report: classical-ecdsa

Quantum-readiness score: **0.0 / 100** (100 x (1 - highest finding priority): the worst open item sets the score). PQ coverage: **7.1%** of inventoried protocol assets. Assets: {'algorithm': 11, 'certificate': 11, 'protocol': 14, 'related-crypto-material': 2}, libraries: 7.

| Priority | Interface | Threat | Finding | Migration target | DST milestone |
|---|---|---|---|---|---|
| 1.0 | suci | present-day | UE uses the null scheme | Enable SUCI protection (Profile A/B now, PQ scheme next) | M1 now (inventory + immediate fix) |
| 0.81 | n3 | HNDL | n3: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519 | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | nrf: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | ausf: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | udm: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | pcf: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | nssf: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | bsf: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | udr: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | amf: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | sbi | HNDL | smf: only ['X25519'] | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.72 | n2 | HNDL | n2: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519 | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.54 | n4 | HNDL | n4: AES_GCM_16-256/PRF_HMAC_SHA2_384/CURVE_25519 | X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2) | M2 high-priority migration (31 Dec 2028 for CII) |
| 0.4 | sbi | future-forgery | nrf: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | ausf: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | udm: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | pcf: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | nssf: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | bsf: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | udr: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | amf: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.4 | sbi | future-forgery | smf: certificate signed with ECDSA-P256 | ML-DSA-65 certificates | M2/M3 (PQ signatures, PKI) |
| 0.025 | n32 | residual | N32-c X25519MLKEM768 mTLS + N32-f PRINS (AES-256-GCM + ML-DSA-65) | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |

Known unknowns: Uu / RRC radio interface (UERANSIM simulation, no real air interface); USIM / SIM-card cryptography and SUCI computation location; HSM / KMS custody of private keys; NF-internal key storage at rest (files on disk in this lab); SBI OAuth 2.0 access tokens: not deployed (Open5GS has no Nnrf_AccessToken)
