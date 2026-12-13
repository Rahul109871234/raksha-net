"""Cryptographic policy: profiles, minimum acceptable profile, authenticated rollback."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# Ordered weakest -> strongest. Rank is what "downgrade" means.
CLASSICAL = "CLASSICAL_X25519"
HYBRID = "HYBRID_X25519_MLKEM768"
RANK = {CLASSICAL: 1, HYBRID: 2}


@dataclass
class RollbackToken:
    """Operator-signed, time-limited permission to run below the normal minimum profile."""

    target: str
    peer: str
    reason: str
    expires_at: float
    nonce: str
    signature: bytes = b""

    def body(self) -> bytes:
        return json.dumps(
            {"target": self.target, "peer": self.peer, "reason": self.reason,
             "expires_at": self.expires_at, "nonce": self.nonce}, sort_keys=True).encode()

    @classmethod
    def issue(cls, operator_key: Ed25519PrivateKey, target: str, peer: str, reason: str,
              ttl_s: float, nonce: str) -> "RollbackToken":
        t = cls(target, peer, reason, time.time() + ttl_s, nonce)
        t.signature = operator_key.sign(t.body())
        return t


@dataclass
class Policy:
    min_profile: str = HYBRID
    operator_pub: Optional[Ed25519PublicKey] = None
    _rollback: Optional[RollbackToken] = field(default=None, repr=False)
    _used_nonces: set = field(default_factory=set, repr=False)

    def effective_min(self) -> str:
        if self._rollback and time.time() < self._rollback.expires_at:
            return self._rollback.target
        self._rollback = None
        return self.min_profile

    def accepts(self, profile: str) -> bool:
        return RANK[profile] >= RANK[self.effective_min()]

    def apply_rollback(self, tok: RollbackToken, peer: str) -> tuple[bool, str]:
        """Verify an operator rollback token. Returns (ok, reason)."""
        if self.operator_pub is None:
            return False, "no operator key configured"
        try:
            self.operator_pub.verify(tok.signature, tok.body())
        except InvalidSignature:
            return False, "bad signature"
        if time.time() >= tok.expires_at:
            return False, "token expired"
        if tok.peer != peer:
            return False, "token bound to a different peer"
        if tok.nonce in self._used_nonces:
            return False, "token replayed"
        self._used_nonces.add(tok.nonce)
        self._rollback = tok
        return True, "accepted"

    def clear_rollback(self) -> None:
        self._rollback = None
