"""Real TLS 1.3 hybrid PQC evidence: X25519MLKEM768 key exchange + ML-DSA-65 certificate.

Uses stock OpenSSL >= 3.5 (native ML-KEM / ML-DSA). An on-path relay records the raw bytes and
this script parses ClientHello / ServerHello key_share itself, so the evidence does not rely
on what the endpoints print.

    OPENSSL=/path/to/openssl-3.5/apps/openssl python scripts/tls_hybrid_evidence.py \
        --out results/tls_hybrid_evidence.json

Cases
  T1 hybrid negotiated      client offers X25519MLKEM768:X25519, strict server -> hybrid on wire
  T2 classical refused      client offers only X25519 to a hybrid-only server -> handshake fails
  T3 key-share tampering    relay flips one byte of the ML-KEM share -> handshake fails
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path

GROUPS = {0x001D: "X25519", 0x0017: "secp256r1", 0x11EC: "X25519MLKEM768", 0x0201: "MLKEM768",
          0x11EB: "SecP256r1MLKEM768", 0x11ED: "SecP384r1MLKEM1024", 0x0202: "MLKEM1024"}
SIGALGS = {0x0905: "ML-DSA-65", 0x0904: "ML-DSA-44", 0x0906: "ML-DSA-87", 0x0807: "Ed25519"}


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class Relay:
    def __init__(self, upstream: int, tamper: bool = False):
        self.port, self.up, self.tamper = free_port(), upstream, tamper
        self.c2s, self.s2c = bytearray(), bytearray()
        self.ls = socket.socket(); self.ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ls.bind(("127.0.0.1", self.port)); self.ls.listen(4)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            c, _ = self.ls.accept()
        except OSError:
            return
        u = socket.create_connection(("127.0.0.1", self.up))

        def pump(src, dst, buf, tamper):
            done = False
            try:
                while True:
                    d = src.recv(65536)
                    if not d:
                        break
                    if tamper and not done:
                        buf += d
                        if len(buf) >= 5 and len(buf) >= 5 + struct.unpack(">H", buf[3:5])[0]:
                            off = _keyshare_offset(bytes(buf))
                            if off:
                                buf[off + 100] ^= 0x01  # flip a bit inside the ML-KEM public key
                            dst.sendall(bytes(buf)); done = True
                        continue
                    buf += d
                    dst.sendall(d)
            except OSError:
                pass
            for s in (src, dst):
                try: s.close()
                except OSError: pass

        threading.Thread(target=pump, args=(c, u, self.c2s, self.tamper), daemon=True).start()
        threading.Thread(target=pump, args=(u, c, self.s2c, False), daemon=True).start()

    def close(self):
        self.ls.close()


def _hs_body(stream: bytes):
    """First handshake message from a TLS record stream (ClientHello or ServerHello)."""
    if len(stream) < 9 or stream[0] != 0x16:
        return None, None
    rlen = struct.unpack(">H", stream[3:5])[0]
    rec = stream[5:5 + rlen]
    return rec[0], rec[4:4 + int.from_bytes(rec[1:4], "big")]


def _extensions(body: bytes, is_client: bool):
    i = 2 + 32  # version + random
    i += 1 + body[i]  # session id
    if is_client:
        i += 2 + struct.unpack(">H", body[i:i + 2])[0]  # cipher suites
        i += 1 + body[i]  # compression
    else:
        i += 2 + 1  # cipher + compression
    end = i + 2 + struct.unpack(">H", body[i:i + 2])[0]
    i += 2
    while i < end:
        t, ln = struct.unpack(">HH", body[i:i + 4])
        yield t, body[i + 4:i + 4 + ln], i + 4
        i += 4 + ln


def _keyshare_offset(stream: bytes):
    typ, body = _hs_body(stream)
    if typ != 1:
        return None
    for t, data, off in _extensions(body, True):
        if t == 0x0033:
            grp = struct.unpack(">H", data[2:4])[0]
            if grp == 0x11EC:
                return 5 + 4 + off + 2 + 4  # record hdr + hs hdr + ext data + list len + (group,len)
    return None


def parse(c2s: bytes, s2c: bytes) -> dict:
    out = {"client_offered_keyshares": [], "client_supported_groups": [], "server_selected_group": None,
           "server_keyshare_bytes": None, "client_keyshare_bytes": {}}
    typ, body = _hs_body(c2s)
    if typ == 1:
        for t, data, _ in _extensions(body, True):
            if t == 0x000A:
                n = struct.unpack(">H", data[:2])[0]
                out["client_supported_groups"] = [GROUPS.get(struct.unpack(">H", data[2 + k:4 + k])[0], hex(struct.unpack(">H", data[2 + k:4 + k])[0])) for k in range(0, n, 2)]
            if t == 0x0033:
                j = 2
                while j < len(data):
                    g, ln = struct.unpack(">HH", data[j:j + 4])
                    name = GROUPS.get(g, hex(g)); out["client_offered_keyshares"].append(name)
                    out["client_keyshare_bytes"][name] = ln; j += 4 + ln
    typ, body = _hs_body(s2c)
    if typ == 2:
        for t, data, _ in _extensions(body, False):
            if t == 0x0033:
                g, ln = struct.unpack(">HH", data[:4])
                out["server_selected_group"] = GROUPS.get(g, hex(g)); out["server_keyshare_bytes"] = ln
    elif s2c[:1] == b"\x15":
        out["server_alert"] = {"level": s2c[5], "description": s2c[6]} if len(s2c) >= 7 else "alert"
    return out


def run_case(O, d, server_groups, client_groups, tamper=False):
    sp = free_port()
    env = dict(os.environ, OPENSSL_CONF="/dev/null")
    srv = subprocess.Popen([O, "s_server", "-accept", str(sp), "-cert", f"{d}/srv.crt", "-key", f"{d}/srv.key",
                            "-tls1_3", "-groups", server_groups, "-naccept", "1", "-quiet"],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    time.sleep(0.4)
    r = Relay(sp, tamper)
    t0 = time.perf_counter()
    cli = subprocess.run([O, "s_client", "-connect", f"127.0.0.1:{r.port}", "-tls1_3", "-groups", client_groups,
                          "-CAfile", f"{d}/srv.crt", "-verify_return_error", "-servername", "nrf.5gc.lab",
                          "-brief"], input=b"Q\n", capture_output=True, env=env, timeout=10)
    wall = (time.perf_counter() - t0) * 1000
    time.sleep(0.2)
    srv.kill(); r.close()
    txt = (cli.stdout + cli.stderr).decode(errors="replace")
    info = {l.split(":", 1)[0].strip(): l.split(":", 1)[1].strip() for l in txt.splitlines() if ":" in l and len(l) < 200}
    ok = "CONNECTION ESTABLISHED" in txt
    return {"handshake_ok": ok, "client_reported_group": info.get("Negotiated TLS1.3 group"),
            "client_reported_sigalg": info.get("Signature type") or info.get("Peer signature type"), "protocol": info.get("Protocol version"), "cert_verification": info.get("Verification"),
            "cipher": info.get("Ciphersuite"), "wall_ms_incl_process_start": round(wall, 1),
            "wire": parse(bytes(r.c2s), bytes(r.s2c)), "c2s_bytes": len(r.c2s), "s2c_bytes": len(r.s2c),
            "client_error_tail": None if ok else txt.strip().splitlines()[-1][:200]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="results/tls_hybrid_evidence.json")
    a = ap.parse_args()
    O = os.environ.get("OPENSSL", "openssl")
    ver = subprocess.run([O, "version"], capture_output=True, text=True).stdout.strip()
    d = tempfile.mkdtemp()
    env = dict(os.environ, OPENSSL_CONF="/dev/null")
    subprocess.run([O, "req", "-x509", "-new", "-newkey", "mldsa65", "-keyout", f"{d}/srv.key", "-out", f"{d}/srv.crt",
                    "-nodes", "-subj", "/CN=nrf.5gc.lab", "-days", "30", "-addext", "subjectAltName=DNS:nrf.5gc.lab"],
                   check=True, capture_output=True, env=env)
    R = {"openssl": ver, "certificate": "self-signed ML-DSA-65 (FIPS 204), CN=nrf.5gc.lab", "cases": {}}
    R["cases"]["T1_hybrid_negotiated"] = c1 = run_case(O, d, "X25519MLKEM768", "X25519MLKEM768:X25519")
    R["cases"]["T2_classical_only_client_refused"] = c2 = run_case(O, d, "X25519MLKEM768", "X25519")
    R["cases"]["T3_keyshare_tampered"] = c3 = run_case(O, d, "X25519MLKEM768", "X25519MLKEM768", tamper=True)
    w = c1["wire"]
    R["pass"] = {
        "T1": c1["handshake_ok"] and w["server_selected_group"] == "X25519MLKEM768"
              and w["server_keyshare_bytes"] == 1088 + 32 and w["client_keyshare_bytes"].get("X25519MLKEM768") == 1184 + 32
              and (c1["client_reported_sigalg"] or "").lower().startswith("mldsa"),
        "T2": not c2["handshake_ok"],
        "T3": not c3["handshake_ok"],
    }
    R["all_passed"] = all(R["pass"].values())
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(R, indent=2))
    print(json.dumps({"openssl": ver, "pass": R["pass"], "T1_wire": w, "T1_sigalg": c1["client_reported_sigalg"],
                      "T2_err": c2["client_error_tail"], "T3_err": c3["client_error_tail"]}, indent=1))


if __name__ == "__main__":
    main()
