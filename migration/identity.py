"""Hybrid server identity: Ed25519 + ML-DSA-65 (FIPS 204).

Both signatures must verify (AND-composition), so forging requires breaking both schemes.
If liboqs is unavailable (simulated-KEM dry runs only), the identity is Ed25519-only and
SessionState.auth reports "Ed25519" so the verifier can flag it.
"""
from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

try:
    import oqs  # type: ignore

    with oqs.Signature("ML-DSA-65"):
        pass
    HAS_MLDSA = True
except Exception:  # noqa: BLE001
    oqs = None
    HAS_MLDSA = False

b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
unb64 = lambda s: base64.b64decode(s)  # noqa: E731


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class ServerPublic:
    ed: Ed25519PublicKey
    mldsa_pk: Optional[bytes] = None

    @property
    def scheme(self) -> str:
        return "Ed25519+ML-DSA-65" if self.mldsa_pk else "Ed25519"

    def fingerprint(self) -> str:
        return hashlib.sha256(self.ed.public_bytes_raw() + (self.mldsa_pk or b"")).hexdigest()[:16]

    def verify(self, sig: dict, msg: bytes) -> None:
        try:
            self.ed.verify(unb64(sig["ed"]), msg)
        except Exception as exc:  # noqa: BLE001
            raise AuthError("Ed25519 signature invalid") from exc
        if self.mldsa_pk:
            if "mldsa" not in sig or oqs is None:
                raise AuthError("ML-DSA-65 signature missing")
            with oqs.Signature("ML-DSA-65") as v:
                if not v.verify(msg, unb64(sig["mldsa"]), self.mldsa_pk):
                    raise AuthError("ML-DSA-65 signature invalid")


class ServerIdentity:
    def __init__(self, pq: bool = True) -> None:
        self._ed = Ed25519PrivateKey.generate()
        self._mldsa = None
        mldsa_pk = None
        if pq and HAS_MLDSA:
            self._mldsa = oqs.Signature("ML-DSA-65")
            mldsa_pk = self._mldsa.generate_keypair()
        self.public = ServerPublic(self._ed.public_key(), mldsa_pk)

    def sign(self, msg: bytes) -> dict:
        out = {"ed": b64(self._ed.sign(msg))}
        if self._mldsa is not None:
            out["mldsa"] = b64(self._mldsa.sign(msg))
        return out
