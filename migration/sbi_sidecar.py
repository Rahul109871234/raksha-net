"""RAKSHA SBI sidecar: boundary cryptographic entity for NFs whose own TLS stack cannot do PQC.

Open5GS NF clients use libcurl-gnutls (GnuTLS 3.7: no ML-KEM, no ML-DSA). The NF is pointed at
http://127.0.0.1:<port> (HTTP/2 prior knowledge); the sidecar originates TLS 1.3 to the NRF with the
policy's key-exchange groups, presents the NF's ML-DSA certificate (mTLS), checks the NRF chain and
CRL, verifies what was negotiated, and relays bytes. Every connection is logged as evidence.

Requires Python >= 3.15 on OpenSSL >= 3.5.
"""
from __future__ import annotations

import json
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Optional

from .tls_link import PROFILE_OF, _nodelay


class SbiSidecar:
    def __init__(self, nf: str, listen: tuple, upstream: tuple, pki: Path, groups: str = "X25519MLKEM768",
                 server_name: str = "nrf.5gc.mnc001.mcc001.3gppnetwork.org", log: Optional[Path] = None,
                 require_profile: str = "HYBRID_X25519_MLKEM768"):
        self.nf, self.upstream, self.server_name = nf, upstream, server_name
        self.require = require_profile
        self.log_path = log
        self.events: list = []
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        c.minimum_version = ssl.TLSVersion.TLSv1_3
        c.set_groups(groups)
        c.set_alpn_protocols(["h2"])
        c.load_verify_locations(cafile=str(pki / "root.crt"))
        c.load_verify_locations(cafile=str(pki / "issuing.crl"))
        c.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
        c.load_cert_chain(str(pki / f"{nf}.chain.pem"), str(pki / f"{nf}.key"))
        self.ctx = c
        self.ls = socket.socket(); self.ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ls.bind(listen); self.ls.listen(32)
        self.addr = self.ls.getsockname()
        threading.Thread(target=self._accept, daemon=True).start()

    def _emit(self, **ev):
        ev = {"t": time.time(), "nf": self.nf, **ev}
        self.events.append(ev)
        if self.log_path:
            with open(self.log_path, "a") as f:
                f.write(json.dumps(ev) + "\n")

    def _accept(self):
        while True:
            try:
                c, _ = self.ls.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(_nodelay(c),), daemon=True).start()

    def _handle(self, c: socket.socket):
        t0 = time.perf_counter()
        try:
            raw = _nodelay(socket.create_connection(self.upstream, timeout=3))
            s = self.ctx.wrap_socket(raw, server_hostname=self.server_name)
        except ssl.SSLCertVerificationError as e:
            self._emit(event="tls_rejected", code="BAD_SERVER_CERT", detail=e.verify_message); c.close(); return
        except (ssl.SSLError, OSError) as e:
            self._emit(event="tls_rejected", code="HANDSHAKE_FAILED", detail=str(getattr(e, "reason", e))); c.close(); return
        hs_ms = (time.perf_counter() - t0) * 1000
        profile = PROFILE_OF.get((s.group() or "").lower(), s.group())
        ok = profile == self.require
        self._emit(event="tls_established" if ok else "policy_violation", group=s.group(), profile=profile,
                   sigalg=s.server_sigalg(), alpn=s.selected_alpn_protocol(), chain_depth=len(s.get_verified_chain()),
                   handshake_ms=round(hs_ms, 3))
        if not ok:
            s.close(); c.close(); return
        s.settimeout(None)
        first = {"req": None, "resp": None}

        def pump(src, dst, key):
            try:
                while True:
                    d = src.recv(65536)
                    if not d:
                        break
                    if first[key] is None:
                        first[key] = time.perf_counter()
                    dst.sendall(d)
            except OSError:
                pass
            for x in (src, dst):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    x.close()
                except OSError:
                    pass
            if key == "resp" and first["req"] and first["resp"]:
                self._emit(event="first_exchange", first_response_ms=round((first["resp"] - first["req"]) * 1000, 3))

        threading.Thread(target=pump, args=(c, s, "req"), daemon=True).start()
        threading.Thread(target=pump, args=(s, c, "resp"), daemon=True).start()

    def stop(self):
        self.ls.close()
