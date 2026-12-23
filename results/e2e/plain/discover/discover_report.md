# Discover report: plain

Quantum-readiness score: **0.0 / 100** (100 x (1 - highest finding priority): the worst open item sets the score). PQ coverage: **7.1%** of inventoried protocol assets. Assets: {'algorithm': 8, 'certificate': 0, 'protocol': 14, 'related-crypto-material': 2}, libraries: 6.

| Priority | Interface | Threat | Finding | Migration target | DST milestone |
|---|---|---|---|---|---|
| 1.0 | suci | present-day | UE uses the null scheme | Enable SUCI protection (Profile A/B now, PQ scheme next) | M1 now (inventory + immediate fix) |
| 0.9 | n3 | present-day | n3: no IKE/IPsec SA observed | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | nrf: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | ausf: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | udm: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | pcf: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | nssf: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | bsf: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | udr: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | amf: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | sbi | present-day | smf: HTTP/2 without TLS | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.8 | n2 | present-day | n2: no IKE/IPsec SA observed | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.6 | n4 | present-day | n4: no IKE/IPsec SA observed | Enable TLS 1.3 / IPsec with hybrid ML-KEM | M1 now (inventory + immediate fix) |
| 0.025 | n32 | residual | N32-c X25519MLKEM768 mTLS + N32-f PRINS (AES-256-GCM + ML-DSA-65) | Keep; monitor algorithm and library advisories | M3 continuous monitoring (31 Dec 2029) |

Known unknowns: Uu / RRC radio interface (UERANSIM simulation, no real air interface); USIM / SIM-card cryptography and SUCI computation location; HSM / KMS custody of private keys; NF-internal key storage at rest (files on disk in this lab); SBI OAuth 2.0 access tokens: not deployed (Open5GS has no Nnrf_AccessToken)
