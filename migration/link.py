"""Protected link protocol for the migration demonstrator (AMF<->NRF style SBI link stand-in).

This is a purpose-built, minimal authenticated key-exchange protocol, NOT TLS and NOT 3GPP
compliant. It exists to exercise the migration / verification / downgrade-rejection /
rollback logic with real X25519 + ML-KEM-768 and real AEAD. Phase 2 swaps the transport for
real TLS 1.3 (X25519MLKEM768) and keeps this controller and verifier.

Handshake (all frames = 4-byte length + JSON):
  C->S hello        {offered[], nc, xc}
  S->C server_hello {chosen, ns, xs, kem_pk?, offer_hash, sig}   sig = Ed25519 AND ML-DSA-65 (hybrid)
  C->S key_share    {ct?, fin_c}
  S->C finished     {fin_s}
The server signature covers hash(hello as the server received it), so an on-path attacker that
edits the client's offer (strip hybrid) is detected by the client: offer_hash != hash(own hello).
Server authentication is hybrid Ed25519 + ML-DSA-65 (both must verify) when liboqs is present.
Known limit: keys are pinned (no X.509/PKI chain yet); client is not authenticated (one-way auth).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import socket
import struct
import threading
from dataclasses import dataclass
from typing import Callable, List, Optional

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .identity import AuthError, ServerIdentity, ServerPublic
from .kem import get_kem
from .policy import CLASSICAL, HYBRID, RANK, Policy


class HandshakeError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
unb64 = lambda s: base64.b64decode(s)  # noqa: E731


def send_frame(sock: socket.socket, obj: dict) -> bytes:
    raw = json.dumps(obj, sort_keys=True).encode()
    sock.sendall(struct.pack(">I", len(raw)) + raw)
    return raw


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("peer closed")
        buf += chunk
    return buf


def recv_frame(sock: socket.socket) -> tuple[dict, bytes]:
    (n,) = struct.unpack(">I", _recv_exact(sock, 4))
    if n > 1 << 20:
        raise HandshakeError("FRAME_TOO_LARGE")
    raw = _recv_exact(sock, n)
    return json.loads(raw), raw


H = lambda *parts: hashlib.sha256(b"|".join(parts)).digest()  # noqa: E731


def _derive(ss: bytes, transcript: bytes, profile: str):
    okm = HKDF(SHA256(), 96, transcript, b"raksha-link|" + profile.encode()).derive(ss)
    return okm[:32], okm[32:64], okm[64:]  # k_c2s, k_s2c, k_fin


@dataclass
class SessionState:
    """What was actually negotiated, as observed by one endpoint (feeds the verifier)."""

    role: str
    profile: str
    kex_components: List[str]
    aead: str
    peer_fingerprint: str
    transcript_hash: str
    handshake_ms: float
    handshake_bytes: int
    kem_backend: str
    auth: str = "Ed25519"


class Session:
    def __init__(self, sock: socket.socket, k_send: bytes, k_recv: bytes, state: SessionState):
        self.sock, self.state = sock, state
        self._tx, self._rx = ChaCha20Poly1305(k_send), ChaCha20Poly1305(k_recv)
        self._seq_tx = self._seq_rx = 0
        self._lock = threading.Lock()

    def send(self, data: bytes) -> None:
        with self._lock:
            nonce = struct.pack(">4xQ", self._seq_tx)
            self._seq_tx += 1
            ct = self._tx.encrypt(nonce, data, b"")
            self.sock.sendall(struct.pack(">I", len(ct) + 1) + b"R" + ct)

    def recv(self) -> bytes:
        (n,) = struct.unpack(">I", _recv_exact(self.sock, 4))
        raw = _recv_exact(self.sock, n)
        if raw[:1] != b"R":
            raise HandshakeError("BAD_RECORD")
        nonce = struct.pack(">4xQ", self._seq_rx)
        self._seq_rx += 1
        return self._rx.decrypt(nonce, raw[1:], b"")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def fingerprint(pub: ServerPublic) -> str:
    return pub.fingerprint()


# --------------------------------------------------------------------------- client
def client_connect(addr, policy: Policy, pinned_server_key: ServerPublic,
                   offer: Optional[List[str]] = None, timeout: float = 2.0) -> Session:
    import time as _t

    kem = get_kem()
    offer = offer or [HYBRID, CLASSICAL]
    t0 = _t.perf_counter()
    sock = socket.create_connection(addr, timeout=timeout)
    sock.settimeout(timeout)
    wire = 0
    try:
        xc = X25519PrivateKey.generate()
        nc = os.urandom(16)
        hello = {"t": "hello", "offered": offer, "nc": b64(nc), "xc": b64(xc.public_key().public_bytes_raw())}
        hello_raw = send_frame(sock, hello)
        wire += len(hello_raw) + 4

        sh, sh_raw = recv_frame(sock)
        wire += len(sh_raw) + 4
        if sh.get("t") == "alert":
            raise HandshakeError("PEER_REJECTED", sh.get("code", ""))
        chosen = sh["chosen"]

        # 1) signature over the server's view of the exchange
        sig = sh.pop("sig")
        signed = H(b"RAKSHA-SH", json.dumps(sh, sort_keys=True).encode())
        try:
            pinned_server_key.verify(sig, signed)
        except (AuthError, KeyError, ValueError, TypeError) as exc:
            raise HandshakeError("BAD_SERVER_SIGNATURE", str(exc)) from exc
        # 2) did the server see the offer we actually sent? (downgrade / tamper detection)
        if unb64(sh["offer_hash"]) != hashlib.sha256(hello_raw).digest():
            raise HandshakeError("DOWNGRADE_DETECTED", "server saw a different offer than the client sent")
        # 3) policy
        if chosen not in offer:
            raise HandshakeError("CHOSEN_NOT_OFFERED", chosen)
        if not policy.accepts(chosen):
            raise HandshakeError("POLICY_REJECTED", f"{chosen} below minimum {policy.effective_min()}")

        ss = xc.exchange(X25519PublicKey.from_public_bytes(unb64(sh["xs"])))
        comps, ct = ["X25519"], None
        if chosen == HYBRID:
            ct, ss_kem = kem.encaps(unb64(sh["kem_pk"]))
            ss += ss_kem
            comps.append("ML-KEM-768")
        sh_signed_raw = json.dumps(sh, sort_keys=True).encode()
        transcript = H(hello_raw, sh_signed_raw)
        k_c2s, k_s2c, k_fin = _derive(ss, transcript, chosen)
        t_hash = H(transcript, ct or b"")
        fin_c = hmac.new(k_fin, b"C" + t_hash, "sha256").digest()
        ks_raw = send_frame(sock, {"t": "key_share", "ct": b64(ct) if ct else "", "fin_c": b64(fin_c)})
        wire += len(ks_raw) + 4

        fin, fin_raw = recv_frame(sock)
        wire += len(fin_raw) + 4
        if fin.get("t") == "alert":
            raise HandshakeError("PEER_REJECTED", fin.get("code", ""))
        if not hmac.compare_digest(unb64(fin["fin_s"]), hmac.new(k_fin, b"S" + t_hash, "sha256").digest()):
            raise HandshakeError("BAD_FINISHED")
        st = SessionState("client", chosen, comps, "ChaCha20-Poly1305", fingerprint(pinned_server_key),
                          t_hash.hex()[:16], (_t.perf_counter() - t0) * 1000, wire, kem.name,
                          pinned_server_key.scheme)
        return Session(sock, k_c2s, k_s2c, st)
    except BaseException:
        sock.close()
        raise


# --------------------------------------------------------------------------- server
class LinkServer:
    """Echo server (NRF stand-in). `supported` can be shrunk to emulate a peer outage."""

    def __init__(self, policy: Policy, host="127.0.0.1", port=0,
                 on_session: Optional[Callable[[SessionState], None]] = None,
                 on_reject: Optional[Callable[[str, str], None]] = None):
        self.key = ServerIdentity()
        self.pub = self.key.public
        self.policy = policy
        self.supported = [HYBRID, CLASSICAL]
        self.on_session, self.on_reject = on_session, on_reject
        self.lsock = socket.socket()
        self.lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.lsock.bind((host, port))
        self.lsock.listen(64)
        self.addr = self.lsock.getsockname()
        self._conns: List[socket.socket] = []
        self._stop = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self._stop:
            try:
                s, _ = self.lsock.accept()
            except OSError:
                return
            self._conns.append(s)
            threading.Thread(target=self._serve, args=(s,), daemon=True).start()

    def drop_all(self):
        for s in list(self._conns):
            try:
                s.shutdown(socket.SHUT_RDWR)
                s.close()
            except OSError:
                pass
        self._conns.clear()

    def stop(self):
        self._stop = True
        self.drop_all()
        self.lsock.close()

    def _reject(self, s, code, detail=""):
        try:
            send_frame(s, {"t": "alert", "code": code})
        except OSError:
            pass
        if self.on_reject:
            self.on_reject(code, detail)
        s.close()

    def _serve(self, s: socket.socket):
        import time as _t

        t0 = _t.perf_counter()
        s.settimeout(5.0)
        try:
            hello, hello_raw = recv_frame(s)
            wire = len(hello_raw) + 4
            offered = [p for p in hello["offered"] if p in RANK]
            usable = [p for p in offered if p in self.supported and self.policy.accepts(p)]
            if not usable:
                return self._reject(s, "NO_ACCEPTABLE_PROFILE", f"offered={offered}")
            chosen = max(usable, key=RANK.get)
            kem = get_kem()
            xs = X25519PrivateKey.generate()
            sh = {"t": "server_hello", "chosen": chosen, "ns": b64(os.urandom(16)),
                  "xs": b64(xs.public_key().public_bytes_raw()),
                  "offer_hash": b64(hashlib.sha256(hello_raw).digest())}
            kem_handle = None
            if chosen == HYBRID:
                pk, kem_handle = kem.keygen()
                sh["kem_pk"] = b64(pk)
            sh_signed_raw = json.dumps(sh, sort_keys=True).encode()
            out = dict(sh, sig=self.key.sign(H(b"RAKSHA-SH", sh_signed_raw)))
            wire += len(send_frame(s, out)) + 4

            ks, ks_raw = recv_frame(s)
            wire += len(ks_raw) + 4
            ss = xs.exchange(X25519PublicKey.from_public_bytes(unb64(hello["xc"])))
            comps, ct = ["X25519"], b""
            if chosen == HYBRID:
                ct = unb64(ks["ct"])
                ss += kem.decaps(kem_handle, ct)
                comps.append("ML-KEM-768")
            transcript = H(hello_raw, sh_signed_raw)
            k_c2s, k_s2c, k_fin = _derive(ss, transcript, chosen)
            t_hash = H(transcript, ct)
            if not hmac.compare_digest(unb64(ks["fin_c"]), hmac.new(k_fin, b"C" + t_hash, "sha256").digest()):
                return self._reject(s, "BAD_FINISHED")
            wire += len(send_frame(s, {"t": "finished", "fin_s": b64(hmac.new(k_fin, b"S" + t_hash, "sha256").digest())})) + 4
            st = SessionState("server", chosen, comps, "ChaCha20-Poly1305", "client-unauthenticated",
                              t_hash.hex()[:16], (_t.perf_counter() - t0) * 1000, wire, kem.name,
                              self.pub.scheme)
            sess = Session(s, k_s2c, k_c2s, st)
            if self.on_session:
                self.on_session(st)
            s.settimeout(None)
            while True:  # echo service
                sess.send(sess.recv())
        except (ConnectionError, OSError, HandshakeError, KeyError, ValueError):
            pass
        finally:
            try:
                s.close()
            except OSError:
                pass


def _lab_wire(capture, conn=None):
    from .verifier import wire_evidence
    return wire_evidence(capture, conn)


def _lab_transport():
    from types import SimpleNamespace
    from .kem import get_kem
    from .proxy import FaultProxy
    return SimpleNamespace(name="lab", Server=LinkServer, Proxy=FaultProxy, connect=client_connect, wire=_lab_wire,
                           kem_backend=get_kem().name, downgrade_codes={"DOWNGRADE_DETECTED"})
