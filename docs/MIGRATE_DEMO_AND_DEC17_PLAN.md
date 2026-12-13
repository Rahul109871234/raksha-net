# RAKSHA-NET Migrate: Demonstrator and the 12 to 17 Dec Plan

## What was built (in `migration/`)

| File | Role |
|---|---|
| `link.py` | Authenticated key exchange over TCP: X25519 and hybrid X25519+ML-KEM-768, Ed25519-signed negotiation, AEAD records |
| `policy.py` | Profiles, minimum acceptable profile, operator-signed, time-limited, peer-bound, replay-proof rollback token |
| `proxy.py` | On-path fault injector (downgrade, link cut, blackhole) that also records the wire |
| `verifier.py` | Compares negotiated state to policy and confirms ML-KEM-768 key shares (1184 B / 1088 B) on the wire |
| `controller.py` | Make-before-break migration, fail-closed rollback, continuity probe (PDR, outage time) |
| `audit.py` | Hash-chained audit log (tamper-evident) |
| `demo.py` | Runs the full scenario set and writes `evidence.json`, `wire_capture.json`, `audit.jsonl`, `REPORT.md` |
| `tests/test_migration.py` | 9 tests including the full demo |

## Run it (on your WSL2 with liboqs)

```bash
bash scripts/install_liboqs.sh        # once
make migrate-demo                      # or: python -m migration.demo
python -m pytest tests/test_migration.py -q
```

Output goes to `results/migration_demo/`. Commit that folder: it is your evidence.

## What the demo proves, and what it does not

Proves (in this lab protocol): hybrid migration without dropping probes, wire-level confirmation of the PQ shares, downgrade rejection on both server and client side, a failed migration that leaves the old session untouched, fail-closed behaviour when the peer loses PQ capability, authenticated and expiring rollback, and a tamper-evident audit trail.

Does not prove (state this plainly in any pitch or paper):
- It is a purpose-built protocol, **not TLS 1.3, IPsec or 3GPP SBI**. Not 3GPP or TEC compliant.
- Keys are pinned; there is no certificate chain yet (the TLS harness uses a self-signed ML-DSA-65 cert).
- Loopback only. No Open5GS network function is protected yet. No N3 user-plane coverage.
- The simulated KEM used for sandbox testing is not PQC. A report from a run without liboqs carries a warning banner. Only liboqs runs count as evidence.

**Status 12 Dec 2026 (real liboqs 0.15.0, OpenSSL 3.5.4):**
- Migration demo: 20/20 runs pass (`results/migration_batch.csv`); fault detect median 31.8 ms, restore median 58.9 ms.
- Server authentication is now hybrid Ed25519 + ML-DSA-65 (`migration/identity.py`); both signatures must verify.
- Real TLS 1.3 evidence: X25519MLKEM768 + ML-DSA-65 certificate, parsed from raw bytes (`scripts/tls_hybrid_evidence.py`, `results/tls_hybrid_evidence.json`).
- Crypto-state-aware UPF selection vs 3 baselines (`migration/crypto_trust.py`, `scripts/run_security_routing.py`, `results/security_routing.csv`).
- Tests: 10 new + 59 legacy pass.
- Build note: if `pip install liboqs-python` cannot find OpenSSL headers, build liboqs with `-DOQS_USE_OPENSSL=OFF -DBUILD_SHARED_LIBS=ON` into `~/_oqs`.

**Update 13 Dec 2026:** controller on real TLS 1.3 (`--transport tls`), ML-DSA PKI with CRL, unmodified Open5GS 2.8.0 SBI on hybrid PQC, and N3 IKEv2 + ML-KEM-768 IPsec are all built and measured. See README section 8 and `../RAKSHA-NET_CleanSheet_v1.1.docx`, whose 14 to 17 Dec plan replaces the table below.

## Plan to 17 Dec

| Day | Goal | Done when |
|---|---|---|
| Sat 12 Dec | Run `make migrate-demo` with liboqs; fix anything that breaks; commit `results/migration_demo/` | REPORT.md says PASS with backend `liboqs-ML-KEM-768`, no warning banner |
| Sun 13 Dec | Real TLS: get OpenSSL 3.5+ (native X25519MLKEM768), run an `openssl s_server`/`s_client` hybrid handshake on loopback, capture with tcpdump/tshark, confirm the group in the ServerHello | A pcap plus a script that prints the negotiated group |
| Mon 14 Dec | Put that TLS link behind the controller (replace `link.py` transport, keep policy, verifier, rollback). If Open5GS SBI allows TLS config, try AMF-NRF; if not, keep it a standalone SBI-style link | Same scenarios pass over real TLS |
| Tue 15 Dec | Crypto state into the trust engine: add profile, downgrade-events and verification-failures as node features; make UPF selection security-aware; run one compromised-UPF scenario vs latency-only routing | One results CSV and a small comparison table |
| Wed 16 Dec | Write-up: README section, 2-page brief with the demo table and honest limits, TEC 910028 clause mapping (sections 4 to 6) for what you cover | Reviewable PDF or MD |
| Thu 17 Dec | Dry run end to end, record a 3-minute screen capture, fix rough edges | Clean-machine run in under 5 minutes |

**If time runs short, cut in this order:** Day 15 (trust integration) first, then Day 14's Open5GS part. Do not cut Days 12, 13 and the write-up: a verified liboqs run and a real-TLS pcap are what make the claim credible.

## Immediate caveats

- The 17 Dec target is aggressive for real TLS plus Open5GS. Treat Open5GS integration as a stretch goal.
- Verify OpenSSL version support for `X25519MLKEM768` (3.5 and later) before committing to Day 13.
- Confirm with TEC 910028:2025 which algorithms and interfaces you should name before you write the clause mapping.
