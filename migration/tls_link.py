"""Real TLS 1.3 transport for the migration controller (replaces the lab protocol in link.py).

Requires Python >= 3.15 linked against OpenSSL >= 3.5 (SSLContext.set_groups, SSLSocket.group,
server_sigalg, get_verified_chain). Key exchange is OpenSSL's native X25519MLKEM768; peers
authenticate with the ML-DSA X.509 chain from pki/make_pki.py (mutual TLS, CRL checked).

Profile mapping:  X25519MLKEM768 -> HYBRID_X25519_MLKEM768,  X25519 -> CLASSICAL_X25519
The server derives its allowed TLS groups from its Policy on every accept, so a policy change,
a rollback token, or a simulated loss of PQ capability takes effect on the next handshake.
"""
from __future__ import annotations

import hashlib
import socket
import ssl
import struct
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, List, Optional

from .link import HandshakeError, SessionState
from .policy import CLASSICAL, HYBRID, RANK, Policy
from .proxy import BLACKHOLE, CUT_MID_HANDSHAKE, DOWNGRADE, PASS

GROUP_OF = {HYBRID: "X25519MLKEM768", CLASSICAL: "X25519"}
PROFILE_OF = {v.lower(): k for k, v in GROUP_OF.items()}  # SSLSocket.group() case varies by OpenSSL build
KEX_OF = {HYBRID: ["X25519", "ML-KEM-768"], CLASSICAL: ["X25519"]}
TLS_GROUP_IDS = {0x11EC: "X25519MLKEM768", 0x001D: "X25519", 0x0017: "secp256r1", 0x0201: "MLKEM768"}

if not hasattr(ssl.SSLContext, "set_groups"):
    raise RuntimeError(f"tls_link needs Python>=3.15 on OpenSSL>=3.5 (have {ssl.OPENSSL_VERSION})")
KEM_BACKEND = f"openssl-native-ML-KEM ({ssl.OPENSSL_VERSION})"


def _nodelay(sock: socket.socket) -> socket.socket:
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass
    return sock


def _fp(sock: ssl.SSLSocket) -> str:
    der = sock.getpeercert(binary_form=True) or b""
    return hashlib.sha256(der).hexdigest()[:16]


def _chain_desc(sock: ssl.SSLSocket) -> str:
    sig = sock.server_sigalg() if sock.server_side is False else sock.client_sigalg()
    depth = len(sock.get_verified_chain() or [])
    return f"X.509 {sig} chain depth {depth}"


class TlsSession:
    def __init__(self, sock: ssl.SSLSocket, state: SessionState):
        self.sock, self.state = sock, state
        self._lock = threading.Lock()

    def send(self, data: bytes) -> None:
        with self._lock:
            self.sock.sendall(struct.pack(">I", len(data)) + data)

    def _exact(self, n):
        b = b""
        while len(b) < n:
            c = self.sock.recv(n - len(b))
            if not c:
                raise ConnectionError("peer closed")
            b += c
        return b

    def recv(self) -> bytes:
        (n,) = struct.unpack(">I", self._exact(4))
        return self._exact(n)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Trust(SimpleNamespace):
    """What a client pins: CA bundle, CRL, its own client cert, expected server name, auth scheme label."""


def make_trust(pki: Path, client="controller", server_name="nrf.5gc.mnc001.mcc001.3gppnetwork.org") -> Trust:
    pki = Path(pki)
    return Trust(ca=pki / "root.crt", crl=pki / "issuing.crl", cert=pki / f"{client}.chain.pem",
                 key=pki / f"{client}.key", server_name=server_name, scheme="ML-DSA X.509 chain (mTLS)")


