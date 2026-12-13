"""RAKSHA Crypto-Assurance Function: verdicts, authorisation, SSRF resistance, multi-endpoint probing (offline;
NRF and probe are stubbed)."""
import ssl

import pytest

if not hasattr(ssl.SSLContext, "set_groups"):
    pytest.skip("needs Python >= 3.15 on OpenSSL >= 3.5", allow_module_level=True)
pytest.importorskip("httpx")
pytest.importorskip("h2")

from pathlib import Path  # noqa: E402

import raksha_nf.caf as caf  # noqa: E402

PKI = Path(__file__).resolve().parents[1] / "pki" / "out"
pytestmark = pytest.mark.skipif(not (PKI / "raksha.chain.pem").exists(), reason="needs pki/out with raksha cert")
DOM = "5gc.mnc001.mcc001.3gppnetwork.org"
NID = "b1b1b1b1-0000-4000-8000-000000000001"
PROF = {"nfType": "BSF", "nfInstanceId": NID, "fqdn": f"bsf.{DOM}", "ipv4Addresses": ["127.0.0.15"]}


@pytest.fixture
def cafx(monkeypatch):
    c = caf.CryptoAssuranceFunction(PKI, f"https://nrf.{DOM}:7777", f"raksha.{DOM}", "127.0.0.30", 7777,
                                    "X25519MLKEM768", ["AMF"], None, "NWDAF")
    monkeypatch.setattr(c, "fetch_profile", lambda nid: dict(PROF, nfInstanceId=nid) if nid == NID else None)
    return c


def cert_of(name):
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    return x509.load_pem_x509_certificate((PKI / f"{name}.crt").read_bytes()).public_bytes(serialization.Encoding.DER)


@pytest.mark.parametrize("probe,verdict", [
    ({"accepted_groups": ["X25519MLKEM768"], "tls12_accepted": False, "complete": True, "identity_verified": True}, "compliant"),
    ({"accepted_groups": ["X25519MLKEM768", "X25519"], "tls12_accepted": False, "complete": True}, "violation:accepts-off-policy-groups"),
    ({"accepted_groups": ["X25519MLKEM768"], "tls12_accepted": True, "complete": True}, "violation:tls1.2"),
    ({"accepted_groups": [], "cleartext_http2": True}, "violation:cleartext"),
    ({"accepted_groups": [], "complete": False}, "unreachable"),
    # bug-hunt #2: a probe that timed out on some groups must never come back "compliant"
    ({"accepted_groups": ["X25519MLKEM768"], "tls12_accepted": False, "complete": False,
      "indeterminate_groups": ["X25519"]}, "indeterminate"),
    # bug-hunt #9: accepted group + failed identity is a violation, not "unreachable"
    ({"accepted_groups": ["X25519MLKEM768"], "tls12_accepted": False, "complete": True, "identity_verified": False},
     "violation:certificate"),
])
def test_verdicts(cafx, monkeypatch, probe, verdict):
    monkeypatch.setattr(caf, "probe_sbi", lambda *a, **k: probe)
    cafx.assess(NID, "test")
    assert cafx.state[NID]["verdict"] == verdict


def test_worst_endpoint_wins(cafx, monkeypatch):
    prof = dict(PROF, nfServices=[{"ipEndPoints": [{"ipv4Address": "127.0.0.15", "port": 7777}]},
                                  {"ipEndPoints": [{"ipv4Address": "127.0.0.16", "port": 7778}]}])
    monkeypatch.setattr(cafx, "fetch_profile", lambda nid: prof)
    good = {"accepted_groups": ["X25519MLKEM768"], "tls12_accepted": False, "complete": True}
    bad = dict(good, accepted_groups=["X25519MLKEM768", "X25519"])
    monkeypatch.setattr(caf, "probe_sbi", lambda ip, *a, **k: bad if ip == "127.0.0.16" else good)
    cafx.assess(NID, "test")
    assert len(cafx.state[NID]["endpoints"]) == 2 and cafx.state[NID]["verdict"] == "violation:accepts-off-policy-groups"


def notify(cafx, who, event="NF_REGISTERED", nid=NID):
    body = ('{"event":"%s","nfInstanceUri":"https://nrf/nnrf-nfm/v1/nf-instances/%s",'
            '"nfProfile":{"nfType":"AMF","ipv4Addresses":["10.0.0.99"],"nfInstanceId":"%s"}}' % (event, nid, nid)).encode()
    return cafx.handler({":method": "POST", ":path": "/nraksha-cas/v1/nf-status-notify"}, body, cert_of(who))[0]


def test_only_nrf_may_notify(cafx, monkeypatch):
    calls = []
    monkeypatch.setattr(cafx, "schedule", lambda nid, src: calls.append(nid))
    assert notify(cafx, "gnb") == 403 and notify(cafx, "amf") == 403 and calls == []
    assert notify(cafx, "nrf") == 204 and calls == [NID]


def test_notification_body_is_not_trusted_for_targets(cafx, monkeypatch):
    """SSRF: the CAF probes what the NRF says the NF is, never addresses from the notification body."""
    seen = []
    monkeypatch.setattr(caf, "probe_sbi", lambda ip, *a, **k: seen.append(ip) or {"accepted_groups": []})
    assert notify(cafx, "nrf") == 204
    cafx.pool.shutdown(wait=True)
    assert seen == ["127.0.0.15"] and "10.0.0.99" not in seen


def test_unknown_nf_is_not_probed(cafx, monkeypatch):
    seen = []
    monkeypatch.setattr(caf, "probe_sbi", lambda ip, *a, **k: seen.append(ip) or {"accepted_groups": []})
    cafx.assess("ffffffff-0000-4000-8000-000000000000", "notify")     # NRF does not know it
    assert seen == [] and "ffffffff-0000-4000-8000-000000000000" not in cafx.state


def test_read_api_needs_oam_identity(cafx):
    req = {":method": "GET", ":path": "/nraksha-cas/v1/crypto-state"}
    assert cafx.handler(req, b"", cert_of("amf"))[0] == 403
    assert cafx.handler(req, b"", cert_of("controller"))[0] == 200


def test_malformed_and_coalesced(cafx, monkeypatch):
    calls = []
    monkeypatch.setattr(cafx.pool, "submit", lambda fn, *a: calls.append(a))
    st = cafx.handler({":method": "POST", ":path": "/nraksha-cas/v1/nf-status-notify"}, b"[1,2", cert_of("nrf"))[0]
    assert st == 400
    for _ in range(50):
        cafx.schedule(NID, "burst")
    cafx.schedule("not-a-uuid", "x")
    assert len(calls) == 1       # one probe in flight per NF; junk ids ignored


def test_profile_uses_3gpp_type_and_no_custom_service(cafx):
    p = cafx.profile()
    assert p["nfType"] == "NWDAF" and "nfServices" not in p
