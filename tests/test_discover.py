"""Discover: CBOM structure (CycloneDX 1.6 + CERT-In §8.3 elements) and risk scoring. Offline."""
import json

import pytest

from discover.cbom import Cbom, canonical
from discover.risk import finding, summarize


def test_algorithm_assets_carry_certin_elements_and_honest_oids():
    c = Cbom("t")
    c.algorithm("ML-KEM-768"); c.algorithm("X25519MLKEM768"); c.algorithm("X25519")
    d = {x["name"]: x for x in c.doc()["components"]}
    mlkem = d["ML-KEM-768"]["cryptoProperties"]
    assert mlkem["oid"] == "2.16.840.1.101.3.4.4.2" and mlkem["algorithmProperties"]["nistQuantumSecurityLevel"] == 3
    assert mlkem["algorithmProperties"]["primitive"] == "kem" and "encapsulate" in mlkem["algorithmProperties"]["cryptoFunctions"]
    assert "oid" not in d["X25519MLKEM768"]["cryptoProperties"]          # no registered OID -> omitted, not invented
    assert {"name": "raksha:quantum-vulnerable", "value": "true"} in d["X25519"]["properties"]


def test_protocol_links_algorithms_and_doc_is_cyclonedx():
    c = Cbom("t")
    c.protocol("proto:x", "SBI nrf TLS", "tls", "1.3", ["TLS_AES_256_GCM_SHA384"], ["X25519MLKEM768", "AES-256-GCM"], {})
    doc = c.doc()
    assert doc["bomFormat"] == "CycloneDX" and doc["specVersion"] == "1.6"
    dep = next(x for x in doc["dependencies"] if x["ref"] == "proto:x")
    assert set(dep["dependsOn"]) == {"alg:X25519MLKEM768", "alg:AES-256-GCM"}
    assert canonical(doc) == canonical(json.loads(json.dumps(doc)))       # canonical form is stable


@pytest.mark.parametrize("kind,threat,prio", [("cleartext", "present-day", 0.8), ("classical_kex", "HNDL", 0.72),
                                              ("pq_hybrid", "residual", 0.04)])
def test_risk_scoring(kind, threat, prio):
    f = finding("sbi", "proto:x", kind, "d")
    assert f["threat"] == threat and f["priority"] == prio


def test_summary_orders_by_priority_and_scores():
    s = summarize([finding("n4", "a", "pq_hybrid", ""), finding("suci", "b", "null_suci", "")])
    assert s["findings"][0]["interface"] == "suci" and s["quantum_readiness_score"] == 0.0
    assert summarize([finding("n4", "a", "pq_hybrid", "")])["quantum_readiness_score"] == 97.0


def test_probe_timeout_is_indeterminate_not_rejected(monkeypatch):
    """bug-hunt #2: a timeout on one group used to stop probing and the untried groups read as 'not accepted'."""
    import ssl
    if not hasattr(ssl.SSLContext, "set_groups"):
        pytest.skip("needs Python >= 3.15 on OpenSSL >= 3.5")
    from pathlib import Path
    import discover.scan as sc
    pki = Path(__file__).resolve().parents[1] / "pki" / "out"
    if not (pki / "controller.key").exists():
        pytest.skip("needs pki/out")
    calls = []

    def fake_try(ip, port, ctx, sni, timeout=2.0, attempts=2):
        calls.append(1)
        n = len(calls)                                   # probes follow PROBE_GROUPS order
        if n == 1:
            return "indeterminate", "timed out"
        if n <= len(sc.PROBE_GROUPS) and sc.PROBE_GROUPS[n - 1] == "X25519":
            return "ok", {"group": "x25519", "version": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384", "chain": []}
        return "rejected", "NO_SUITABLE_KEY_SHARE"
    monkeypatch.setattr(sc, "_try", fake_try)
    p = sc.probe_sbi("127.0.0.1", "x", pki)
    assert len(calls) >= len(sc.PROBE_GROUPS)          # kept probing after the timeout
    assert "X25519" in p["accepted_groups"] and p["complete"] is False and p["indeterminate_groups"]
