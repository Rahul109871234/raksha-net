"""Real TLS 1.3 transport tests (Python >= 3.15 on OpenSSL >= 3.5, PKI from pki/make_pki.py)."""
import socket
import ssl
from pathlib import Path

import pytest

PKI = Path(__file__).resolve().parents[1] / "pki" / "out"
pytestmark = pytest.mark.skipif(
    not hasattr(ssl.SSLContext, "set_groups") or not (PKI / "nrf.chain.pem").exists(),
    reason="needs Python>=3.15/OpenSSL>=3.5 and pki/out (python pki/make_pki.py)")

if hasattr(ssl.SSLContext, "set_groups"):
    from migration.link import HandshakeError
    from migration.policy import CLASSICAL, HYBRID, Policy
    from migration.proxy import DOWNGRADE
    from migration.tls_link import TlsFaultProxy, TlsLinkServer, make_trust, tls_client_connect, tls_wire_evidence


@pytest.fixture
def rig():
    srv = TlsLinkServer(Policy(min_profile=HYBRID), PKI)
    px = TlsFaultProxy(srv.addr)
    yield srv, px
    px.stop(); srv.stop()


def test_hybrid_negotiated_and_seen_on_wire(rig):
    srv, px = rig
    s = tls_client_connect(px.addr, Policy(min_profile=HYBRID), srv.pub)
    assert s.state.profile == HYBRID and "mldsa65" in s.state.auth
    s.send(b"ping"); assert s.recv() == b"ping"
    w = tls_wire_evidence(px.capture, px._conn_id)
    assert w["hybrid_on_wire"] and w["selected_group"] == "X25519MLKEM768"
    s.close()


def test_classical_only_client_refused(rig):
    srv, px = rig
    with pytest.raises(HandshakeError) as e:
        tls_client_connect(px.addr, Policy(min_profile=CLASSICAL), srv.pub, offer=[CLASSICAL])
    assert e.value.code == "PEER_REJECTED"


def test_downgrade_stripping_breaks_transcript(rig):
    srv, px = rig
    srv.policy.min_profile = CLASSICAL  # lenient server: TLS 1.3 transcript must still catch it
    px.mode = DOWNGRADE
    with pytest.raises(HandshakeError) as e:
        tls_client_connect(px.addr, Policy(min_profile=HYBRID), srv.pub)
    assert e.value.code == "TRANSCRIPT_MISMATCH"


def test_revoked_server_certificate_rejected():
    srv = TlsLinkServer(Policy(min_profile=HYBRID), PKI, name="nrf-revoked")
    try:
        with pytest.raises(HandshakeError) as e:
            tls_client_connect(srv.addr, Policy(min_profile=HYBRID), make_trust(PKI))
        assert e.value.code == "BAD_SERVER_CERT" and "revoked" in e.value.detail
    finally:
        srv.stop()


def test_client_without_certificate_rejected(rig):
    srv, _ = rig
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.set_groups("X25519MLKEM768")
    ctx.load_verify_locations(cafile=str(PKI / "root.crt"))
    raw = socket.create_connection(srv.addr, timeout=2)
    with pytest.raises((ssl.SSLError, ConnectionError, OSError)):
        s = ctx.wrap_socket(raw, server_hostname="nrf.5gc.mnc001.mcc001.3gppnetwork.org")
        s.sendall(b"\x00\x00\x00\x01x")
        s.recv(10)  # TLS 1.3: server's cert-required alert arrives after the client's Finished


def test_full_tls_demo_passes(tmp_path):
    from migration.demo import run
    R = run(tmp_path, "tls", PKI)
    assert R["all_passed"], {k: v.get("summary") for k, v in R["scenarios"].items() if not v.get("passed")}
