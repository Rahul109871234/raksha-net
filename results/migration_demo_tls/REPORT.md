# RAKSHA-NET Migrate: Quantum-Safe Migration Demonstrator Report

Transport: `tls`  |  KEM backend: `openssl-native-ML-KEM (OpenSSL 3.5.10 1 Dec 2026)`  |  Auth: `ML-DSA X.509 chain (mTLS)`

Audit chain valid: **True**  |  Audit events: 32  |  Overall: **PASS**

Scope: one SBI-style link (AMF<->NRF stand-in) on real TLS 1.3. Key exchange X25519MLKEM768 (OpenSSL native), mutual authentication with an ML-DSA-65 X.509 chain under an ML-DSA-87 root, CRL checked. Group selection and verification read from the TLS stack and from raw ClientHello/ServerHello bytes. Loopback only; not a 3GPP/TEC conformance test.

| Scenario | Result | Evidence |
|---|---|---|
| S0_baseline_classical | PASS | classical link up, handshake 32.761 ms / 0 B |
| S1_migrate_to_hybrid | PASS | hybrid verified (wire=True), PDR during migration=1.0, longest outage=0.0 ms |
| S2a_downgrade_rejected_by_server | PASS | attacker stripped hybrid from offer -> rejected (PEER_REJECTED); live link PDR=1.0 |
| S2b_downgrade_detected_by_client | PASS | server would have agreed to classical; client detected tampered offer via transcript integrity (TRANSCRIPT_MISMATCH) |
| S3_failed_migration_no_outage | PASS | link cut mid-handshake -> migration aborted, old hybrid session kept (PDR=1.0); retry succeeded in 90.9 ms |
| S4a_unauthorised_rollback_denied | PASS | hybrid heal refused by policy; rollback without token denied (no authorization token); forged token denied (bad signature); replayed token denied (token replayed) |
| S4b_authorised_rollback_restores_service | PASS | signed, time-limited token accepted; DEGRADED classical link up. detect=31.0 ms, service restored=190.4 ms after fault |
| S4c_remigrate_to_hybrid | PASS | peer recovered -> back to verified hybrid, degraded flag cleared, PDR=1.0 |

## Handshake overhead (30 runs each, loopback)

| Profile | median ms | p95 ms | handshake bytes |
|---|---|---|---|
| classical | 2.803 | 4.35 | 33019 |
| hybrid | 2.795 | 3.751 | 35019 |

Loopback timings exclude network RTT; NTN latency effects are Phase 5.
