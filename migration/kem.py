"""KEM backend for the migration demonstrator.

Default: real NIST ML-KEM-768 through liboqs (same backend as controller/crypto_agility.py).

A SIMULATED backend exists ONLY so the protocol logic can be unit-tested on machines
without liboqs (e.g. CI sandboxes). It has ML-KEM-768 wire sizes but provides NO post-quantum
security. It is refused unless RAKSHA_ALLOW_SIM_KEM=1 is set, and every evidence report
carries the backend name and a loud banner when it is not the real one.
"""
from __future__ import annotations

import os
from typing import Tuple

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PK_LEN, CT_LEN, SS_LEN = 1184, 1088, 32  # ML-KEM-768 sizes (FIPS 203)


class RealMLKEM768:
    name = "liboqs-ML-KEM-768"
    is_real = True

    def __init__(self) -> None:
        import oqs  # raises ImportError if liboqs is missing

        self._oqs = oqs
        with oqs.KeyEncapsulation("ML-KEM-768"):
            pass

    def keygen(self) -> Tuple[bytes, object]:
        kem = self._oqs.KeyEncapsulation("ML-KEM-768")
        return kem.generate_keypair(), kem

    def encaps(self, pk: bytes) -> Tuple[bytes, bytes]:
        with self._oqs.KeyEncapsulation("ML-KEM-768") as k:
            ct, ss = k.encap_secret(pk)
        return ct, ss

    def decaps(self, handle: object, ct: bytes) -> bytes:
        return handle.decap_secret(ct)


class SimulatedKEM:
    """NOT POST-QUANTUM. Test-only stand-in with ML-KEM-768 message sizes."""

    name = "SIMULATED-NOT-PQC"
    is_real = False

    @staticmethod
    def _pad(b: bytes, n: int) -> bytes:
        return b + os.urandom(n - len(b))

    def keygen(self):
        sk = X25519PrivateKey.generate()
        return self._pad(sk.public_key().public_bytes_raw(), PK_LEN), sk

    def encaps(self, pk: bytes):
        eph = X25519PrivateKey.generate()
        ss_raw = eph.exchange(X25519PublicKey.from_public_bytes(pk[:32]))
        ss = HKDF(SHA256(), SS_LEN, None, b"sim-kem").derive(ss_raw)
        return self._pad(eph.public_key().public_bytes_raw(), CT_LEN), ss

    def decaps(self, handle, ct: bytes) -> bytes:
        ss_raw = handle.exchange(X25519PublicKey.from_public_bytes(ct[:32]))
        return HKDF(SHA256(), SS_LEN, None, b"sim-kem").derive(ss_raw)


def get_kem():
    try:
        return RealMLKEM768()
    except Exception as exc:  # noqa: BLE001
        if os.environ.get("RAKSHA_ALLOW_SIM_KEM") == "1":
            return SimulatedKEM()
        raise RuntimeError(
            "liboqs (ML-KEM-768) not available. Run scripts/install_liboqs.sh (Linux/WSL2). "
            "For protocol unit tests only, set RAKSHA_ALLOW_SIM_KEM=1 (provides NO PQC security)."
        ) from exc
