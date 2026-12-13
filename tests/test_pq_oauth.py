"""ML-DSA-65 SBI access tokens (migration/pq_oauth.py): offline unit tests."""
import base64
import json
import time

import pytest

mldsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.mldsa")
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from migration.pq_oauth import TokenError, TokenIssuer, verify_token  # noqa: E402

CERT_A, CERT_B = b"client-cert-A-der", b"client-cert-B-der"


@pytest.fixture(scope="module")
def iss():
    return TokenIssuer(mldsa.MLDSA65PrivateKey.generate(), "nrf-1")


def tok(iss, **kw):
    a = dict(sub="ausf-1", target_nf_type="UDM", scope="nudm-ueau", client_cert_der=CERT_A)
    a.update(kw)
    return iss.issue(**a)


def test_valid(iss):
    c = verify_token(tok(iss), iss.key.public_key(), "UDM", "nudm-ueau", CERT_A)
    assert c["sub"] == "ausf-1" and c["cnf"]["x5t#S256"]
    assert json.loads(base64.urlsafe_b64decode(tok(iss).split(".")[0] + "=="))["alg"] == "ML-DSA-65"


@pytest.mark.parametrize("kw,aud,scope,cert,code", [
    ({}, "AMF", "nudm-ueau", CERT_A, "invalid_token"),                      # audience
    ({}, "UDM", "nudm-sdm", CERT_A, "insufficient_scope"),                   # scope
    ({}, "UDM", "nudm-ueau", CERT_B, "invalid_token"),                       # sender-constrained (RFC 8705)
    ({"now": time.time() - 3600}, "UDM", "nudm-ueau", CERT_A, "invalid_token"),   # expired
])
def test_rejections(iss, kw, aud, scope, cert, code):
    with pytest.raises(TokenError) as e:
        verify_token(tok(iss, **kw), iss.key.public_key(), aud, scope, cert)
    assert e.value.code == code


def test_tamper_and_rogue_and_alg_confusion(iss):
    h, p, s = tok(iss).split(".")
    with pytest.raises(TokenError):
        verify_token(f"{h}.{p[:-2]}AA.{s}", iss.key.public_key(), "UDM", "nudm-ueau", CERT_A)
    rogue = TokenIssuer(mldsa.MLDSA65PrivateKey.generate(), "rogue")
    with pytest.raises(TokenError):
        verify_token(tok(rogue), iss.key.public_key(), "UDM", "nudm-ueau", CERT_A)
    es = TokenIssuer(ec.generate_private_key(ec.SECP256R1()), "es")
    with pytest.raises(TokenError):  # an ES256 token must not verify against an ML-DSA issuer key
        verify_token(tok(es), iss.key.public_key(), "UDM", "nudm-ueau", CERT_A)
    with pytest.raises(TokenError):  # unsigned "none" style token
        verify_token(f"{h}.{p}.", iss.key.public_key(), "UDM", "nudm-ueau", CERT_A)


def test_size_cost_is_visible(iss):
    es = TokenIssuer(ec.generate_private_key(ec.SECP256R1()), "es")
    assert len(tok(iss)) > 10 * len(tok(es))     # ~4.8 KB vs ~0.4 KB: the real PQ cost on SBI headers
