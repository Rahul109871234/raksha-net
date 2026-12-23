from __future__ import annotations

import json
import pathlib
import time
import uuid
from typing import List

from common.interfaces import SecState, SecurityEvent
from controller import crypto_agility as ca

try:
    import oqs
except ImportError as exc:
    raise RuntimeError(
        "Real liboqs (oqs) is required; MOCK cryptographic fallback is disabled. "
        "Run in WSL2/Linux after executing scripts/install_liboqs.sh."
    ) from exc

_KEM_ALG = "ML-KEM-768"
_SIG_ALG: str | None = None
for _sig_candidate in ("ML-DSA-65", "Dilithium3"):
    try:
        with oqs.Signature(_sig_candidate):
            _SIG_ALG = _sig_candidate
        break
    except Exception:
        pass
BACKEND = f"liboqs-{_KEM_ALG}"

from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_RUNS_DIR = pathlib.Path("runs")


def _hkdf(ikm: bytes, info: bytes = b"raksha-net-session") -> bytes:
    kdf = HKDF(algorithm=SHA256(), length=32, salt=None, info=info)
    return kdf.derive(ikm)


def _sign(payload: bytes) -> bytes | None:
    if oqs is None or _SIG_ALG is None:
        return None
    with oqs.Signature(_SIG_ALG) as signer:
        pk = signer.generate_keypair()
        sig = signer.sign(payload)
        with oqs.Signature(_SIG_ALG) as verifier:
            verifier.verify(payload, sig, pk)
    return sig


def encrypt_message(
    key: bytes, plaintext: bytes, aad: bytes = b"", aead: str = "AES-256-GCM"
) -> bytes:
    return ca.aead_encrypt(aead, key, plaintext, aad)


def decrypt_message(
    key: bytes, payload: bytes, aad: bytes = b"", aead: str = "AES-256-GCM"
) -> bytes:
    return ca.aead_decrypt(aead, key, payload, aad)