# --------------------------------------------------------------------------- client
def tls_client_connect(addr, policy: Policy, trust: Trust, offer: Optional[List[str]] = None,
                       timeout: float = 2.0) -> TlsSession:
    offer = offer or [HYBRID, CLASSICAL]
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.set_groups(":".join(GROUP_OF[p] for p in offer))
    ctx.load_verify_locations(cafile=str(trust.ca))
    ctx.load_verify_locations(cafile=str(trust.crl))
    ctx.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    ctx.load_cert_chain(str(trust.cert), str(trust.key))
    t0 = time.perf_counter()
    raw = _nodelay(socket.create_connection(addr, timeout=timeout))
    try:
        s = ctx.wrap_socket(raw, server_hostname=trust.server_name)
    except ssl.SSLCertVerificationError as e:
        raw.close()
        raise HandshakeError("BAD_SERVER_CERT", e.verify_message) from e
    except ssl.SSLError as e:
        raw.close()
        reason = (e.reason or "").upper()
        if "ALERT_HANDSHAKE_FAILURE" in reason or "NO_SUITABLE" in reason:
            raise HandshakeError("PEER_REJECTED", e.reason) from e
        if "UNEXPECTED_EOF" in reason or isinstance(e, ssl.SSLEOFError):
            raise HandshakeError("PEER_CLOSED", e.reason or "eof before handshake completed") from e
        # transcript-integrity failures surface as decrypt / bad-MAC / bad-signature errors
        raise HandshakeError("TRANSCRIPT_MISMATCH", e.reason or str(e)) from e
    except (OSError, TimeoutError):
        raw.close()
        raise
    grp = s.group()
    profile = PROFILE_OF.get((grp or '').lower())
    if profile is None or profile not in offer:
        s.close()
        raise HandshakeError("CHOSEN_NOT_OFFERED", str(grp))
    if not policy.accepts(profile):
        s.close()
        raise HandshakeError("POLICY_REJECTED", f"{profile} below {policy.effective_min()}")
    cb = s.get_channel_binding("tls-unique") or b""
    st = SessionState("client", profile, KEX_OF[profile], s.cipher()[0], _fp(s),
                      hashlib.sha256(cb).hexdigest()[:16], (time.perf_counter() - t0) * 1000, 0,
                      KEM_BACKEND, _chain_desc(s))
    s.settimeout(timeout)
    return TlsSession(s, st)


# --------------------------------------------------------------------------- server
class TlsLinkServer:
    """mTLS echo server (NRF stand-in) on real TLS 1.3. `supported` emulates PQ capability loss."""

    def __init__(self, policy: Policy, pki: Path, name="nrf", host="127.0.0.1",
                 on_session: Optional[Callable[[SessionState], None]] = None,
                 on_reject: Optional[Callable[[str, str], None]] = None):
        self.pki, self.name, self.policy = Path(pki), name, policy
        self.supported = [HYBRID, CLASSICAL]
        self.on_session, self.on_reject = on_session, on_reject
        self.pub = make_trust(self.pki)  # what clients need to reach this server
        self.lsock = socket.socket()
        self.lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.lsock.bind((host, 0)); self.lsock.listen(64)
        self.addr = self.lsock.getsockname()
        self._conns: List[socket.socket] = []
        self._ctx_cache: dict = {}
        self._stop = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _ctx(self) -> Optional[ssl.SSLContext]:
        allowed = tuple(p for p in sorted(self.supported, key=RANK.get, reverse=True) if self.policy.accepts(p))
        if not allowed:
            return None
        if allowed in self._ctx_cache:
            return self._ctx_cache[allowed]
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        c.minimum_version = ssl.TLSVersion.TLSv1_3
        c.set_groups(":".join(GROUP_OF[p] for p in allowed))
        c.load_cert_chain(str(self.pki / f"{self.name}.chain.pem"), str(self.pki / f"{self.name}.key"))
        c.verify_mode = ssl.CERT_REQUIRED
        c.load_verify_locations(cafile=str(self.pki / "root.crt"))
        c.load_verify_locations(cafile=str(self.pki / "issuing.crl"))
        c.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
        c.num_tickets = 0  # no resumption on SBI links; ML-DSA tickets would add ~12 KB per handshake
        self._ctx_cache[allowed] = c
        return c

    def _accept(self):
        while not self._stop:
            try:
                s, _ = self.lsock.accept()
            except OSError:
                return
            _nodelay(s)
            self._conns.append(s)
            threading.Thread(target=self._serve, args=(s,), daemon=True).start()

    def _serve(self, raw: socket.socket):
        t0 = time.perf_counter()
        ctx = self._ctx()
        if ctx is None:
            if self.on_reject:
                self.on_reject("NO_ACCEPTABLE_PROFILE", "")
            raw.close(); return
        raw.settimeout(5)
        try:
            s = ctx.wrap_socket(raw, server_side=True)
        except (ssl.SSLError, OSError) as e:
            if self.on_reject:
                self.on_reject("HANDSHAKE_FAILED", str(e))
            raw.close(); return
        prof = PROFILE_OF.get((s.group() or "").lower(), "?")
        cb = s.get_channel_binding("tls-unique") or b""
        st = SessionState("server", prof, KEX_OF.get(prof, []), s.cipher()[0], _fp(s),
                          hashlib.sha256(cb).hexdigest()[:16], (time.perf_counter() - t0) * 1000, 0,
                          KEM_BACKEND, _chain_desc(s))
        if self.on_session:
            self.on_session(st)
        sess = TlsSession(s, st)
        s.settimeout(None)
        try:
            while True:
                sess.send(sess.recv())
        except (ConnectionError, OSError, ssl.SSLError):
            pass
        finally:
            sess.close()

    def drop_all(self):
        for s in list(self._conns):
            try:
                s.shutdown(socket.SHUT_RDWR); s.close()
            except OSError:
                pass
        self._conns.clear()

    def stop(self):
        self._stop = True; self.drop_all(); self.lsock.close()


