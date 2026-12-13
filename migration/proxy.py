"""On-path fault injector + wire recorder (stand-in for tcpdump on the SBI link).

The recorder parses frames independently of the endpoints, so the verifier can confirm from
the wire that a hybrid key share (ML-KEM public key / ciphertext) really crossed the link.
"""
from __future__ import annotations

import json
import socket
import struct
import threading
import time
from typing import List

PASS, DOWNGRADE, CUT_MID_HANDSHAKE, BLACKHOLE = "pass", "downgrade", "cut_mid_handshake", "blackhole"


def _read_frame(s):
    hdr = b""
    while len(hdr) < 4:
        c = s.recv(4 - len(hdr))
        if not c:
            raise ConnectionError
        hdr += c
    (n,) = struct.unpack(">I", hdr)
    body = b""
    while len(body) < n:
        c = s.recv(n - len(body))
        if not c:
            raise ConnectionError
        body += c
    return body


class FaultProxy:
    def __init__(self, upstream, host="127.0.0.1"):
        self.upstream = upstream
        self.mode = PASS
        self.capture: List[dict] = []
        self._conn_id = 0
        self._socks: List[socket.socket] = []
        self.lsock = socket.socket()
        self.lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.lsock.bind((host, 0))
        self.lsock.listen(64)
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

    def cut_all(self):
        for s in list(self._socks):
            try:
                s.shutdown(socket.SHUT_RDWR)
                s.close()
            except OSError:
                pass
        self._socks.clear()

    def stop(self):
        self.cut_all()
        self.lsock.close()

    def _record(self, cid, direction, raw):
        rec = {"conn": cid, "dir": direction, "t": time.time(), "len": len(raw) + 4}
        try:
            j = json.loads(raw)
            rec["type"] = j.get("t", "?")
            for k in ("offered", "chosen"):
                if k in j:
                    rec[k] = j[k]
            for k in ("kem_pk", "ct"):
                if j.get(k):
                    import base64
                    rec[k + "_bytes"] = len(base64.b64decode(j[k]))
        except Exception:  # noqa: BLE001  encrypted record
            rec["type"] = "record"
        self.capture.append(rec)

    def _handle(self, c, cid, mode):
        if mode == BLACKHOLE:
            time.sleep(10)
            c.close()
            return
        try:
            u = socket.create_connection(self.upstream, timeout=3)
        except OSError:
            c.close()
            return
        self._socks += [c, u]
        up_seen = [0]

        def pump(src, dst, direction):
            n = 0
            try:
                while True:
                    raw = _read_frame(src)
                    n += 1
                    if direction == "c2s" and n == 1 and mode == DOWNGRADE:
                        j = json.loads(raw)
                        if j.get("t") == "hello":
                            j["offered"] = [p for p in j["offered"] if "MLKEM" not in p]  # strip hybrid
                            raw = json.dumps(j, sort_keys=True).encode()
                    self._record(cid, direction, raw)
                    if mode == CUT_MID_HANDSHAKE and direction == "s2c" and n == 1:
                        raise ConnectionError("fault: link cut mid-handshake")
                    dst.sendall(struct.pack(">I", len(raw)) + raw)
            except (ConnectionError, OSError, ValueError):
                for s in (src, dst):  # shutdown() first so the peer pump's blocked recv() returns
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
