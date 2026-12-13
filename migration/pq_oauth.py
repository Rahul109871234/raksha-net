"""Post-quantum SBI access tokens: TS 29.510 Nnrf_AccessToken claims, JWS signed with ML-DSA-65.

Open5GS 2.8 implements no OAuth 2.0 on SBI. RAKSHA-NET therefore provides:
  * TokenIssuer   the NRF's token service; signs with the NRF's own ML-DSA-65 certified key
  * verify_token  the resource-side check used by the SBI token gate (migration/sbi_token_gate.py)

JOSE alg names follow draft-ietf-cose-dilithium ("ML-DSA-65"). Tokens are sender-constrained to the
client's mTLS certificate (RFC 8705 "cnf": {"x5t#S256": ...}), so a stolen token is useless without the key.
An ES256 issuer is included only as a size and latency baseline.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from typing import Optional

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, mldsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def cert_thumbprint(der: bytes) -> str:
    return b64u(hashlib.sha256(der).digest())


class TokenError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail      # code -> RFC 6750: invalid_token | insufficient_scope


@dataclass
class TokenIssuer:
    key: object                 # MLDSA65PrivateKey or EllipticCurvePrivateKey (baseline)
    issuer_id: str              # NRF NF instance id
    cert_der: bytes = b""
    ttl_s: int = 300

    @property
    def alg(self) -> str:
        return "ML-DSA-65" if isinstance(self.key, mldsa.MLDSA65PrivateKey) else "ES256"

    @classmethod
    def from_files(cls, key_pem: str, cert_pem: str, issuer_id: str, ttl_s: int = 300) -> "TokenIssuer":
        key = serialization.load_pem_private_key(open(key_pem, "rb").read(), None)
        cert = x509.load_pem_x509_certificate(open(cert_pem, "rb").read())
        return cls(key, issuer_id, cert.public_bytes(serialization.Encoding.DER), ttl_s)

    def _sign(self, msg: bytes) -> bytes:
        if self.alg == "ML-DSA-65":
            return self.key.sign(msg)
        r, s = decode_dss_signature(self.key.sign(msg, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")

    def issue(self, sub: str, target_nf_type: str, scope: str, client_cert_der: bytes,
              now: Optional[float] = None, ttl_s: Optional[int] = None) -> str:
        now = int(now if now is not None else time.time())
        hdr = {"alg": self.alg, "typ": "JWT"}
        if self.cert_der:
            hdr["x5t#S256"] = cert_thumbprint(self.cert_der)
        claims = {"iss": self.issuer_id, "sub": sub, "aud": target_nf_type, "scope": scope,
                  "iat": now, "exp": now + (self.ttl_s if ttl_s is None else ttl_s), "jti": str(uuid.uuid4()),
                  "cnf": {"x5t#S256": cert_thumbprint(client_cert_der)}}
        si = f"{b64u(json.dumps(hdr, separators=(',', ':')).encode())}." \
             f"{b64u(json.dumps(claims, separators=(',', ':')).encode())}"
        return f"{si}.{b64u(self._sign(si.encode()))}"


def verify_token(token: str, issuer_public_key, expected_aud: str, required_scope: str,
                 presented_cert_der: bytes, now: Optional[float] = None, leeway_s: int = 5,
                 expected_iss: Optional[str] = None) -> dict:
    """jti is not tracked: tokens are sender-constrained (RFC 8705), so a replay needs the client's private key."""
    try:
        h64, p64, s64 = token.split(".")
        hdr, claims, sig = json.loads(unb64u(h64)), json.loads(unb64u(p64)), unb64u(s64)
        if not isinstance(hdr, dict) or not isinstance(claims, dict):
            raise ValueError("not a JSON object")
        exp, iat = float(claims.get("exp", 0)), float(claims.get("iat", 0))
    except Exception as e:  # noqa: BLE001
        raise TokenError("invalid_token", "malformed") from e
    si = f"{h64}.{p64}".encode()
    alg = hdr.get("alg")
    try:
        if alg == "ML-DSA-65" and isinstance(issuer_public_key, mldsa.MLDSA65PublicKey):
            issuer_public_key.verify(sig, si)
        elif alg == "ES256" and isinstance(issuer_public_key, ec.EllipticCurvePublicKey):
            issuer_public_key.verify(encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
                                     si, ec.ECDSA(hashes.SHA256()))
        else:
            raise TokenError("invalid_token", f"alg {alg} not allowed for this issuer key")  # no alg confusion / "none"
    except InvalidSignature as e:
        raise TokenError("invalid_token", "bad signature") from e
    now = time.time() if now is None else now
    if exp + leeway_s < now:
        raise TokenError("invalid_token", "expired")
    if iat - leeway_s > now:
        raise TokenError("invalid_token", "issued in the future")
    if expected_iss is not None and claims.get("iss") != expected_iss:
        raise TokenError("invalid_token", "unexpected issuer")
    if claims.get("aud") != expected_aud:
        raise TokenError("invalid_token", f"audience {claims.get('aud')} != {expected_aud}")
    if required_scope not in str(claims.get("scope", "")).split():
        raise TokenError("insufficient_scope", f"needs {required_scope}")
    if claims.get("cnf", {}).get("x5t#S256") != cert_thumbprint(presented_cert_der):
        raise TokenError("invalid_token", "token not bound to the presented client certificate")
    return claims


def cert_cn(der: bytes) -> str:
    c = x509.load_der_x509_certificate(der)
    return c.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[0].value
