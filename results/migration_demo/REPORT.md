# RAKSHA-NET Migrate: Quantum-Safe Migration Demonstrator Report

Transport: `lab`  |  KEM backend: `liboqs-ML-KEM-768`  |  Auth: `Ed25519+ML-DSA-65`

Audit chain valid: **True**  |  Audit events: 32  |  Overall: **PASS**

Scope: lab protocol (not TLS) with real X25519 + ML-KEM-768 and hybrid Ed25519 + ML-DSA-65 server authentication, pinned keys. Superseded for evidence purposes by `--transport tls`.

| Scenario | Result | Evidence |
|---|---|---|
| S0_baseline_classical | PASS | classical link up, handshake 6.812 ms / 5043 B |
| S1_migrate_to_hybrid | PASS | hybrid verified (wire=True), PDR during migration=1.0, longest outage=0.0 ms |
| S2a_downgrade_rejected_by_server | PASS | attacker stripped hybrid from offer -> rejected (PEER_REJECTED); live link PDR=1.0 |
| S2b_downgrade_detected_by_client | PASS | server would have agreed to classical; client detected tampered offer via transcript integrity (DOWNGRADE_DETECTED) |
| S3_failed_migration_no_outage | PASS | link cut mid-handshake -> migration aborted, old hybrid session kept (PDR=1.0); retry succeeded in 53.2 ms |
| S4a_unauthorised_rollback_denied | PASS | hybrid heal refused by policy; rollback without token denied (no authorization token); forged token denied (bad signature); replayed token denied (token replayed) |
| S4b_authorised_rollback_restores_service | PASS | signed, time-limited token accepted; DEGRADED classical link up. detect=31.7 ms, service restored=108.2 ms after fault |
| S4c_remigrate_to_hybrid | PASS | peer recovered -> back to verified hybrid, degraded flag cleared, PDR=1.0 |

## Handshake overhead (30 runs each, loopback)

| Profile | median ms | p95 ms | handshake bytes |
|---|---|---|---|
| classical | 2.866 | 3.918 | 5043 |
| hybrid | 3.177 | 3.842 | 8101 |

Loopback timings exclude network RTT; NTN latency effects are Phase 5.
