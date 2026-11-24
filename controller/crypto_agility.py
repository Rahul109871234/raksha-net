from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

try:
    import oqs

    _KEM_ALG: Optional[str] = "ML-KEM-768"
    with oqs.KeyEncapsulation(_KEM_ALG):
        pass
except Exception:
    oqs = None
    _KEM_ALG = None

HAS_MLKEM = oqs is not None
AEAD_AES_MIN_MBPS = 30.0
CLASSICAL_MAX_MBPS = 10.0
_X25519_BYTES = 32 + 32
_MLKEM768_BYTES = 1184 + 1088


@dataclass(frozen=True)
class Suite:
    name: str
    kex: str
    aead: str
    handshake_bytes: int

    @property
    def uses_mlkem(self) -> bool:
        return "ML-KEM" in self.kex

    @property
    def hybrid(self) -> bool:
        return "+" in self.kex


CLASSICAL_CHACHA = Suite("CLASSICAL_CHACHA", "X25519", "ChaCha20-Poly1305", _X25519_BYTES)
PQC_CHACHA = Suite("PQC_CHACHA", "ML-KEM-768", "ChaCha20-Poly1305", _MLKEM768_BYTES)
PQC_AES = Suite("PQC_AES", "ML-KEM-768", "AES-256-GCM", _MLKEM768_BYTES)
HYBRID_CHACHA = Suite(
    "HYBRID_CHACHA",
    "X25519+ML-KEM-768",
    "ChaCha20-Poly1305",
    _X25519_BYTES + _MLKEM768_BYTES,
)
HYBRID_AES = Suite(
    "HYBRID_AES",
    "X25519+ML-KEM-768",
    "AES-256-GCM",
    _X25519_BYTES + _MLKEM768_BYTES,
)
SUITES = {
    s.name: s
    for s in (CLASSICAL_CHACHA, PQC_CHACHA, PQC_AES, HYBRID_CHACHA, HYBRID_AES)
}


def select_suite(
    bw_mbps: Optional[float], threat: bool, allow_classical: bool = False
) -> Suite:
    bw = float("inf") if bw_mbps is None else bw_mbps
    low_bw = bw < AEAD_AES_MIN_MBPS
    if threat:
        return HYBRID_CHACHA if low_bw else HYBRID_AES
    if allow_classical and bw < CLASSICAL_MAX_MBPS:
        return CLASSICAL_CHACHA
    return PQC_CHACHA if low_bw else PQC_AES


def transmit_ms(suite: Suite, bw_mbps: Optional[float]) -> Optional[float]:
    if not bw_mbps or bw_mbps <= 0:
        return None
    return suite.handshake_bytes * 8 / (bw_mbps * 1000.0)


@dataclass
class ResponderKeypair:
    """Holds responder X25519 and ML-KEM-768 keypairs for two-party KEX."""

    x25519_priv: X25519PrivateKey
    pqc_secret_key: bytes
    pqc_public_key: bytes
    pqc_instance: Optional[object] = None

    def public_bytes(self, suite: Suite) -> bytes:
        parts = []
        if "X25519" in suite.kex:
            parts.append(self.x25519_priv.public_key().public_bytes_raw())
        if suite.uses_mlkem:
            parts.append(self.pqc_public_key)
        return b"".join(parts)


def generate_responder_keypair(suite: Suite) -> ResponderKeypair:
    """Generates a responder keypair for two-party key exchange."""
    x_priv = X25519PrivateKey.generate()
    if oqs is not None and suite.uses_mlkem:
        kem = oqs.KeyEncapsulation(_KEM_ALG)
        pk = kem.generate_keypair()
        return ResponderKeypair(
            x25519_priv=x_priv,
            pqc_secret_key=kem.export_secret_key(),
            pqc_public_key=pk,
            pqc_instance=kem,
        )
    # Deterministic MOCK KEM structure (only active when liboqs is not installed)
    mock_sk = os.urandom(32)
    mock_pk = hashlib.sha256(b"mock-mlkem-pk|" + mock_sk).digest() + os.urandom(1184 - 32)
    return ResponderKeypair(
        x25519_priv=x_priv, pqc_secret_key=mock_sk, pqc_public_key=mock_pk
    )


