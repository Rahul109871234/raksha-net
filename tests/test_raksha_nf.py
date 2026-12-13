"""RAKSHA Crypto-Assurance Function: verdict logic and NRF profile shape (offline; probe is stubbed)."""
import ssl

import pytest

if not hasattr(ssl.SSLContext, "set_groups"):
    pytest.skip("needs Python >= 3.15 on OpenSSL >= 3.5", allow_module_level=True)
httpx = pytest.importorskip("httpx")
pytest.importorskip("h2")

from pathlib import Path  # noqa: E402

import raksha_nf.caf as caf  # noqa: E402

PKI = Path(__file__).resolve().parents[1] / "pki" / "out"
pytestmark = pytest.mark.skipif(not (PKI / "raksha.chain.pem").exists(), reason="needs pki/out with raksha cert")


@pytest.fixture
def cafx():
    return caf.CryptoAssuranceFunction(PKI, "https://nrf.x:7777", "raksha.x", "127.0.0.30", 7777, "X25519MLKEM768",
                                       ["AMF"], None, "NWDAF")


PROF = {"nfType": "BSF", "nfInstanceId": "b1", "fqdn": "bsf.x", "ipv4Addresses": ["127.0.0.15"]}


@pytest.mark.parametrize("probe,verdict", [
    ({"accepted_groups": ["X25519MLKEM768"], "tls12_accepted": False}, "compliant"),
    ({"accepted_groups": ["X25519MLKEM768", "X25519"], "tls12_accepted": False}, "violation:accepts-off-policy-groups"),
    ({"accepted_groups": ["X25519MLKEM768"], "tls12_accepted": True}, "violation:tls1.2"),
    ({"accepted_groups": [], "cleartext_http2": True}, "violation:cleartext"),
    ({"accepted_groups": []}, "unreachable"),
])
def test_verdicts(cafx, monkeypatch, probe, verdict):
    monkeypatch.setattr(caf, "probe_sbi", lambda *a, **k: probe)
    cafx.assess(PROF, "test")
    assert cafx.state["b1"]["verdict"] == verdict
    if verdict.startswith("violation"):
        assert any(e["kind"] == "policy_violation" for e in cafx.audit.events)


def test_profile_uses_3gpp_type_and_no_custom_service(cafx):
    p = cafx.profile()
    assert p["nfType"] == "NWDAF" and "nfServices" not in p and p["fqdn"] == "raksha.x"


def test_notification_endpoint_marks_deregistration(cafx, monkeypatch):
    monkeypatch.setattr(caf, "probe_sbi", lambda *a, **k: {"accepted_groups": ["X25519MLKEM768"]})
    cafx.assess(PROF, "test")
    st, _, _ = cafx.handler({":method": "POST", ":path": "/nraksha-cas/v1/nf-status-notify"},
                            b'{"event":"NF_DEREGISTERED","nfInstanceUri":"https://nrf/nnrf-nfm/v1/nf-instances/b1"}', b"")
    assert st == 204 and cafx.state["b1"]["verdict"] == "deregistered"