# --------------------------------------------------------------------------- on-path relay
def _tls_record(buf: bytes):
    if len(buf) < 5:
        return None
    n = struct.unpack(">H", buf[3:5])[0]
    return (buf[:5 + n], buf[5 + n:]) if len(buf) >= 5 + n else None


def _walk_ext(body: bytes, client: bool):
    i = 2 + 32
    i += 1 + body[i]
    if client:
        i += 2 + struct.unpack(">H", body[i:i + 2])[0]
        i += 1 + body[i]
    else:
        i += 3
    ext_len_at = i
    end = i + 2 + struct.unpack(">H", body[i:i + 2])[0]
    i += 2
    exts = []
    while i < end:
        t, ln = struct.unpack(">HH", body[i:i + 4])
        exts.append((t, body[i + 4:i + 4 + ln]))
        i += 4 + ln
    return body[:ext_len_at], exts


def strip_hybrid_from_client_hello(record: bytes) -> bytes:
    """Active downgrade attack: remove X25519MLKEM768 from supported_groups and key_share."""
    if record[0] != 0x16 or record[5] != 0x01:
        return record
    body = record[9:]
    head, exts = _walk_ext(body, True)
    new = []
    for t, d in exts:
        if t == 0x000A:
            gs = [d[2 + k:4 + k] for k in range(0, struct.unpack(">H", d[:2])[0], 2)]
            gs = [g for g in gs if g != b"\x11\xec"]
            d = struct.pack(">H", 2 * len(gs)) + b"".join(gs)
        if t == 0x0033:
            j, ent = 2, []
            while j < len(d):
                g, ln = struct.unpack(">HH", d[j:j + 4])
                if g != 0x11EC:
                    ent.append(d[j:j + 4 + ln])
                j += 4 + ln
            d = struct.pack(">H", sum(map(len, ent))) + b"".join(ent)
        new.append(struct.pack(">HH", t, len(d)) + d)
    ext_blob = b"".join(new)
    body2 = head + struct.pack(">H", len(ext_blob)) + ext_blob
    hs = b"\x01" + len(body2).to_bytes(3, "big") + body2
    return record[:3] + struct.pack(">H", len(hs)) + hs


def parse_hello(c2s: bytes, s2c: bytes) -> dict:
    out = {"offered_groups": [], "keyshares": {}, "selected_group": None, "server_keyshare_bytes": None}
    r = _tls_record(c2s)
    if r and r[0][0] == 0x16 and r[0][5] == 0x01:
        for t, d in _walk_ext(r[0][9:], True)[1]:
            if t == 0x000A:
                out["offered_groups"] = [TLS_GROUP_IDS.get(struct.unpack(">H", d[2 + k:4 + k])[0], hex(struct.unpack(">H", d[2 + k:4 + k])[0]))
                                         for k in range(0, struct.unpack(">H", d[:2])[0], 2)]
            if t == 0x0033:
                j = 2
                while j < len(d):
                    g, ln = struct.unpack(">HH", d[j:j + 4]); out["keyshares"][TLS_GROUP_IDS.get(g, hex(g))] = ln; j += 4 + ln
    r = _tls_record(s2c)
    if r and r[0][0] == 0x16 and r[0][5] == 0x02:
        for t, d in _walk_ext(r[0][9:], False)[1]:
            if t == 0x0033 and len(d) >= 4:
                g, ln = struct.unpack(">HH", d[:4])
                out["selected_group"] = TLS_GROUP_IDS.get(g, hex(g)); out["server_keyshare_bytes"] = ln
    return out


