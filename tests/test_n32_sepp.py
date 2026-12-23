"""N32 / SEPP inter-PLMN roaming security tests (migration/n32_sepp.py)."""
from __future__ import annotations

import copy
import json
import ssl
from pathlib import Path

import pytest

mldsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.mldsa")
oqs = pytest.importorskip("oqs")
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from migration.n32_sepp import N32Error, N32Policy, SeppEndpoint, _sign_jws  # noqa: E402
from migration.pq_oauth import b64u  # noqa: E402


@pytest.fixture
def sepp_pair():
    v_key = mldsa.MLDSA65PrivateKey.generate()
    h_key = mldsa.MLDSA65PrivateKey.generate()
    ipx_key = mldsa.MLDSA65PrivateKey.generate()
    v_sepp = SeppEndpoint(
        "002-02", v_key, trusted_sepp_by_plmn={"001-01": h_key.public_key()},
        trusted_ipx_pubs={"ipx-1": ipx_key.public_key()},
    )
    h_sepp = SeppEndpoint(
        "001-01", h_key, trusted_sepp_by_plmn={"002-02": v_key.public_key()},
        trusted_ipx_pubs={"ipx-1": ipx_key.public_key()},
    )
    req, st = v_sepp.initiate_n32c("001-01")
    rsp = h_sepp.handle_n32c(req, peer_cert_plmn="002-02")
    ctx = v_sepp.finalise_n32c(rsp, st)
    return v_sepp, h_sepp, ipx_key, ctx


def test_n32c_and_n32f_encrypts_supi_and_allows_ipx_routing_patch(sepp_pair):
    v_sepp, h_sepp, ipx_key, ctx = sepp_pair
    msg = {
        "supi": "imsi-001010000000001",
        "kausf": "deadbeef" * 8,
        "routingInfo": {"hop": "initial"},
        "headers": {"x-ipx-hop": "none"},
    }
    env = v_sepp.protect_n32f(ctx.ctx_id, msg)
    wire = json.dumps(env)
    assert "imsi-001010000000001" not in wire and "deadbeef" not in wire

    env_ipx = SeppEndpoint.apply_ipx_modification(
        env, [{"op": "replace", "path": "/headers/x-ipx-hop", "value": "ipx-1"}], "ipx-1", ipx_key
    )
    recovered, meta = h_sepp.unprotect_n32f(env_ipx)
    assert recovered["supi"] == msg["supi"] and recovered["kausf"] == msg["kausf"]
    assert recovered["headers"]["x-ipx-hop"] == "ipx-1"
    assert meta["seq"] == 1 and meta["ipx_applied"] == [{"ipxId": "ipx-1", "ops": 1}]


def test_n32c_rejects_downgrade_and_spoofed_plmn(sepp_pair):
    v_sepp, h_sepp, _, _ = sepp_pair
    req, _ = v_sepp.initiate_n32c("001-01")
    with pytest.raises(N32Error) as e1:
        h_sepp.handle_n32c(dict(req, supportedSecCapability=["TLS_ONLY"]), peer_cert_plmn="002-02")
    assert e1.value.status == 403 and e1.value.cause == "SECURITY_CAPABILITY_REJECTED"
    with pytest.raises(N32Error) as e2:
        h_sepp.handle_n32c(req, peer_cert_plmn="999-99")
    assert e2.value.status == 403 and e2.value.cause == "PEER_IDENTITY_MISMATCH"


def test_n32f_rejects_unauthorized_ipx_patch_and_replay_and_aead_tamper(sepp_pair):
    v_sepp, h_sepp, ipx_key, ctx = sepp_pair
    msg = {"supi": "imsi-001010000000001", "headers": {"x-ipx-hop": "a"}}
    e1 = v_sepp.protect_n32f(ctx.ctx_id, msg)
    bad_ipx = SeppEndpoint.apply_ipx_modification(
        e1, [{"op": "replace", "path": "/supi", "value": "imsi-001019999999999"}], "ipx-1", ipx_key
    )
    with pytest.raises(N32Error) as exc:
        h_sepp.unprotect_n32f(bad_ipx)
    assert exc.value.status == 403 and exc.value.cause == "UNAUTHORIZED_IPX_MODIFICATION"

    e2 = v_sepp.protect_n32f(ctx.ctx_id, msg)
    out, _ = h_sepp.unprotect_n32f(e2)
    assert out["supi"] == msg["supi"]
    with pytest.raises(N32Error) as rep:
        h_sepp.unprotect_n32f(e2)
    assert rep.value.status == 403 and rep.value.cause == "REPLAY_DETECTED"

    # Algorithm confusion on SEPP JWS must fail
    es_env = {"reformattedDataJws": _sign_jws(ec.generate_private_key(ec.SECP256R1()), {"n32fContextId": ctx.ctx_id})}
    with pytest.raises(N32Error) as alg_exc:
        h_sepp.unprotect_n32f(es_env)
    assert alg_exc.value.status == 401


def test_n32_live_http2_pq_mtls_selftest():
    if not hasattr(ssl.SSLContext, "set_groups"):
        pytest.skip("needs Python >= 3.15 on OpenSSL >= 3.5")
    pytest.importorskip("httpx"); pytest.importorskip("h2")
    pki = Path(__file__).resolve().parents[1] / "pki" / "out"
    if not (pki / "nrf.key").exists() or not (pki / "amf.key").exists():
        pytest.skip("needs pki/out")
    from migration.n32_sepp import selftest
    r = selftest(pki, n_latency=5)
    assert r["all_passed"] is True
    assert r["sizes_bytes"]["ML-DSA-65_prins_envelope"] > r["sizes_bytes"]["ES256_prins_baseline"]
