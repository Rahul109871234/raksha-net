"""Quantum-risk scoring and migration priority for 5G-core cryptographic findings.

priority = interface criticality x exposure weight. Exposure is "harvest-now-decrypt-later" (HNDL) for key
establishment and identity concealment, i.e. a confidentiality loss that a recording today realises later.
Signatures matter later, when forgery becomes possible. Cleartext is a present-day exposure.
"""
from __future__ import annotations

# How bad it is if this interface is broken (lab judgement; tune per operator)
CRITICALITY = {"suci": 1.0, "n3": 0.9, "sbi": 0.8, "n2": 0.8, "n4": 0.6, "token": 0.5}
EXPOSURE = {
    "cleartext":          (1.0, "present-day", "No cryptographic protection at all"),
    "classical_kex":      (0.9, "HNDL", "Recorded traffic decryptable once a CRQC exists"),
    "classical_suci":     (1.0, "HNDL", "Long-lived subscriber identity (SUPI) recoverable from recorded SUCIs"),
    "null_suci":          (1.0, "present-day", "SUPI sent in clear (null scheme)"),
    "classical_signature": (0.5, "future-forgery", "Authentication forgeable once a CRQC exists; not retroactive"),
    "tls12_allowed":      (0.6, "downgrade", "Legacy protocol version accepted alongside PQ"),
    "classical_fallback": (0.6, "downgrade", "Classical key exchange still accepted alongside hybrid"),
    "legacy_suci_keys":   (0.6, "downgrade", "Home network still accepts classical SUCI schemes (legacy SIMs stay HNDL-exposed)"),
    "unobservable":       (0.7, "present-day", "Could not determine the crypto state (incomplete probe): assume worst"),
    "identity_failure":   (0.9, "present-day", "Certificate does not verify (revoked, wrong name or untrusted chain)"),
    "pq_hybrid":          (0.05, "residual", "Hybrid PQ in place; residual implementation / side-channel risk"),
}
DST = {"HNDL": "M2 high-priority migration (31 Dec 2028 for CII)", "present-day": "M1 now (inventory + immediate fix)",
       "downgrade": "M2 (remove fallback once peers migrate)", "future-forgery": "M2/M3 (PQ signatures, PKI)",
       "residual": "M3 continuous monitoring (31 Dec 2029)"}
TARGET = {"cleartext": "Enable TLS 1.3 / IPsec with hybrid ML-KEM", "classical_kex": "X25519MLKEM768 (TLS) / ke1_mlkem768 (IKEv2)",
          "classical_suci": "PQ SUCI scheme (e.g. RAKSHA-H1, or the 3GPP profile when standardised)",
          "null_suci": "Enable SUCI protection (Profile A/B now, PQ scheme next)", "classical_signature": "ML-DSA-65 certificates",
          "tls12_allowed": "TLS 1.3 only", "classical_fallback": "Hybrid-only policy with signed, time-limited rollback",
          "legacy_suci_keys": "Re-provision SIMs to the PQ scheme, then retire Profile A/B home-network keys",
          "unobservable": "Restore reachability and re-scan; do not treat as compliant",
          "identity_failure": "Re-issue the NF certificate from the PQ PKI; investigate revocation",
          "pq_hybrid": "Keep; monitor algorithm and library advisories"}


def finding(interface: str, asset_ref: str, kind: str, detail: str) -> dict:
    w, threat, why = EXPOSURE[kind]
    return {"interface": interface, "asset": asset_ref, "kind": kind, "threat": threat, "why": why, "detail": detail,
            "priority": round(CRITICALITY.get(interface, 0.5) * w, 3), "dst_milestone": DST[threat],
            "migration_target": TARGET[kind]}


def summarize(findings: list) -> dict:
    f = sorted(findings, key=lambda x: -x["priority"])
    score = round(100 * (1 - max((x["priority"] for x in f), default=0)), 1)  # 100 = nothing above residual
    return {"quantum_readiness_score": score, "findings": f,
            "counts": {k: sum(1 for x in f if x["threat"] == k) for k in ("present-day", "HNDL", "downgrade",
                                                                          "future-forgery", "residual")}}
