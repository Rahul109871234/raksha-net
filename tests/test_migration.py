"""Tests for the RAKSHA-NET Migrate demonstrator. Uses real liboqs when present; otherwise the
simulated KEM is enabled for protocol-logic testing only."""
import os
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

try:
    import oqs  # noqa: F401
except Exception:  # noqa: BLE001
    os.environ["RAKSHA_ALLOW_SIM_KEM"] = "1"

from migration.audit import AuditLog
from migration.identity import HAS_MLDSA, ServerIdentity, ServerPublic
from migration.link import HandshakeError, LinkServer, client_connect
from migration.policy import CLASSICAL, HYBRID, Policy, RollbackToken
from migration.proxy import DOWNGRADE, FaultProxy


@pytest.fixture
def rig():
    op = Ed25519PrivateKey.generate()
    srv = LinkServer(Policy(min_profile=HYBRID, operator_pub=op.public_key()))
    proxy = FaultProxy(srv.addr)
    yield op, srv, proxy
    proxy.stop()
    srv.stop()


def test_hybrid_roundtrip(rig):
    op, srv, proxy = rig
    s = client_connect(proxy.addr, Policy(min_profile=HYBRID), srv.pub)
    assert s.state.profile == HYBRID and s.state.kex_components == ["X25519", "ML-KEM-768"]
    s.send(b"hello")
    assert s.recv() == b"hello"


def test_classical_refused_when_min_is_hybrid(rig):
    _, srv, proxy = rig
    with pytest.raises(HandshakeError):
        client_connect(proxy.addr, Policy(min_profile=CLASSICAL), srv.pub, offer=[CLASSICAL])


def test_downgrade_stripping_detected_by_client(rig):
    _, srv, proxy = rig
    srv.policy.min_profile = CLASSICAL  # lenient server
    proxy.mode = DOWNGRADE
    with pytest.raises(HandshakeError) as e:
        client_connect(proxy.addr, Policy(min_profile=HYBRID), srv.pub)
    assert e.value.code == "DOWNGRADE_DETECTED"


def test_wrong_server_key_rejected(rig):
    _, srv, proxy = rig
    with pytest.raises(HandshakeError) as e:
        client_connect(proxy.addr, Policy(min_profile=HYBRID), ServerIdentity().public)
    assert e.value.code == "BAD_SERVER_SIGNATURE"


def test_rollback_token_rules():
    op = Ed25519PrivateKey.generate()
    p = Policy(min_profile=HYBRID, operator_pub=op.public_key())
    good = RollbackToken.issue(op, CLASSICAL, "nrf-1", "r", 30, "n1")
    assert p.apply_rollback(good, "nrf-1")[0] and p.accepts(CLASSICAL)
    assert not p.apply_rollback(good, "nrf-1")[0]  # replay
    assert not Policy(operator_pub=op.public_key()).apply_rollback(
        RollbackToken.issue(Ed25519PrivateKey.generate(), CLASSICAL, "nrf-1", "r", 30, "n2"), "nrf-1")[0]  # forged
    assert not Policy(operator_pub=op.public_key()).apply_rollback(
        RollbackToken.issue(op, CLASSICAL, "other-peer", "r", 30, "n3"), "nrf-1")[0]  # wrong peer
    exp = RollbackToken.issue(op, CLASSICAL, "nrf-1", "r", -1, "n4")
    assert not Policy(operator_pub=op.public_key()).apply_rollback(exp, "nrf-1")[0]  # expired


def test_rollback_expires():
    op = Ed25519PrivateKey.generate()
    p = Policy(min_profile=HYBRID, operator_pub=op.public_key())
    assert p.apply_rollback(RollbackToken.issue(op, CLASSICAL, "x", "r", 0.2, "n"), "x")[0]
    assert p.accepts(CLASSICAL)
    time.sleep(0.3)
    assert not p.accepts(CLASSICAL)  # automatically back to the strict minimum


def test_audit_chain_detects_tampering():
    a = AuditLog()
    for i in range(5):
        a.log("e", i=i)
    assert AuditLog.verify_chain(a.events)
    a.events[2]["i"] = 99
    assert not AuditLog.verify_chain(a.events)


def test_full_demo_passes(tmp_path):
    from migration.demo import run
    R = run(tmp_path)
    assert R["all_passed"], {k: v.get("summary") for k, v in R["scenarios"].items() if not v.get("passed")}


@pytest.mark.skipif(not HAS_MLDSA, reason="needs liboqs ML-DSA-65")
def test_hybrid_auth_requires_both_signatures(rig):
    _, srv, proxy = rig
    s = client_connect(proxy.addr, Policy(min_profile=HYBRID), srv.pub)
    assert s.state.auth == "Ed25519+ML-DSA-65"
    s.close()
    # attacker keeps the real Ed25519 key but substitutes their own ML-DSA key -> must fail
    mixed = ServerPublic(srv.pub.ed, ServerIdentity().public.mldsa_pk)
    with pytest.raises(HandshakeError) as e:
        client_connect(proxy.addr, Policy(min_profile=HYBRID), mixed)
    assert e.value.code == "BAD_SERVER_SIGNATURE"


def test_crypto_trust_gate_and_transient_tolerance():
    from migration.crypto_trust import CryptoTrust, Selector
    ct = CryptoTrust()
    for n in ("A", "B"):
        ct.observe(n, True)
    ct.observe("A", False, "DOWNGRADE_DETECTED")
    assert not ct.verified["A"] and ct.trust("A") < ct.trust("B")
    ct.observe("B", False, "TIMEOUT")  # benign transient must not revoke verification
    assert ct.verified["B"]
    sel = Selector(["A", "B"], "raksha")
    tel = {"A": {"lat": 30, "pdr": 1.0}, "B": {"lat": 50, "pdr": 1.0}}
    assert sel.decide(tel, {"A": 1.0, "B": 1.0}, ct) == "B"  # fastest node is not verified -> avoided
    assert Selector(["A", "B"], "latency").decide(tel, {"A": 1.0, "B": 1.0}, ct) == "A"