class TlsFaultProxy:
    """Byte-level relay with fault injection; keeps raw handshake bytes per connection."""

    def __init__(self, upstream, host="127.0.0.1"):
        self.upstream, self.mode = upstream, PASS
        self.capture: List[dict] = []
        self._conn_id = 0
        self._socks: List[socket.socket] = []
        self.lsock = socket.socket(); self.lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.lsock.bind((host, 0)); self.lsock.listen(64)
        self.addr = self.lsock.getsockname()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.lsock.accept()
            except OSError:
                return
            self._conn_id += 1
            threading.Thread(target=self._handle, args=(c, self._conn_id, self.mode), daemon=True).start()

    def _handle(self, c, cid, mode):
        if mode == BLACKHOLE:
            time.sleep(10); c.close(); return
        try:
            u = _nodelay(socket.create_connection(self.upstream, timeout=3))
            u.settimeout(None)
        except OSError:
            c.close(); return
        _nodelay(c)
        self._socks += [c, u]
        rec = {"conn": cid, "mode": mode, "c2s": bytearray(), "s2c": bytearray()}
        self.capture.append(rec)

        def pump(src, dst, key):
            first, pending = True, b""
            try:
                while True:
                    d = src.recv(65536)
                    if not d:
                        break
                    if key == "c2s" and first:
                        pending += d
                        r = _tls_record(pending)
                        if r is None:
                            continue
                        hello, rest = r
                        if mode == DOWNGRADE:
                            hello = strip_hybrid_from_client_hello(hello)
                        d, first = hello + rest, False
                    if len(rec[key]) < 32768:
                        rec[key] += d
                    if mode == CUT_MID_HANDSHAKE and key == "s2c":
                        raise ConnectionError("fault: link cut mid-handshake")
                    dst.sendall(d)
            except (ConnectionError, OSError):
                pass
            for s in (src, dst):  # shutdown() first: close() alone does not wake a recv() blocked in the other pump
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    s.close()
                except OSError:
                    pass

        threading.Thread(target=pump, args=(c, u, "c2s"), daemon=True).start()
        threading.Thread(target=pump, args=(u, c, "s2c"), daemon=True).start()

    def cut_all(self):
        for s in list(self._socks):
            try:
                s.shutdown(socket.SHUT_RDWR); s.close()
            except OSError:
                pass
        self._socks.clear()

    def stop(self):
        self.cut_all(); self.lsock.close()

    def export_capture(self) -> List[dict]:
        return [{"conn": r["conn"], "mode": r["mode"], **parse_hello(bytes(r["c2s"]), bytes(r["s2c"])),
                 "c2s_bytes": len(r["c2s"]), "s2c_bytes": len(r["s2c"])} for r in self.capture]


def tls_wire_evidence(capture: List[dict], conn: Optional[int] = None) -> dict:
    recs = [r for r in capture if conn is None or r["conn"] == conn]
    if not recs:
        return {"hybrid_on_wire": False}
    r = recs[-1]
    w = parse_hello(bytes(r["c2s"]), bytes(r["s2c"]))
    w["hybrid_on_wire"] = (w["selected_group"] == "X25519MLKEM768" and w["server_keyshare_bytes"] == 1088 + 32
                           and w["keyshares"].get("X25519MLKEM768") == 1184 + 32)
    w["handshake_bytes"] = len(r["c2s"]) + len(r["s2c"])
    return w


TRANSPORT = SimpleNamespace(name="tls", Server=TlsLinkServer, Proxy=TlsFaultProxy, connect=tls_client_connect,
                            wire=tls_wire_evidence, kem_backend=KEM_BACKEND,
                            downgrade_codes={"TRANSCRIPT_MISMATCH", "PEER_REJECTED", "DOWNGRADE_DETECTED"})