def initiate_key_exchange(
    suite: Suite, responder_pub_bytes: bytes, info: bytes = b""
) -> tuple[bytes, bytes, float, bool]:
    """
    Initiator side of two-party KEX.
    Returns (session_key, wire_payload, wall_ms, is_real_pqc).
    """
    t0 = time.perf_counter()
    offset = 0
    ss_parts = []
    wire_parts = []

    if "X25519" in suite.kex:
        peer_x_pub = X25519PublicKey.from_public_bytes(
            responder_pub_bytes[offset : offset + 32]
        )
        offset += 32
        eph_x = X25519PrivateKey.generate()
        ss_parts.append(eph_x.exchange(peer_x_pub))
        wire_parts.append(eph_x.public_key().public_bytes_raw())

    if suite.uses_mlkem:
        peer_pqc_pub = responder_pub_bytes[offset:]
        if oqs is not None:
            with oqs.KeyEncapsulation(_KEM_ALG) as server:
                ct, ss_pqc = server.encap_secret(peer_pqc_pub)
            ss_parts.append(ss_pqc)
            wire_parts.append(ct)
        else:
            # In MOCK fallback mode, bind random secret via pk hash so split peers still agree locally
            eph_seed = os.urandom(32)
            mask = hashlib.sha256(b"mock-mlkem-encap|" + peer_pqc_pub[:32]).digest()
            masked = bytes(a ^ b for a, b in zip(eph_seed, mask))
            ct = masked + os.urandom(1088 - 32)
            ss_parts.append(eph_seed)
            wire_parts.append(ct)

    wall_ms = (time.perf_counter() - t0) * 1000.0
    ikm = b"".join(ss_parts)
    key = HKDF(
        algorithm=SHA256(),
        length=32,
        salt=None,
        info=(suite.name.encode() + b"|" + info)[:64],
    ).derive(ikm)
    real = HAS_MLKEM or not suite.uses_mlkem
    return key, b"".join(wire_parts), wall_ms, real


def finalize_key_exchange(
    suite: Suite, responder_kp: ResponderKeypair, wire_payload: bytes, info: bytes = b""
) -> tuple[bytes, float, bool]:
    """Responder side of two-party KEX. Returns (session_key, wall_ms, is_real_pqc)."""
    t0 = time.perf_counter()
    offset = 0
    ss_parts = []

    if "X25519" in suite.kex:
        eph_x_pub = X25519PublicKey.from_public_bytes(wire_payload[offset : offset + 32])
        offset += 32
        ss_parts.append(responder_kp.x25519_priv.exchange(eph_x_pub))

    if suite.uses_mlkem:
        ct = wire_payload[offset:]
        if oqs is not None and responder_kp.pqc_instance is not None:
            ss_pqc = responder_kp.pqc_instance.decap_secret(ct)
            ss_parts.append(ss_pqc)
        elif oqs is not None:
            with oqs.KeyEncapsulation(_KEM_ALG, responder_kp.pqc_secret_key) as kem:
                ss_parts.append(kem.decap_secret(ct))
        else:
            pk_tag = hashlib.sha256(b"mock-mlkem-pk|" + responder_kp.pqc_secret_key).digest()
            mask = hashlib.sha256(b"mock-mlkem-encap|" + pk_tag).digest()
            ss_pqc = bytes(a ^ b for a, b in zip(ct[:32], mask))
            ss_parts.append(ss_pqc)

    wall_ms = (time.perf_counter() - t0) * 1000.0
    ikm = b"".join(ss_parts)
    key = HKDF(
        algorithm=SHA256(),
        length=32,
        salt=None,
        info=(suite.name.encode() + b"|" + info)[:64],
    ).derive(ikm)
    real = HAS_MLKEM or not suite.uses_mlkem
    return key, wall_ms, real


def _mlkem_exchange() -> bytes:
    if oqs is None:
        return os.urandom(32)
    with oqs.KeyEncapsulation(_KEM_ALG) as client:
        pk = client.generate_keypair()
        with oqs.KeyEncapsulation(_KEM_ALG) as server:
            ct, ss_srv = server.encap_secret(pk)
        ss_cli = client.decap_secret(ct)
    assert ss_cli == ss_srv, "ML-KEM shared secret mismatch!"
    return ss_cli


def _x25519_exchange() -> bytes:
    a, b = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    ss_a = a.exchange(b.public_key())
    ss_b = b.exchange(a.public_key())
    assert ss_a == ss_b, "X25519 shared secret mismatch!"
    return ss_a


def handshake(suite: Suite, info: bytes = b"") -> tuple[bytes, float, bool]:
    """Single-process benchmark wrapper executing key exchange + RFC 9370-style HKDF combiner."""
    t0 = time.perf_counter()
    parts = []
    if "X25519" in suite.kex:
        parts.append(_x25519_exchange())
    if suite.uses_mlkem:
        parts.append(_mlkem_exchange())
    wall_ms = (time.perf_counter() - t0) * 1000.0
    ikm = b"".join(parts)
    key = HKDF(
        algorithm=SHA256(),
        length=32,
        salt=None,
        info=(suite.name.encode() + b"|" + info)[:64],
    ).derive(ikm)
    real = HAS_MLKEM or not suite.uses_mlkem
    return key, wall_ms, real


def _aead(name: str, key: bytes):
    if name == "ChaCha20-Poly1305":
        return ChaCha20Poly1305(key)
    if name == "AES-256-GCM":
        return AESGCM(key)
    raise ValueError(f"unknown AEAD {name!r}")


def aead_encrypt(name: str, key: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
    nonce = os.urandom(12)
    return nonce + _aead(name, key).encrypt(nonce, plaintext, aad)


def aead_decrypt(name: str, key: bytes, payload: bytes, aad: bytes = b"") -> bytes:
    return _aead(name, key).decrypt(payload[:12], payload[12:], aad)
