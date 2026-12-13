"""Cryptographic-state verifier: does what was NEGOTIATED match what POLICY requires,
and does the WIRE agree with what the endpoints claim?"""
from __future__ import annotations

import os
from typing import List, Optional

from .link import SessionState
from .policy import HYBRID, Policy

ML_KEM_768_PK, ML_KEM_768_CT = 1184, 1088


def wire_evidence(capture: List[dict], conn: Optional[int] = None) -> dict:
    recs = [r for r in capture if conn is None or r["conn"] == conn]
    pk = [r.get("kem_pk_bytes") for r in recs if r.get("kem_pk_bytes")]
    ct = [r.get("ct_bytes") for r in recs if r.get("ct_bytes")]
    return {"frames": len(recs), "mlkem_pk_bytes": pk[-1] if pk else None, "mlkem_ct_bytes": ct[-1] if ct else None,
            "hybrid_on_wire": bool(pk and ct and pk[-1] == ML_KEM_768_PK and ct[-1] == ML_KEM_768_CT)}


def verify_session(client: SessionState, server: Optional[SessionState], policy: Policy,
                   capture: Optional[List[dict]] = None, conn: Optional[int] = None, wire_fn=None) -> dict:
    wire_fn = wire_fn or wire_evidence
    checks = {}
    checks["profile_meets_policy"] = policy.accepts(client.profile)
    checks["client_server_agree_on_profile"] = server is None or server.profile == client.profile
    checks["transcripts_match"] = server is None or server.transcript_hash == client.transcript_hash
    if client.profile == HYBRID:
        checks["kex_has_classical_and_pq"] = client.kex_components == ["X25519", "ML-KEM-768"]
        # Simulated KEM fails this check unless the operator explicitly opted into dry-run mode.
        checks["kem_backend_is_real_mlkem"] = (client.kem_backend.startswith(("liboqs", "openssl-native-ML-KEM"))
                                               or os.environ.get("RAKSHA_ALLOW_SIM_KEM") == "1")
        if capture is not None:
            w = wire_fn(capture, conn)
            checks["wire_shows_mlkem768_shares"] = w["hybrid_on_wire"]
        # Quantum-safe end to end needs PQ authentication too, not only PQ key exchange.
        checks["server_auth_is_pq"] = ("ML-DSA" in client.auth or "mldsa" in client.auth
                                       or os.environ.get("RAKSHA_ALLOW_SIM_KEM") == "1")
    ok = all(checks.values())
    return {"ok": ok, "checks": checks, "profile": client.profile, "kex": "+".join(client.kex_components),
            "aead": client.aead, "peer_fp": client.peer_fingerprint, "transcript": client.transcript_hash,
            "handshake_ms": round(client.handshake_ms, 3), "handshake_bytes": client.handshake_bytes,
            "kem_backend": client.kem_backend, "auth": client.auth}