class SecurityEngine:
    """Manages active PQC/hybrid cryptographic state, LEACH master rotation, and anti-replay sessions."""

    def __init__(self, rekey_interval_s: float = 0.0, allow_classical: bool = False, log_to_file: bool = True):
        self.state = SecState.NORMAL
        self.events: List[SecurityEvent] = []
        self.isolated: List[str] = []
        self._rekeyed_vias: set[str] = set()
        self.rekey_interval_s = rekey_interval_s
        self.allow_classical = allow_classical
        self.log_to_file = log_to_file
        self._last_rekey_wall: float = time.time()
        self._last_rekey_t_ms: int = 0
        self._session_id: str = str(uuid.uuid4())[:8]
        self._last_bw: float = 0.0
        self.suite: ca.Suite = ca.PQC_AES
        self.session_key, _, _ = ca.handshake(self.suite, b"initial")
        self.session_counter: int = 0
        self._recv_counter: int = 0
        self.session_master: str = "GW"
        self._leach_round: int = 0
        self.candidate_masters: List[str] = ["GW", "LEO1", "LEO2"]
        if self.log_to_file:
            _RUNS_DIR.mkdir(exist_ok=True)
            self._events_path = _RUNS_DIR / "events.jsonl"
        else:
            self._events_path = None

    def _log(
        self, t_ms: int, state: SecState, detail: str, rekey_ms: float = 0.0
    ) -> SecurityEvent:
        self.state = state
        e = SecurityEvent(
            t_ms=t_ms,
            state=state,
            detail=detail,
            backend=BACKEND,
            rekey_ms=rekey_ms,
            isolated_nodes=list(self.isolated),
            suite=self.suite.name,
            bw_mbps=round(self._last_bw, 2),
        )
        self.events.append(e)
        if self._events_path is None:
            return e
        try:
            with self._events_path.open("a") as f:
                f.write(
                    json.dumps(
                        {
                            "t_ms": t_ms,
                            "state": state.value,
                            "detail": detail,
                            "backend": BACKEND,
                            "rekey_ms": rekey_ms,
                            "session_id": self._session_id,
                            "isolated": list(self.isolated),
                            "suite": self.suite.name,
                            "kex": self.suite.kex,
                            "aead": self.suite.aead,
                            "bw_mbps": round(self._last_bw, 2),
                        }
                    )
                    + "\n"
                )
        except OSError:
            pass
        return e

    def _do_rekey(
        self, t_ms: int, reason: str, bw_mbps: float | None = None, threat: bool = False
    ) -> float:
        self._last_bw = bw_mbps if bw_mbps is not None else 0.0
        self.suite = ca.select_suite(bw_mbps, threat, self.allow_classical)
        tx = ca.transmit_ms(self.suite, bw_mbps)
        tx_note = f", est. tx {tx:.2f} ms" if tx is not None else ""
        self._log(
            t_ms,
            SecState.REKEY,
            f"Rekey required: {reason} | suite={self.suite.name} "
            f"({self.suite.kex}+{self.suite.aead}, {self.suite.handshake_bytes} B{tx_note})",
        )
        key, wall_ms, real = ca.handshake(self.suite, reason.encode())
        self.session_key = key
        self._session_id = str(uuid.uuid4())[:8]
        self.session_counter = 0
        self._recv_counter = 0
        self._last_rekey_wall = time.time()
        self._last_rekey_t_ms = t_ms
        return wall_ms if real else 0.0

    def on_threat(
        self,
        t_ms: int,
        link_id: str,
        anomaly: float,
        via: str = "",
        bw_mbps: float | None = None,
    ) -> SecurityEvent:
        self._log(t_ms, SecState.THREAT_DETECTED, f"{link_id} anomaly={anomaly:.3f}")
        if link_id not in self.isolated:
            self.isolated.append(link_id)
        key = via if via else link_id
        if key in self._rekeyed_vias:
            return self._log(
                t_ms,
                SecState.THREAT_DETECTED,
                f"{link_id} isolated (re-key already done for {key})",
            )
        self._rekeyed_vias.add(key)
        wall_ms = self._do_rekey(
            t_ms, f"{link_id} isolation", bw_mbps=bw_mbps, threat=True
        )
        return self._log(
            t_ms,
            SecState.PQC_SESSION,
            f"new session, {link_id} isolated | backend={BACKEND} | suite={self.suite.name}",
            rekey_ms=wall_ms,
        )

    def on_recovery(
        self, t_ms: int, link_id: str, via: str = "", bw_mbps: float | None = None
    ) -> SecurityEvent:
        if link_id not in self.isolated:
            return self._log(
                t_ms, SecState.NORMAL, f"{link_id} recovery (was not isolated)"
            )
        self.isolated.remove(link_id)
        key = via if via else link_id
        self._rekeyed_vias.discard(key)
        wall_ms = self._do_rekey(
            t_ms, f"{link_id} re-authentication", bw_mbps=bw_mbps, threat=False
        )
        return self._log(
            t_ms,
            SecState.PQC_SESSION,
            f"{link_id} un-isolated; re-auth done | suite={self.suite.name}",
            rekey_ms=wall_ms,
        )

    def periodic_rekey_if_due(
        self, t_ms: int, bw_mbps: float | None = None
    ) -> SecurityEvent | None:
        if self.rekey_interval_s <= 0:
            return None
        sim_due = (
            t_ms > self._last_rekey_t_ms
            and (t_ms - self._last_rekey_t_ms) >= self.rekey_interval_s * 1000.0
        )
        wall_due = (time.time() - self._last_rekey_wall) >= self.rekey_interval_s
        if sim_due or (t_ms == 0 and wall_due):
            wall_ms = self._do_rekey(
                t_ms, "periodic", bw_mbps=bw_mbps, threat=bool(self.isolated)
            )
            return self._log(
                t_ms,
                SecState.PQC_SESSION,
                f"periodic re-key | suite={self.suite.name}",
                rekey_ms=wall_ms,
            )
        return None

    def reset_incident(self):
        self._rekeyed_vias.clear()

    def send_message(self, plaintext: bytes) -> dict:
        if not plaintext:
            return {}
        self.session_counter += 1
        aad = f"raksha:{self._session_id}:{self.session_counter}".encode()
        ct = ca.aead_encrypt(self.suite.aead, self.session_key, plaintext, aad)
        return {
            "session_id": self._session_id,
            "counter": self.session_counter,
            "suite": self.suite.name,
            "ciphertext_hex": ct.hex(),
            "aad": aad.decode(),
        }

    def receive_message(self, payload: dict) -> bytes:
        sid = payload.get("session_id", "")
        if sid != self._session_id:
            raise ValueError(f"Message from stale/isolated session {sid!r}")
        counter = payload.get("counter")
        if not isinstance(counter, int) or counter <= self._recv_counter:
            raise ValueError(
                f"Replay/out-of-order rejection: counter={counter} <= last_seen={self._recv_counter}"
            )
        aad = payload.get("aad", "").encode()
        ct = bytes.fromhex(payload["ciphertext_hex"])
        pt = ca.aead_decrypt(self.suite.aead, self.session_key, ct, aad)
        self._recv_counter = counter
        return pt

    def get_leach_threshold(
        self, p: float = 0.333, round_num: int | None = None
    ) -> float:
        """
        Classic LEACH cluster-head election threshold formula:
        T(n) = p / (1 - p * (r mod (1/p)))
        """
        r = self._leach_round if round_num is None else int(round_num)
        period = int(round(1.0 / p)) if p > 0 else 1
        denom = 1.0 - p * (r % period)
        return round(p / denom, 4) if denom > 0 else 1.0

    def elect_session_master(
        self,
        t_ms: int,
        round_num: int | None = None,
        energy_levels: dict[str, float] | None = None,
        trust_levels: dict[str, float] | None = None,
        mode: str = "energy_trust",
    ) -> tuple[str, bool]:
        """
        LEACH-inspired Cluster Head / Crypto Session Master election.
        Rotates key custody to prevent Gateway from being a single point of failure (SPOF).
        Excludes isolated/compromised nodes.
        """
        if round_num is not None:
            self._leach_round = round_num
        else:
            self._leach_round += 1

        eligible = [c for c in self.candidate_masters if c not in self.isolated]
        if not eligible:
            eligible = ["GW"]

        old_master = self.session_master

        if mode == "energy_trust" and (energy_levels or trust_levels):
            e_map = energy_levels or {}
            t_map = trust_levels or {}
            scores = {
                c: e_map.get(c, 1.0) * t_map.get(c, 0.95) for c in eligible
            }
            new_master = max(scores, key=scores.get)
        else:
            idx = self._leach_round % len(eligible)
            new_master = eligible[idx]

        rotated = False
        if new_master != old_master:
            self.session_master = new_master
            wall_ms = self._do_rekey(
                t_ms, f"LEACH CH rotation {old_master}->{new_master}", threat=False
            )
            self._log(
                t_ms,
                SecState.PQC_SESSION,
                f"LEACH master handover: {old_master}->{new_master} | rekey={wall_ms:.2f}ms",
                rekey_ms=wall_ms,
            )
            rotated = True

        return new_master, rotated
